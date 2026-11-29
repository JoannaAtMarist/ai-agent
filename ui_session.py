"""Page-session helpers. Nothing here reads or writes stored garden notes."""
import json
from pathlib import Path

MIN_STEP_LIMIT = 1
MAX_STEP_LIMIT = 30

_COMPLETION_LABELS = {
    "completed": "Completed",
    "partial": "Partial completion",
    "tool_failure": "Tool failure",
    "step_limit": "Stopped at the step limit",
    "error": "Model error",
}


def reset_conversation(state: dict) -> None:
    """Clear the on-screen question, answer, trace, and pending approvals."""
    state["last_result"] = None
    state["pending"] = []
    state["pending_trace_id"] = None
    state["last_decision"] = None
    state["prompt_generation"] = int(state.get("prompt_generation") or 0) + 1


def clamp_step_limit(value: object, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value) if isinstance(value, int) else int(str(value))
    except (TypeError, ValueError):
        return default
    if number < MIN_STEP_LIMIT:
        return default
    return min(number, MAX_STEP_LIMIT)


def completion_label(completion: str | None) -> str:
    return _COMPLETION_LABELS.get(completion or "", completion or "Unknown outcome")


def tool_error_lines(events: list | None) -> list[str]:
    lines = []
    for event in events or []:
        if not isinstance(event, dict) or event.get("event") != "tool_result" or not event.get("error"):
            continue
        agent = event.get("agent") or "parent"
        step = event.get("step")
        tool = event.get("tool") or "tool"
        lines.append(f"{agent} step {step}: {tool}: {event.get('error')}")
    return lines


def trace_download(result: dict) -> str:
    """Prefer the saved trace file so later approval events are included."""
    path = result.get("trace_path") if isinstance(result, dict) else None
    if path:
        file = Path(path)
        try:
            if file.is_file():
                return file.read_text(encoding="utf-8")
        except OSError:
            pass
    return json.dumps(result, indent=2, ensure_ascii=False, default=str) + "\n"
