"""Sanitized JSON traces for one agent run.

Traces record the user request, the tool call the model selected, the
permission decision, the tool result, and the final answer. They do not
include API keys or hidden model reasoning fields.
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{8,}", re.IGNORECASE),
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password)\b\s*[:=]\s*\S+"),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TraceLog:
    """One run's events, each tagged with the run id and a stable event id."""

    def __init__(self, trace_id: str):
        self.trace_id = trace_id
        self.events: list[dict] = []

    def add(self, event: dict, *, agent: str = "parent", parent_event_id: str | None = None) -> dict:
        stamped = dict(event)
        stamped["event_id"] = f"e{len(self.events) + 1}"
        stamped["trace_id"] = self.trace_id
        stamped["agent"] = agent
        if parent_event_id:
            stamped["parent_event_id"] = parent_event_id
        if "timestamp" not in stamped:
            stamped["timestamp"] = utc_now()
        self.events.append(stamped)
        return stamped


def result_error(result: Any) -> Any:
    if isinstance(result, dict) and result.get("error"):
        return result.get("error")
    return None


def tool_failed(result: Any) -> bool:
    return result_error(result) is not None


def count_tool_errors(trace: list | None) -> int:
    total = 0
    for item in trace or []:
        if not isinstance(item, dict):
            continue
        if tool_failed(item.get("result")):
            total += 1
        for nested in item.get("nested_trace") or []:
            if isinstance(nested, dict) and tool_failed(nested.get("result")):
                total += 1
    return total


def classify_completion(
    stopped_reason: str,
    trace: list | None = None,
    *,
    pending_approvals: list | None = None,
) -> str:
    """Distinguish a finished answer, partial work, a failed tool, and a step limit.

    stopped_reason remains how the loop exited. completion says whether the
    tool work finished.
    """
    if stopped_reason == "step_limit":
        return "step_limit"
    if stopped_reason == "error":
        return "error"
    items = [item for item in (trace or []) if isinstance(item, dict)]
    failed = 0
    incomplete_child = False
    for item in items:
        result = item.get("result")
        hard = tool_failed(result)
        if isinstance(result, dict) and result.get("subagent"):
            child = result.get("completion")
            if child in {"tool_failure", "error"}:
                hard = True
            elif child not in {None, "completed"}:
                incomplete_child = True
        if hard:
            failed += 1
    if failed == 0 and not incomplete_child and not pending_approvals:
        return "completed"
    if items and failed == len(items) and not incomplete_child:
        return "tool_failure"
    return "partial"


def classify_planner(stopped_reason: str, nested: list | None, validation: Any, matched: Any) -> str:
    """A planner answer is complete only when validation accepted the calculator layout."""
    completion = classify_completion(stopped_reason, nested)
    if completion != "completed":
        return completion
    if matched is not True:
        return "partial"
    if not isinstance(validation, dict) or validation.get("error") or validation.get("valid") is not True:
        return "partial"
    return "completed"


def sanitize(value: Any) -> Any:
    """Return a copy with secret-shaped text replaced."""
    secret = os.getenv("OPENAI_API_KEY") or ""
    if len(secret) < 12:
        secret = ""
    return _sanitize(value, secret)


def write_trace(payload: dict, directory: str | Path) -> Path:
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    trace_id = str(payload.get("trace_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", trace_id):
        raise ValueError("Invalid trace id")
    path = folder / f"{trace_id}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return path


def _next_event_id(events: list) -> str:
    highest = 0
    for event in events:
        if not isinstance(event, dict):
            continue
        token = str(event.get("event_id") or "")
        if token.startswith("e") and token[1:].isdigit():
            highest = max(highest, int(token[1:]))
    return f"e{highest + 1}"


def _link_memory_followup(events: list, event: dict) -> None:
    """Tie an approval or memory write back to the proposal that started it."""
    proposal_id = event.get("proposal_id")
    if not proposal_id or event.get("parent_event_id"):
        return
    for prior in reversed(events):
        if not isinstance(prior, dict):
            continue
        if prior.get("event") != "memory_change_proposed" or prior.get("proposal_id") != proposal_id:
            continue
        if prior.get("event_id"):
            event["parent_event_id"] = prior["event_id"]
        if prior.get("step") is not None and "step" not in event:
            event["step"] = prior["step"]
        if prior.get("tool_call_id") and "tool_call_id" not in event:
            event["tool_call_id"] = prior["tool_call_id"]
        return


def append_event(directory: str | Path, trace_id: str, event: dict) -> Path:
    """Append one sanitized event to an existing trace, or start a trace for it."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", str(trace_id)):
        raise ValueError("Invalid trace id")
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{trace_id}.json"
    payload: dict
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            loaded = {"trace_id": trace_id, "events": []}
        payload = loaded if isinstance(loaded, dict) else {"trace_id": trace_id, "events": []}
    else:
        payload = {"trace_id": trace_id, "events": []}
    events = payload.get("events")
    if not isinstance(events, list):
        events = []
    stamped = dict(event)
    stamped["trace_id"] = str(trace_id)
    stamped["agent"] = stamped.get("agent") or "application"
    if "timestamp" not in stamped:
        stamped["timestamp"] = utc_now()
    _link_memory_followup(events, stamped)
    stamped["event_id"] = _next_event_id(events)
    events.append(stamped)
    payload["events"] = events
    payload["trace_id"] = trace_id
    payload["finished_at"] = utc_now()
    return write_trace(sanitize(payload), folder)


def _sanitize(value: Any, secret: str) -> Any:
    if isinstance(value, str):
        return _scrub(value, secret)
    if isinstance(value, dict):
        return {str(key): _sanitize(item, secret) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize(item, secret) for item in value]
    if isinstance(value, tuple):
        return [_sanitize(item, secret) for item in value]
    return value


def _scrub(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "[REDACTED]")
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text
