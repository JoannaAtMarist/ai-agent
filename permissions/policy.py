"""Central authorization gate. Never rely on prompt instructions alone."""
import hashlib
import json
import uuid
from dataclasses import dataclass
from pathlib import Path

from memory.store import apply_operation, load_profile, normalize_operation, save_profile
from tracing import append_event, utc_now

MCP_READ_REASONS = {
    "list_saved_garden_plans": "Read-only MCP listing of saved garden plans",
    "read_saved_garden_plan": "Read-only MCP read of one saved garden plan",
}
READ_ONLY_REASONS = {
    "get_assignments": "Read-only sample dataset",
    "get_events": "Read-only sample dataset",
    "get_weather_forecast": "Read-only weather lookup",
    "get_frost_dates": "Read-only historical frost-date lookup",
    "get_hardiness_zone": "Read-only hardiness-zone lookup",
    "get_plant_info": "Read-only plant-data lookup",
    "get_companion_planting": "Read-only companion-planting lookup",
    "calculate_garden_layout": "Read-only garden-layout calculation",
    "validate_garden_layout": "Read-only garden-layout validation",
    "load_skill": "Read-only skill instructions",
    "plan_garden": "Read-only garden-planning delegation",
    "recall_garden_memory": "Read-only lookup of stored garden notes",
    **MCP_READ_REASONS,
}
ALLOWED_READ_TOOLS = set(READ_ONLY_REASONS)
MEMORY_WRITE_TOOLS = frozenset({"save_garden_memory", "forget_garden_memory"})
APPROVAL_REQUIRED = {"create_calendar_event", "send_email", *MEMORY_WRITE_TOOLS}
DENIED = {"execute_shell", "place_trade"}


@dataclass(frozen=True)
class Decision:
    status: str   # allowed / approval_required / denied
    reason: str


def check_tool(name: str) -> Decision:
    if name in READ_ONLY_REASONS:
        return Decision("allowed", READ_ONLY_REASONS[name])
    if name in MEMORY_WRITE_TOOLS:
        return Decision("approval_required", "Explicit human approval required before changing stored garden notes")
    if name in APPROVAL_REQUIRED:
        return Decision("approval_required", "Explicit human approval required")
    if name in DENIED:
        return Decision("denied", "Prohibited operation")
    return Decision("denied", "Unrecognized or prohibited operation")


def propose_memory_change(tool: str, arguments: dict) -> dict:
    """Describe one write. This does not grant approval and does not write notes."""
    changes, error = normalize_operation(tool, arguments if isinstance(arguments, dict) else {})
    if error:
        return {"error": error, "executed": False, "tool": tool}
    proposal = {
        "proposal_id": _proposal_id(tool, changes),
        "tool": tool,
        "changes": changes,
        "description": _describe(tool, changes),
        "status": "pending",
        "executed": False,
    }
    return proposal


def issue_grant(ledger_path: str | Path, proposal: dict) -> dict:
    """Record a one-time approval for this exact proposal. Application code calls this, not the model."""
    expected = _checked_proposal(proposal)
    ledger = _load_ledger(ledger_path)
    grant_id = str(uuid.uuid4())
    ledger["grants"][grant_id] = {
        "proposal_id": expected,
        "tool": proposal["tool"],
        "status": "approved",
    }
    _write_ledger(ledger_path, ledger)
    return {"grant_id": grant_id, "proposal_id": expected, "decision": "approved"}


def execute_granted(memory_path: str | Path, ledger_path: str | Path, proposal: dict, grant: dict | None) -> dict:
    """Write only when this grant is approved for this proposal and has not been used."""
    try:
        expected = _checked_proposal(proposal)
    except ValueError as exc:
        return _unchanged(proposal, str(exc))
    if not isinstance(grant, dict) or grant.get("decision") != "approved":
        return _unchanged(proposal, "approval_required")
    grant_id = grant.get("grant_id")
    if not isinstance(grant_id, str) or not grant_id or grant.get("proposal_id") != expected:
        return _unchanged(proposal, "approval_mismatch")
    try:
        ledger = _load_ledger(ledger_path)
    except ValueError as exc:
        return _unchanged(proposal, str(exc))
    entry = ledger["grants"].get(grant_id)
    if not isinstance(entry, dict) or entry.get("status") != "approved" or entry.get("proposal_id") != expected:
        reason = "approval_already_used" if isinstance(entry, dict) and entry.get("status") == "consumed" else "approval_mismatch"
        return _unchanged(proposal, reason)
    entry["status"] = "consumed"
    try:
        _write_ledger(ledger_path, ledger)
    except OSError as exc:
        return _unchanged(proposal, str(exc))
    try:
        current = load_profile(memory_path)
        updated = apply_operation(current, proposal["tool"], proposal["changes"])
        save_profile(memory_path, updated)
    except (OSError, ValueError) as exc:
        return _unchanged(proposal, str(exc))
    return {
        "executed": True,
        "proposal_id": expected,
        "tool": proposal["tool"],
        "outcome": _outcome_name(proposal["tool"]),
    }


def approve_and_commit(
    memory_path: str | Path,
    ledger_path: str | Path,
    proposal: dict,
    trace_dir: str | Path | None = None,
    trace_id: str | None = None,
) -> dict:
    """Approve one proposal and perform that write. The model cannot call this."""
    decision = "approved"
    try:
        grant = issue_grant(ledger_path, proposal)
        outcome = execute_granted(memory_path, ledger_path, proposal, grant)
    except ValueError as exc:
        outcome = _unchanged(proposal, str(exc))
    _trace_decision(trace_dir, trace_id, proposal, decision, outcome)
    return outcome


def deny_memory_change(
    proposal: dict,
    trace_dir: str | Path | None = None,
    trace_id: str | None = None,
    memory_path: str | Path | None = None,
) -> dict:
    """Record a denial. Stored notes are not opened for writing."""
    outcome = _unchanged(proposal, "denied")
    outcome["decision"] = "denied"
    if memory_path is not None:
        outcome["memory_path_untouched"] = True
    _trace_decision(trace_dir, trace_id, proposal, "denied", outcome)
    return outcome


def commit_form(
    memory_path: str | Path,
    ledger_path: str | Path,
    operations: list[tuple[str, dict]],
    trace_dir: str | Path | None = None,
    trace_id: str | None = None,
) -> list[dict]:
    """Approve each form edit separately. One click cannot reuse a grant on a later edit."""
    results = []
    for tool, arguments in operations:
        proposal = propose_memory_change(tool, arguments)
        if proposal.get("error"):
            results.append(proposal)
            continue
        results.append(approve_and_commit(memory_path, ledger_path, proposal, trace_dir, trace_id))
    return results


def _proposal_id(tool: str, changes: dict) -> str:
    payload = json.dumps({"changes": changes, "tool": tool}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _checked_proposal(proposal: dict) -> str:
    if not isinstance(proposal, dict):
        raise ValueError("approval_mismatch")
    tool = proposal.get("tool")
    changes = proposal.get("changes")
    if tool not in MEMORY_WRITE_TOOLS or not isinstance(changes, dict):
        raise ValueError("approval_mismatch")
    expected = _proposal_id(tool, changes)
    if proposal.get("proposal_id") != expected:
        raise ValueError("approval_mismatch")
    return expected


def _describe(tool: str, changes: dict) -> str:
    if tool == "forget_garden_memory":
        return "Forget stored garden notes for: " + ", ".join(changes["fields"]) + "."
    parts = [f"{field}={value!r}" for field, value in changes.items()]
    return "Save these garden notes: " + ", ".join(parts) + "."


def _outcome_name(tool: str) -> str:
    if tool == "forget_garden_memory":
        return "forgotten"
    return "saved"


def _unchanged(proposal: dict, error: str) -> dict:
    proposal_id = proposal.get("proposal_id") if isinstance(proposal, dict) else None
    tool = proposal.get("tool") if isinstance(proposal, dict) else None
    return {
        "executed": False,
        "proposal_id": proposal_id,
        "tool": tool,
        "outcome": "unchanged",
        "error": error,
    }


def _load_ledger(path: str | Path) -> dict:
    file = Path(path)
    if not file.exists():
        return {"grants": {}}
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("approval ledger is unreadable") from exc
    if not isinstance(data, dict) or not isinstance(data.get("grants"), dict):
        raise ValueError("approval ledger is unreadable")
    return data


def _write_ledger(path: str | Path, ledger: dict) -> None:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_suffix(file.suffix + ".tmp")
    temporary.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
    temporary.replace(file)


def _trace_decision(trace_dir, trace_id, proposal, decision: str, outcome: dict) -> None:
    if not trace_dir or not trace_id:
        return
    description = proposal.get("description") if isinstance(proposal, dict) else ""
    events = [
        {
            "event": "approval_decision",
            "timestamp": utc_now(),
            "proposal_id": outcome.get("proposal_id"),
            "tool": outcome.get("tool"),
            "decision": decision,
            "source": "application",
            "description": description,
        },
        {
            "event": "memory_operation",
            "timestamp": utc_now(),
            "proposal_id": outcome.get("proposal_id"),
            "tool": outcome.get("tool"),
            "executed": outcome.get("executed"),
            "outcome": outcome.get("outcome"),
            "error": outcome.get("error"),
        },
    ]
    try:
        for event in events:
            append_event(trace_dir, trace_id, event)
    except (OSError, ValueError, TypeError):
        outcome["trace_error"] = "Could not append the approval trace."
