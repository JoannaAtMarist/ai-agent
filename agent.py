"""Minimal agent loop: model -> tool call -> permission -> observation -> model.

The model response chooses the next action. This module does not route on keywords.
Saved garden plans are discovered from a local stdio MCP server and offered only
when that server lists them and the permission policy allows them.
Memory reads are selective. Memory writes stay proposals until application code approves them.
"""
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any
from llm_client import get_model, planning_system_prompt
from mcp_integration.client import MCP_TOOL_NAMES, GardenPlansSession
from tools.registry import TOOL_SCHEMAS, execute_tool
from permissions.policy import MEMORY_WRITE_TOOLS, Decision, check_tool, propose_memory_change
from memory.store import build_turn_context, recall_garden_memory, render_turn_message
from subagents.garden_planner import run_garden_planner
from tracing import (
    TraceLog,
    classify_completion,
    count_tool_errors,
    result_error,
    sanitize,
    utc_now,
    write_trace,
)


class _ExecutionBudget:
    """Shared count of model completions for one run."""

    def __init__(self, total: int):
        self.total = total
        self.used = 0

    @property
    def remaining(self) -> int:
        return self.total - self.used

    def take(self) -> bool:
        if self.used >= self.total:
            return False
        self.used += 1
        return True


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
    execution_budget: int | None = None,
    configuration: str | None = None,
) -> dict:
    """Return {answer, trace, stopped_reason, events, trace_id}; bounded tool calls avoid runaway loops."""
    if configuration not in (None, "A", "B"):
        raise ValueError("configuration must be A or B")
    if execution_budget is not None and (
        isinstance(execution_budget, bool) or not isinstance(execution_budget, int) or execution_budget < 1
    ):
        raise ValueError("execution_budget must be >= 1")
    allow_delegation = configuration != "A"
    if model is None:
        prompt_text = planning_system_prompt(configuration) if configuration else None
        model = get_model(system_prompt=prompt_text)
    max_steps = max_steps if max_steps is not None else int(os.getenv("MAX_AGENT_STEPS", "5"))
    if max_steps < 1:
        raise ValueError("max_steps must be >= 1")
    if subagent_max_steps is not None and subagent_max_steps < 1:
        raise ValueError("subagent_max_steps must be >= 1")
    budget = _ExecutionBudget(execution_budget) if execution_budget is not None else None
    parent_model_steps = 0
    directory = Path(trace_dir) if trace_dir is not None else Path(os.getenv("TRACE_DIR", "traces"))
    started_at = utc_now()
    trace_id = str(uuid.uuid4())
    if not isinstance(profile, dict):
        profile = {}
    context = build_turn_context(profile, prompt)
    messages = [{"role": "user", "content": render_turn_message(prompt, context)}]
    trace: list[dict] = []
    pending: list[dict] = []
    log = TraceLog(trace_id)
    log.add({"event": "user_request", "timestamp": started_at, "request": prompt})
    session = GardenPlansSession(
        plans_dir=mcp_plans_dir,
        timeout=mcp_timeout,
        command=mcp_server_command,
        extra_env=mcp_server_env,
    )

    def finish(answer: str, stopped_reason: str) -> dict:
        completion = classify_completion(stopped_reason, trace, pending_approvals=pending)
        log.add({
            "event": "final_response",
            "timestamp": utc_now(),
            "status": stopped_reason,
            "completion": completion,
            "tool_error_count": count_tool_errors(trace),
            "answer": answer,
        })
        return _save_run(_run_payload(
            trace_id, started_at, prompt, stopped_reason, completion, answer,
            log.events, trace, pending, max_steps, subagent_max_steps,
            configuration=configuration,
            allow_delegation=allow_delegation,
            execution_budget=None if budget is None else budget.total,
            parent_model_steps=parent_model_steps,
            model_steps_used=None if budget is None else budget.used,
        ), directory)

    try:
        log.add(session.start())
        retrieval = context["remembered"]
        log.add({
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
        if not allow_delegation:
            schemas = [
                item for item in schemas
                if item.get("function", {}).get("name") != "plan_garden"
            ]
        if configuration is not None:
            log.add({
                "event": "tools_offered",
                "timestamp": utc_now(),
                "configuration": configuration,
                "allow_delegation": allow_delegation,
                "execution_budget": None if budget is None else budget.total,
                "guidance": "garden_planning",
                "tools": [item.get("function", {}).get("name") for item in schemas],
            })
        try:
            for step in range(max_steps):
                if budget is not None and not budget.take():
                    return finish(
                        "Agent stopped at the step limit. Increase the limit only after investigating the trace.",
                        "step_limit",
                    )
                reply = model.complete(messages, schemas)
                parent_model_steps += 1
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
                    if name == "plan_garden" and not allow_delegation:
                        decision = Decision("denied", "Delegation is unavailable in configuration A")
                    timestamp = utc_now()
                    selection = log.add({
                        "event": "llm_tool_selection",
                        "timestamp": timestamp,
                        "step": step + 1,
                        "tool_call_id": call.get("id"),
                        "tool": name,
                        "arguments": arguments,
                    })
                    log.add({
                        "event": "permission_decision",
                        "timestamp": utc_now(),
                        "step": step + 1,
                        "tool_call_id": call.get("id"),
                        "tool": name,
                        "status": decision.status,
                        "reason": decision.reason,
                    })
                    nested_trace = None
                    mcp_observed = None
                    started = time.perf_counter()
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
                        log.add({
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
                        }, parent_event_id=selection["event_id"])
                    elif name == "plan_garden":
                        parent_event_id = selection["event_id"]

                        def emit(event, parent_event_id=parent_event_id):
                            return log.add(event, agent="garden_planner", parent_event_id=parent_event_id)

                        delegated = _delegate_garden_plan(
                            arguments,
                            model,
                            emit,
                            step + 1,
                            call.get("id"),
                            subagent_max_steps,
                            budget,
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
                        log.add({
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
                        }, parent_event_id=selection["event_id"])
                    else:
                        try:
                            result = execute_tool(name, arguments)
                        except (ValueError, TypeError, KeyError) as exc:
                            result = {"error": str(exc)}
                    if name == "load_skill" and isinstance(result, dict) and "error" not in result:
                        log.add({
                            "event": "skill_loaded",
                            "timestamp": utc_now(),
                            "step": step + 1,
                            "tool_call_id": call.get("id"),
                            "skill": result.get("name"),
                            "source": result.get("source"),
                            "supplied_to_model": True,
                        }, parent_event_id=selection["event_id"])
                    duration_ms = (
                        mcp_observed["duration_ms"]
                        if mcp_observed is not None
                        else round((time.perf_counter() - started) * 1000, 1)
                    )
                    record = {
                        "step": step + 1,
                        "timestamp": timestamp,
                        "tool": name,
                        "tool_call_id": call.get("id"),
                        "arguments": arguments,
                        "permission": decision.status,
                        "permission_reason": decision.reason,
                        "duration_ms": duration_ms,
                        "result": result,
                    }
                    if nested_trace is not None:
                        record["nested_trace"] = nested_trace
                    if mcp_observed is not None:
                        record["mcp"] = True
                        log.add({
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
                        }, parent_event_id=selection["event_id"])
                    trace.append(record)
                    log.add({
                        "event": "tool_result",
                        "timestamp": utc_now(),
                        "step": step + 1,
                        "tool_call_id": call.get("id"),
                        "tool": name,
                        "duration_ms": duration_ms,
                        "error": result_error(result),
                        "result": result,
                    }, parent_event_id=selection["event_id"])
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
            log.add({"event": "model_error", "timestamp": utc_now(), "message": str(exc)})
            saved = None
            try:
                saved = _save_run(_run_payload(
                    trace_id, started_at, prompt, "error", "error", "The model request failed.",
                    log.events, trace, pending, max_steps, subagent_max_steps,
                    configuration=configuration,
                    allow_delegation=allow_delegation,
                    execution_budget=None if budget is None else budget.total,
                    parent_model_steps=parent_model_steps,
                    model_steps_used=None if budget is None else budget.used,
                ), directory)
            except Exception:
                saved = None
            try:
                exc.agent_trace = saved
            except Exception:
                pass
            raise
    finally:
        session.close()

def _run_payload(
    trace_id, started_at, prompt, stopped_reason, completion, answer, events, trace, pending,
    max_steps, subagent_max_steps, *, configuration, allow_delegation, execution_budget,
    parent_model_steps, model_steps_used,
) -> dict:
    return {
        "trace_id": trace_id,
        "started_at": started_at,
        "request": prompt,
        "status": stopped_reason,
        "stopped_reason": stopped_reason,
        "completion": completion,
        "tool_error_count": count_tool_errors(trace),
        "max_steps": max_steps,
        "subagent_max_steps": subagent_max_steps,
        "configuration": configuration,
        "allow_delegation": allow_delegation,
        "execution_budget": execution_budget,
        "parent_model_steps": parent_model_steps,
        "model_steps_used": model_steps_used,
        "answer": answer,
        "events": events,
        "trace": trace,
        "pending_approvals": pending,
    }


def _delegate_garden_plan(arguments, model, emit, step, tool_call_id, subagent_max_steps, execution_budget) -> dict:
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
        emit=emit,
        parent_step=step,
        parent_tool_call_id=tool_call_id,
        execution_budget=execution_budget,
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
        "completion": "error",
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

