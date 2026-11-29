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
    events.append(event)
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
