"""Minimal agent loop: model -> tool call -> permission -> observation -> model.

The model response chooses the next action. This module does not route on keywords.
Saved garden plans are discovered from a local stdio MCP server and offered only
when that server lists them and the permission policy allows them.
Memory reads are selective. Memory writes stay proposals until application code approves them.
"""
import json
import os
import uuid
from pathlib import Path
from typing import Any
from llm_client import get_model
from mcp_integration.client import MCP_TOOL_NAMES, GardenPlansSession
from tools.registry import TOOL_SCHEMAS, execute_tool
from permissions.policy import MEMORY_WRITE_TOOLS, check_tool, propose_memory_change
from memory.store import build_turn_context, recall_garden_memory, render_turn_message
from subagents.garden_planner import run_garden_planner
from tracing import sanitize, utc_now, write_trace


def run_agent(
    prompt: str,
    profile: dict | None = None,
    model: Any = None,
    max_steps: int | None = None,
    trace_dir: str | Path | None = None,
    subagent_max_steps: int | None = None,
    mcp_plans_dir: str | Path | None = None,
    mcp_timeout: float | None = None,
    mcp_server_command: list[str] | None = None,
    mcp_server_env: dict[str, str] | None = None,
) -> dict:
    """Return {answer, trace, stopped_reason, events, trace_id}; bounded tool calls avoid runaway loops."""
    model = model or get_model()
    max_steps = max_steps if max_steps is not None else int(os.getenv("MAX_AGENT_STEPS", "5"))
    if max_steps < 1:
        raise ValueError("max_steps must be >= 1")
    if subagent_max_steps is not None and subagent_max_steps < 1:
        raise ValueError("subagent_max_steps must be >= 1")
    directory = Path(trace_dir) if trace_dir is not None else Path(os.getenv("TRACE_DIR", "traces"))
    started_at = utc_now()
    trace_id = str(uuid.uuid4())
    if not isinstance(profile, dict):
        profile = {}
    context = build_turn_context(profile, prompt)
    messages = [{"role": "user", "content": render_turn_message(prompt, context)}]
    trace: list[dict] = []
    pending: list[dict] = []
    events: list[dict] = [{"event": "user_request", "timestamp": started_at, "request": prompt}]
    session = GardenPlansSession(
        plans_dir=mcp_plans_dir,
        timeout=mcp_timeout,
        command=mcp_server_command,
        extra_env=mcp_server_env,
    )

    def finish(answer: str, stopped_reason: str) -> dict:
        events.append({
            "event": "final_response",
            "timestamp": utc_now(),
            "status": stopped_reason,
            "answer": answer,
        })
        return _save_run({
            "trace_id": trace_id,
            "started_at": started_at,
            "request": prompt,
            "status": stopped_reason,
            "stopped_reason": stopped_reason,
            "answer": answer,
            "events": events,
            "trace": trace,
            "pending_approvals": pending,
        }, directory)

    try:
        events.append(session.start())
        retrieval = context["remembered"]
        events.append({
            "event": "memory_retrieval",
            "timestamp": utc_now(),
            "via": "turn_context",
            "source": "remembered",
            "strategy": retrieval["strategy"],
            "load_status": context["load_status"],
            "included_fields": list(retrieval["included"]),
            "omitted_fields": retrieval["omitted_fields"],
            "included": retrieval["included"],
            "current_user_input": context["current_user_input"],
            "conflicts": context["conflicts"],
            "working_facts": context["working_facts"],
            "error": None if context["load_status"] != "corrupted" else "Stored garden notes could not be read. Continuing with empty notes.",
        })
        schemas = [*TOOL_SCHEMAS, *session.offered_schemas]
        try:
            for step in range(max_steps):
                reply = model.complete(messages, schemas)
                calls = reply.get("tool_calls") or []
                if not calls:
                    return finish(reply.get("content") or "(No response)", "completed")
                # Preserve the assistant tool-call message so real APIs can match results by id.
                # Hidden reasoning fields on the reply are not copied.
                messages.append({"role": "assistant", "content": reply.get("content"), "tool_calls": calls})
                for call in calls:
                    name = call["function"]["name"]
                    arguments, parse_error = _parse_arguments(call)
                    decision = check_tool(name)
                    timestamp = utc_now()
                    events.append({
                        "event": "llm_tool_selection",
                        "timestamp": timestamp,
                        "step": step + 1,
                        "tool_call_id": call.get("id"),
                        "tool": name,
                        "arguments": arguments,
                    })
                    events.append({
                        "event": "permission_decision",
                        "timestamp": utc_now(),
                        "step": step + 1,
                        "tool": name,
                        "status": decision.status,
                        "reason": decision.reason,
                    })
                    nested_trace = None
                    mcp_observed = None
                    if decision.status != "allowed" and not (decision.status == "approval_required" and name in MEMORY_WRITE_TOOLS):
                        result = {"error": "Tool blocked by permission policy", "reason": decision.reason}
                    elif parse_error:
                        result = {"error": parse_error}
                    elif decision.status == "approval_required" and name in MEMORY_WRITE_TOOLS:
                        proposal = propose_memory_change(name, arguments if isinstance(arguments, dict) else {})
                        if proposal.get("error"):
                            result = {"error": proposal["error"], "executed": False}
                        else:
                            pending.append(proposal)
                            result = {
                                "status": "approval_required",
                                "executed": False,
                                "proposal_id": proposal["proposal_id"],
                                "description": proposal["description"],
                                "message": "Not saved. Application approval is required for this exact change.",
                            }
                        events.append({
                            "event": "memory_change_proposed",
                            "timestamp": utc_now(),
                            "step": step + 1,
                            "tool_call_id": call.get("id"),
                            "tool": name,
                            "proposal_id": proposal.get("proposal_id"),
                            "description": proposal.get("description"),
                            "changes": proposal.get("changes"),
                            "executed": False,
                            "error": proposal.get("error"),
                        })
                    elif name == "plan_garden":
                        delegated = _delegate_garden_plan(
                            arguments,
                            model,
                            events,
                            step + 1,
                            call.get("id"),
                            subagent_max_steps,
                        )
                        result = delegated["outcome"]
                        nested_trace = delegated["nested_trace"]
                    elif name in MCP_TOOL_NAMES:
                        mcp_observed = session.call_tool(name, arguments if isinstance(arguments, dict) else {})
                        result = mcp_observed["result"]
                    elif name == "recall_garden_memory":
                        query = arguments.get("query") if isinstance(arguments, dict) else None
                        if not isinstance(query, str):
                            result = {"error": "query must be a string", "source": "remembered", "executed": False}
                        else:
                            result = recall_garden_memory(profile, query)
                        events.append({
                            "event": "memory_retrieval",
                            "timestamp": utc_now(),
                            "via": "recall_garden_memory",
                            "step": step + 1,
                            "tool_call_id": call.get("id"),
                            "source": "remembered",
                            "query": query if isinstance(query, str) else None,
                            "included_fields": list(result.get("included") or []),
                            "omitted_fields": result.get("omitted_fields"),
                            "included": result.get("included"),
                            "error": result.get("error"),
                        })
                    else:
                        try:
                            result = execute_tool(name, arguments)
                        except (ValueError, TypeError, KeyError) as exc:
                            result = {"error": str(exc)}
                    if name == "load_skill" and isinstance(result, dict) and "error" not in result:
                        events.append({
                            "event": "skill_loaded",
                            "timestamp": utc_now(),
                            "step": step + 1,
                            "tool_call_id": call.get("id"),
                            "skill": result.get("name"),
                            "source": result.get("source"),
                            "supplied_to_model": True,
                        })
                    record = {
                        "step": step + 1,
                        "timestamp": timestamp,
                        "tool": name,
                        "tool_call_id": call.get("id"),
                        "arguments": arguments,
                        "permission": decision.status,
                        "permission_reason": decision.reason,
                        "result": result,
                    }
                    if nested_trace is not None:
                        record["nested_trace"] = nested_trace
                    if mcp_observed is not None:
                        record["mcp"] = True
                        record["duration_ms"] = mcp_observed["duration_ms"]
                        events.append({
                            "event": "mcp_call",
                            "timestamp": utc_now(),
                            "step": step + 1,
                            "tool_call_id": call.get("id"),
                            "tool": name,
                            "arguments": arguments,
                            "duration_ms": mcp_observed["duration_ms"],
                            "status": mcp_observed["status"],
                            "error": None if mcp_observed["status"] == "ok" else result.get("error"),
                            "result": result,
                        })
                    trace.append(record)
                    events.append({
                        "event": "tool_result",
                        "timestamp": utc_now(),
                        "step": step + 1,
                        "tool": name,
                        "result": result,
                    })
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call.get("id"),
                        "name": name,
                        "content": json.dumps(result),
                    })
            return finish(
                "Agent stopped at the step limit. Increase the limit only after investigating the trace.",
                "step_limit",
            )
        except Exception as exc:
            events.append({"event": "model_error", "timestamp": utc_now(), "message": str(exc)})
            try:
                _save_run({
                    "trace_id": trace_id,
                    "started_at": started_at,
                    "request": prompt,
                    "status": "error",
                    "stopped_reason": "error",
                    "answer": "The model request failed.",
                    "events": events,
                    "trace": trace,
                    "pending_approvals": pending,
                }, directory)
            except Exception:
                pass
            raise
    finally:
        session.close()

def _delegate_garden_plan(arguments, model, events, step, tool_call_id, subagent_max_steps) -> dict:
    """Start the garden planner, or return an input error without a nested run."""
    if not isinstance(arguments, dict):
        return {"outcome": _plan_input_error("plan_garden arguments must be an object."), "nested_trace": []}
    task = arguments.get("task")
    if not isinstance(task, str) or not task.strip():
        return {"outcome": _plan_input_error("plan_garden requires a task string."), "nested_trace": []}
    constraints = arguments.get("constraints", {})
    if constraints is None:
        constraints = {}
    if not isinstance(constraints, dict):
        return {"outcome": _plan_input_error("constraints must be an object."), "nested_trace": []}
    context = arguments.get("context", "")
    if context is None:
        context = ""
    if not isinstance(context, str):
        return {"outcome": _plan_input_error("context must be a string."), "nested_trace": []}
    return run_garden_planner(
        task.strip(),
        constraints=constraints,
        context=context,
        model=model,
        max_steps=subagent_max_steps,
        parent_events=events,
        parent_step=step,
        parent_tool_call_id=tool_call_id,
    )


def _plan_input_error(message: str) -> dict:
    return {
        "error": "invalid_input",
        "message": message,
        "subagent": "garden_planner",
        "skill": "garden_planning",
        "stopped_reason": "error",
        "layout": None,
        "validation": None,
        "limitations": [],
        "unresolved_constraints": [message],
        "revised": False,
        "validation_used_calculator_layout": None,
        "summary": message,
        "steps_used": 0,
    }


def _parse_arguments(call: dict) -> tuple[Any, str | None]:
    try:
        raw = call["function"].get("arguments")
    except (KeyError, TypeError, AttributeError):
        return None, "tool call is missing function arguments"
    if raw is None or raw == "":
        raw = "{}"
    try:
        if isinstance(raw, str):
            parsed = json.loads(raw)
        elif isinstance(raw, dict):
            parsed = raw
        else:
            raise ValueError("tool arguments must be a JSON object")
        if not isinstance(parsed, dict):
            raise ValueError("tool arguments must be an object")
    except (ValueError, TypeError) as exc:
        preview = raw if isinstance(raw, str) else str(raw)
        return {"_raw": preview}, str(exc)
    return parsed, None

def _save_run(payload: dict, directory: Path) -> dict:
    payload["finished_at"] = utc_now()
    file_path = directory / f"{payload['trace_id']}.json"
    payload["trace_path"] = str(file_path)
    safe = sanitize(payload)
    try:
        write_trace(safe, directory)
    except OSError:
        safe["trace_path"] = None
        safe["trace_save_error"] = "Could not save the trace file."
    return safe

