"""Run JSON test cases against the gardening agent and export JSON and CSV.

Objective checks are exact comparisons. Subjective criteria are stored with a
null judgment. Mock cases use a scripted model. Real cases call the configured
API only when the caller passes allow_live.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterator

from agent import run_agent
from llm_client import DemoModel
from subagents.garden_planner import planner_step_limit, summarize_planning_records
from tracing import result_error, utc_now

EXAMPLE_CASES = Path(__file__).resolve().parent / "examples" / "cases.json"
DEFAULT_OUT = Path(__file__).resolve().parent / "results"
FAULT_SERVER = Path(__file__).resolve().parent.parent / "tests" / "mcp_fault_server.py"
MISSING_MCP = "/no/such/garden-mcp-server"
MCP_TOOLS = frozenset({"list_saved_garden_plans", "read_saved_garden_plan"})
CASE_ID = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$"
PLAN_ID = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.json$"
SUITE_KEYS = frozenset({"suite", "description", "cases"})
CASE_KEYS = frozenset({"id", "category", "input", "conditions", "expected_behavior", "criteria"})
CONDITION_KEYS = frozenset({
    "llm", "mock", "max_steps", "subagent_max_steps", "memory", "tool_failures", "mcp",
    "configuration", "execution_budget",
})
CONFIGURATIONS = frozenset({"A", "B"})
MCP_KEYS = frozenset({"mode", "fault", "timeout_seconds", "plans"})
PLAN_KEYS = frozenset({"id", "body"})
CRITERIA_KEYS = frozenset({"objective", "subjective"})
MCP_MODES = frozenset({"isolated", "unavailable", "fault"})
MCP_FAULTS = frozenset({"malformed", "timeout"})
CSV_FIELDS = (
    "case_id",
    "category",
    "llm_mode",
    "model_name",
    "ran",
    "completion",
    "stopped_reason",
    "tool_error_count",
    "tool_errors",
    "duration_ms",
    "step_count",
    "trace_id",
    "trace_path",
    "objective_result",
    "human_review",
    "run_error",
    "input",
    "actual_response",
    "configuration",
    "execution_budget",
    "parent_model_steps",
    "subagent_model_steps",
    "model_steps",
    "delegated",
    "delegation_denied_count",
    "revised",
    "validation_valid",
    "feasible",
    "constraint_violation_count",
    "unresolved_constraint_count",
)
CHECK_FIELDS = {
    "completion_equals": frozenset({"value"}),
    "stopped_reason_equals": frozenset({"value"}),
    "step_count_equals": frozenset({"value"}),
    "tool_error_count_equals": frozenset({"value"}),
    "pending_approval_count_equals": frozenset({"value"}),
    "mcp_discovery_equals": frozenset({"value"}),
    "tools_called_equals": frozenset({"value"}),
    "tool_called": frozenset({"value"}),
    "tool_not_called": frozenset({"value"}),
    "answer_contains": frozenset({"value"}),
    "answer_excludes": frozenset({"value"}),
    "tool_error_equals": frozenset({"tool", "error"}),
    "permission_equals": frozenset({"tool", "value"}),
    "tool_result_contains": frozenset({"tool", "value"}),
    "tool_result_excludes": frozenset({"tool", "value"}),
    "memory_field_equals": frozenset({"field", "value"}),
}


class EvalError(Exception):
    """The case file or the selection cannot be run."""


def load_cases(path: str | Path) -> dict[str, Any]:
    """Read and validate a case file. Returns a normalized suite dict."""
    file = Path(path)
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise EvalError(f"Case file not found: {file}") from exc
    except json.JSONDecodeError as exc:
        raise EvalError(f"Case file is not valid JSON: {file}: {exc.msg}") from exc
    if not isinstance(raw, dict):
        raise EvalError("Case file must be a JSON object")
    return _validate_suite(raw)


def run_suite(
    path: str | Path,
    *,
    case_ids: list[str] | None = None,
    categories: list[str] | None = None,
    out_dir: str | Path | None = None,
    allow_live: bool = False,
    configuration: str | None = None,
) -> dict[str, Any]:
    """Run the selected cases and write results.json and results.csv."""
    file = Path(path)
    suite = load_cases(file)
    destination = Path(out_dir) if out_dir is not None else DEFAULT_OUT
    return execute_suite(
        suite,
        source=str(file),
        case_ids=case_ids,
        categories=categories,
        out_dir=destination,
        allow_live=allow_live,
        configuration=configuration,
    )


def execute_suite(
    suite: dict[str, Any],
    *,
    source: str,
    out_dir: str | Path,
    case_ids: list[str] | None = None,
    categories: list[str] | None = None,
    allow_live: bool = False,
    configuration: str | None = None,
) -> dict[str, Any]:
    """Run an already validated suite. Writes the two report files under out_dir."""
    if configuration is not None and configuration not in CONFIGURATIONS:
        raise EvalError("configuration must be A or B")
    selected = select_cases(suite["cases"], case_ids=case_ids, categories=categories)
    destination = Path(out_dir)
    started = utc_now()
    rows = []
    for case in selected:
        selected_case = _with_configuration(case, configuration)
        try:
            rows.append(_run_case(selected_case, destination, allow_live=allow_live))
        except Exception as exc:
            rows.append(_error_row(selected_case, f"{type(exc).__name__}: {exc}"))
    report = {
        "schema_version": 1,
        "suite": suite["suite"],
        "description": suite.get("description") or "",
        "cases_file": source,
        "started_at": started,
        "finished_at": utc_now(),
        "allow_live": bool(allow_live),
        "configuration": configuration,
        "counts": _counts(rows),
        "human_review_pending": sum(1 for row in rows if row["human_review"] == "pending"),
        "results": rows,
    }
    write_reports(report, destination)
    return report


def select_cases(
    cases: list[dict[str, Any]],
    *,
    case_ids: list[str] | None = None,
    categories: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Keep file order. Ids and categories are an intersection when both are set."""
    chosen = list(cases)
    if case_ids:
        wanted = list(dict.fromkeys(case_ids))
        known = {case["id"] for case in cases}
        missing = [item for item in wanted if item not in known]
        if missing:
            raise EvalError("Unknown case id: " + ", ".join(missing))
        chosen = [case for case in chosen if case["id"] in set(wanted)]
    if categories:
        wanted = list(dict.fromkeys(categories))
        known = {case["category"] for case in cases}
        missing = [item for item in wanted if item not in known]
        if missing:
            raise EvalError("Unknown category: " + ", ".join(missing))
        chosen = [case for case in chosen if case["category"] in set(wanted)]
    if not chosen:
        raise EvalError("No cases selected")
    return chosen


def write_reports(report: dict[str, Any], out_dir: str | Path) -> tuple[Path, Path]:
    """Write results.json and results.csv. Returns the two paths."""
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    json_path = folder / "results.json"
    csv_path = folder / "results.csv"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in report["results"]:
            flat = {key: row.get(key) for key in CSV_FIELDS}
            flat["tool_errors"] = _format_errors(row.get("tool_errors") or [])
            writer.writerow(flat)
    return json_path, csv_path


def exit_code(report: dict[str, Any]) -> int:
    """1 if any case failed or raised. 2 if any selected case was skipped. Otherwise 0."""
    counts = report["counts"]
    if counts["fail"] or counts["error"]:
        return 1
    if counts["skipped"]:
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry. Prints one line per case and the report paths."""
    parser = argparse.ArgumentParser(description="Run gardening-agent evaluation cases.")
    parser.add_argument("--cases", type=Path, default=EXAMPLE_CASES, help="JSON case file")
    parser.add_argument("--case", action="append", default=None, help="Case id. Repeat to select several.")
    parser.add_argument("--category", action="append", default=None, help="Category. Repeat to select several.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT, help="Directory for JSON, CSV, and traces")
    parser.add_argument(
        "--allow-live",
        action="store_true",
        help="Call the configured model for cases with llm set to real",
    )
    parser.add_argument(
        "--configuration",
        choices=("A", "B"),
        default=None,
        help="A: direct planning, delegation denied. B: delegation available. Overrides the case field.",
    )
    args = parser.parse_args(argv)
    try:
        report = run_suite(
            args.cases,
            case_ids=args.case,
            categories=args.category,
            out_dir=args.out_dir,
            allow_live=args.allow_live,
            configuration=args.configuration,
        )
    except EvalError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for row in report["results"]:
        print(_format_line(row))
    counts = report["counts"]
    print(
        "objective "
        f"pass={counts['pass']} fail={counts['fail']} unjudged={counts['unjudged']} "
        f"skipped={counts['skipped']} error={counts['error']} "
        f"human_review_pending={report['human_review_pending']} "
        f"configuration={report.get('configuration') or 'case'}"
    )
    print(f"wrote {args.out_dir / 'results.json'}")
    print(f"wrote {args.out_dir / 'results.csv'}")
    return exit_code(report)


def _validate_suite(raw: dict[str, Any]) -> dict[str, Any]:
    _reject_unknown(raw, SUITE_KEYS, "suite")
    suite = raw.get("suite")
    if not isinstance(suite, str) or not suite.strip():
        raise EvalError("suite must be a non-empty string")
    description = raw.get("description", "")
    if not isinstance(description, str):
        raise EvalError("description must be a string")
    cases = raw.get("cases")
    if not isinstance(cases, list) or not cases:
        raise EvalError("cases must be a non-empty list")
    normalized = []
    seen: set[str] = set()
    for index, case in enumerate(cases, start=1):
        item = _validate_case(case, index)
        if item["id"] in seen:
            raise EvalError(f"Duplicate case id: {item['id']}")
        seen.add(item["id"])
        normalized.append(item)
    return {"suite": suite.strip(), "description": description, "cases": normalized}


def _validate_case(case: Any, index: int) -> dict[str, Any]:
    where = f"cases[{index}]"
    if not isinstance(case, dict):
        raise EvalError(f"{where} must be an object")
    _reject_unknown(case, CASE_KEYS, where)
    case_id = _text(case.get("id"), f"{where}.id")
    if not _fullmatch(CASE_ID, case_id):
        raise EvalError(f"{where}.id must be a short file-safe token")
    where = case_id
    category = _text(case.get("category"), f"{where}.category")
    prompt = case.get("input")
    if not isinstance(prompt, str) or not prompt.strip():
        raise EvalError(f"{where}.input must be a non-empty string")
    expected = case.get("expected_behavior")
    if not isinstance(expected, str) or not expected.strip():
        raise EvalError(f"{where}.expected_behavior must be a non-empty string")
    conditions = _validate_conditions(case.get("conditions"), where)
    criteria = _validate_criteria(case.get("criteria"), where)
    return {
        "id": case_id,
        "category": category,
        "input": prompt,
        "conditions": conditions,
        "expected_behavior": expected,
        "criteria": criteria,
    }


def _validate_conditions(raw: Any, where: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise EvalError(f"{where}.conditions must be an object")
    _reject_unknown(raw, CONDITION_KEYS, f"{where}.conditions")
    llm = raw.get("llm")
    if llm not in {"mock", "real"}:
        raise EvalError(f"{where}.conditions.llm must be mock or real")
    mock = raw.get("mock", None)
    if llm == "real":
        if "mock" in raw:
            raise EvalError(f"{where}: a real case must not include mock")
        mock_spec = None
    else:
        mock_spec = _validate_mock(mock, where)
    memory = raw.get("memory", {})
    if not isinstance(memory, dict):
        raise EvalError(f"{where}.conditions.memory must be an object")
    failures = _validate_failures(raw.get("tool_failures", {}), where)
    mcp = _validate_mcp(raw.get("mcp", {"mode": "isolated"}), where)
    configuration = raw.get("configuration")
    if configuration is not None and configuration not in CONFIGURATIONS:
        raise EvalError(f"{where}.conditions.configuration must be A or B")
    return {
        "llm": llm,
        "mock": mock_spec,
        "max_steps": _optional_limit(raw.get("max_steps"), f"{where}.conditions.max_steps"),
        "subagent_max_steps": _optional_limit(
            raw.get("subagent_max_steps"),
            f"{where}.conditions.subagent_max_steps",
        ),
        "execution_budget": _optional_limit(
            raw.get("execution_budget"),
            f"{where}.conditions.execution_budget",
        ),
        "configuration": configuration,
        "memory": copy.deepcopy(memory),
        "tool_failures": failures,
        "mcp": mcp,
    }


def _validate_mock(raw: Any, where: str) -> Any:
    if raw == "demo":
        return "demo"
    if not isinstance(raw, dict):
        raise EvalError(f"{where}.conditions.mock must be \"demo\" or an object with responses")
    _reject_unknown(raw, frozenset({"responses"}), f"{where}.conditions.mock")
    responses = raw.get("responses")
    if not isinstance(responses, list) or not responses:
        raise EvalError(f"{where}.conditions.mock.responses must be a non-empty list")
    normalized = []
    for index, item in enumerate(responses, start=1):
        label = f"{where}.conditions.mock.responses[{index}]"
        if not isinstance(item, dict):
            raise EvalError(f"{label} must be an object")
        _reject_unknown(item, frozenset({"content", "tool_calls"}), label)
        content = item.get("content")
        if content is not None and not isinstance(content, str):
            raise EvalError(f"{label}.content must be a string")
        calls = item.get("tool_calls", [])
        if not isinstance(calls, list):
            raise EvalError(f"{label}.tool_calls must be a list")
        if content is None and not calls:
            raise EvalError(f"{label} needs content or tool_calls")
        normalized.append({"content": content, "tool_calls": [_validate_call(call, label) for call in calls]})
    return {"responses": normalized}


def _validate_call(call: Any, where: str) -> dict[str, Any]:
    if not isinstance(call, dict):
        raise EvalError(f"{where}.tool_calls entries must be objects")
    _reject_unknown(call, frozenset({"name", "arguments", "id"}), f"{where}.tool_calls")
    name = call.get("name")
    if not isinstance(name, str) or not name.strip():
        raise EvalError(f"{where} tool call needs a name")
    arguments = call.get("arguments", {})
    if not isinstance(arguments, dict):
        raise EvalError(f"{where} tool arguments must be an object")
    call_id = call.get("id")
    if call_id is not None and not isinstance(call_id, str):
        raise EvalError(f"{where} tool call id must be a string")
    return {"name": name, "arguments": copy.deepcopy(arguments), "id": call_id}


def _validate_failures(raw: Any, where: str) -> dict[str, dict[str, str]]:
    if not isinstance(raw, dict):
        raise EvalError(f"{where}.conditions.tool_failures must be an object")
    failures = {}
    for name, spec in raw.items():
        if not isinstance(name, str) or not name.strip():
            raise EvalError(f"{where}.conditions.tool_failures needs tool names")
        if name in MCP_TOOLS:
            raise EvalError(f"{where}: control {name} with conditions.mcp, not tool_failures")
        if isinstance(spec, str) and spec.strip():
            failures[name] = {"error": spec.strip(), "message": f"Injected test failure: {spec.strip()}."}
            continue
        if not isinstance(spec, dict):
            raise EvalError(f"{where}.conditions.tool_failures.{name} must be a string or object")
        _reject_unknown(spec, frozenset({"error", "message"}), f"{where}.tool_failures.{name}")
        code = spec.get("error")
        if not isinstance(code, str) or not code.strip():
            raise EvalError(f"{where}.tool_failures.{name}.error must be a non-empty string")
        message = spec.get("message", f"Injected test failure: {code.strip()}.")
        if not isinstance(message, str) or not message.strip():
            raise EvalError(f"{where}.tool_failures.{name}.message must be a non-empty string")
        failures[name] = {"error": code.strip(), "message": message}
    return failures


def _validate_mcp(raw: Any, where: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise EvalError(f"{where}.conditions.mcp must be an object")
    _reject_unknown(raw, MCP_KEYS, f"{where}.conditions.mcp")
    mode = raw.get("mode", "isolated")
    if mode not in MCP_MODES:
        raise EvalError(f"{where}.conditions.mcp.mode must be isolated, unavailable, or fault")
    fault = raw.get("fault")
    if mode == "fault":
        if fault not in MCP_FAULTS:
            raise EvalError(f"{where}.conditions.mcp.fault must be malformed or timeout")
    elif fault is not None:
        raise EvalError(f"{where}.conditions.mcp.fault is only used when mode is fault")
    timeout = raw.get("timeout_seconds")
    if timeout is not None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise EvalError(f"{where}.conditions.mcp.timeout_seconds must be a positive number")
        timeout = float(timeout)
    plans = []
    for index, plan in enumerate(raw.get("plans", []), start=1):
        label = f"{where}.conditions.mcp.plans[{index}]"
        if not isinstance(plan, dict):
            raise EvalError(f"{label} must be an object")
        _reject_unknown(plan, PLAN_KEYS, label)
        plan_id = plan.get("id")
        if not isinstance(plan_id, str) or not _fullmatch(PLAN_ID, plan_id):
            raise EvalError(f"{label}.id must be a single plan file name ending in .json")
        body = plan.get("body")
        if not isinstance(body, dict):
            raise EvalError(f"{label}.body must be an object")
        plans.append({"id": plan_id, "body": copy.deepcopy(body)})
    if mode != "isolated" and plans:
        raise EvalError(f"{where}: plans are written only when mcp.mode is isolated")
    ids = [plan["id"] for plan in plans]
    if len(ids) != len(set(ids)):
        raise EvalError(f"{where}: duplicate plan id")
    return {"mode": mode, "fault": fault, "timeout_seconds": timeout, "plans": plans}


def _validate_criteria(raw: Any, where: str) -> dict[str, list]:
    if not isinstance(raw, dict):
        raise EvalError(f"{where}.criteria must be an object")
    _reject_unknown(raw, CRITERIA_KEYS, f"{where}.criteria")
    if "objective" not in raw or "subjective" not in raw:
        raise EvalError(f"{where}.criteria needs objective and subjective lists")
    objective = raw["objective"]
    subjective = raw["subjective"]
    if not isinstance(objective, list) or not isinstance(subjective, list):
        raise EvalError(f"{where}.criteria objective and subjective must be lists")
    checks = []
    for index, spec in enumerate(objective, start=1):
        checks.append(_validate_check(spec, f"{where}.criteria.objective[{index}]"))
    notes = []
    for index, note in enumerate(subjective, start=1):
        if not isinstance(note, str) or not note.strip():
            raise EvalError(f"{where}.criteria.subjective[{index}] must be a non-empty string")
        notes.append(note)
    return {"objective": checks, "subjective": notes}


def _validate_check(spec: Any, where: str) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise EvalError(f"{where} must be an object")
    name = spec.get("check")
    if name not in CHECK_FIELDS:
        raise EvalError(f"{where}.check is not a supported objective check")
    allowed = CHECK_FIELDS[name] | {"check"}
    _reject_unknown(spec, allowed, where)
    missing = [field for field in CHECK_FIELDS[name] if field not in spec]
    if missing:
        raise EvalError(f"{where} missing {', '.join(missing)}")
    value = spec.get("value")
    if name == "tools_called_equals":
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise EvalError(f"{where}.value must be a list of tool names")
    elif name in {"step_count_equals", "tool_error_count_equals", "pending_approval_count_equals"}:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise EvalError(f"{where}.value must be an integer >= 0")
    elif name == "memory_field_equals":
        field = spec.get("field")
        if not isinstance(field, str) or not field.strip():
            raise EvalError(f"{where}.field must be a non-empty string")
    elif name in {"tool_error_equals", "permission_equals", "tool_result_contains", "tool_result_excludes"}:
        tool = spec.get("tool")
        if not isinstance(tool, str) or not tool.strip():
            raise EvalError(f"{where}.tool must be a non-empty string")
        if name == "tool_error_equals" and (not isinstance(spec.get("error"), str) or not spec["error"].strip()):
            raise EvalError(f"{where}.error must be a non-empty string")
        if name != "tool_error_equals" and not isinstance(value, str):
            raise EvalError(f"{where}.value must be a string")
    elif not isinstance(value, str):
        raise EvalError(f"{where}.value must be a string")
    return copy.deepcopy(spec)


def _run_case(case: dict[str, Any], out_dir: Path, *, allow_live: bool) -> dict[str, Any]:
    conditions = case["conditions"]
    applied = _apply_configuration(conditions)
    llm = conditions["llm"]
    if llm == "real" and not allow_live:
        return _finish_row(
            case,
            llm_mode="real",
            model_name=_configured_model_name(),
            ran=False,
            objective_result="skipped",
            run_error="Live LLM run skipped. Pass --allow-live to call the configured model.",
            applied=applied,
        )
    if llm == "real":
        import os
        if os.getenv("AGENT_MODE", "demo").lower() != "openai":
            return _finish_row(
                case,
                llm_mode="real",
                model_name=_configured_model_name(),
                ran=False,
                objective_result="error",
                run_error="Real LLM runs require AGENT_MODE=openai.",
                applied=applied,
            )
        model = None
        model_name = _configured_model_name()
    else:
        model = _build_mock(conditions["mock"])
        model_name = "DemoModel" if conditions["mock"] == "demo" else "scripted"
    plans = _prepare_plans(case, out_dir)
    mcp_kwargs = _mcp_kwargs(conditions["mcp"], plans)
    started = time.perf_counter()
    result: dict[str, Any] | None = None
    run_error = None
    try:
        with _tool_failures(conditions["tool_failures"]):
            result = run_agent(
                case["input"],
                profile=copy.deepcopy(conditions["memory"]),
                model=model,
                max_steps=applied["max_steps"],
                subagent_max_steps=applied["subagent_max_steps"],
                execution_budget=applied["execution_budget"],
                configuration=applied["configuration"],
                trace_dir=out_dir / "traces",
                **mcp_kwargs,
            )
    except Exception as exc:
        saved = getattr(exc, "agent_trace", None)
        result = saved if isinstance(saved, dict) else None
        run_error = str(exc)
    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    return _row_from_run(
        case,
        llm_mode=llm,
        model_name=model_name,
        result=result,
        duration_ms=duration_ms,
        run_error=run_error,
        applied=applied,
    )


def _row_from_run(
    case: dict[str, Any],
    *,
    llm_mode: str,
    model_name: str,
    result: dict[str, Any] | None,
    duration_ms: float,
    run_error: str | None,
    applied: dict[str, Any],
) -> dict[str, Any]:
    payload = result or {}
    trace = payload.get("trace") if isinstance(payload.get("trace"), list) else []
    events = payload.get("events") if isinstance(payload.get("events"), list) else []
    pending = payload.get("pending_approvals") if isinstance(payload.get("pending_approvals"), list) else []
    row = _base_row(case, llm_mode=llm_mode, model_name=model_name, ran=result is not None, applied=applied)
    row.update({
        "actual_response": payload.get("answer"),
        "trace_id": payload.get("trace_id"),
        "trace_path": payload.get("trace_path"),
        "completion": payload.get("completion"),
        "stopped_reason": payload.get("stopped_reason"),
        "tool_errors": _collect_tool_errors(trace),
        "tool_error_count": len(_collect_tool_errors(trace)),
        "duration_ms": duration_ms,
        "step_count": _parent_model_steps(payload) if result is not None else None,
        "max_steps": payload.get("max_steps"),
        "subagent_max_steps": payload.get("subagent_max_steps"),
        "pending_approval_count": len(pending),
        "parent_tools": [item.get("tool") for item in trace if isinstance(item, dict)],
        "run_error": run_error,
        "_trace": trace,
        "_events": events,
    })
    if run_error is not None or result is None:
        row["objective_result"] = "error"
        row["objective_checks"] = []
        if result is None and run_error is None:
            row["run_error"] = "The agent run returned no result."
            row["ran"] = False
    else:
        checks, objective = _grade(row, case["criteria"]["objective"])
        row["objective_checks"] = checks
        row["objective_result"] = objective
    if result is not None:
        _attach_investigation(row, trace, events, applied, duration_ms)
    else:
        row["investigation"]["duration_ms"] = duration_ms
    row.pop("_trace", None)
    row.pop("_events", None)
    return row


def _finish_row(
    case: dict[str, Any],
    *,
    llm_mode: str,
    model_name: str | None,
    ran: bool,
    objective_result: str,
    run_error: str | None,
    applied: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if applied is None:
        applied = _apply_configuration(case["conditions"])
    row = _base_row(case, llm_mode=llm_mode, model_name=model_name, ran=ran, applied=applied)
    row["objective_result"] = objective_result
    row["objective_checks"] = []
    row["run_error"] = run_error
    return row


def _base_row(
    case: dict[str, Any],
    *,
    llm_mode: str,
    model_name: str | None,
    ran: bool,
    applied: dict[str, Any],
) -> dict[str, Any]:
    conditions = case["conditions"]
    subjective = [{"criterion": note, "judgment": None} for note in case["criteria"]["subjective"]]
    investigation = _empty_investigation(applied)
    return {
        "case_id": case["id"],
        "category": case["category"],
        "llm_mode": llm_mode,
        "model_name": model_name,
        "ran": ran,
        "input": case["input"],
        "expected_behavior": case["expected_behavior"],
        "actual_response": None,
        "trace_id": None,
        "trace_path": None,
        "completion": None,
        "stopped_reason": None,
        "tool_errors": [],
        "tool_error_count": 0,
        "duration_ms": None,
        "step_count": None,
        "max_steps": conditions["max_steps"],
        "subagent_max_steps": conditions["subagent_max_steps"],
        "pending_approval_count": None,
        "parent_tools": [],
        "configuration": applied["configuration"],
        "execution_budget": applied["execution_budget"],
        "budget_source": applied["budget_source"],
        "parent_model_steps": None,
        "subagent_model_steps": None,
        "model_steps": None,
        "delegated": False,
        "delegation_denied_count": 0,
        "revised": None,
        "validation_valid": None,
        "feasible": None,
        "constraint_violation_count": 0,
        "unresolved_constraint_count": 0,
        "investigation": investigation,
        "conditions_applied": {
            "llm": llm_mode,
            "configuration": applied["configuration"],
            "max_steps": conditions["max_steps"],
            "subagent_max_steps": conditions["subagent_max_steps"],
            "execution_budget": conditions["execution_budget"],
            "applied_parent_step_cap": applied["max_steps"],
            "applied_planner_step_cap": applied["subagent_max_steps"],
            "applied_execution_budget": applied["execution_budget"],
            "budget_source": applied["budget_source"],
            "guidance": "garden_planning" if applied["configuration"] else None,
            "memory_fields": sorted(conditions["memory"].keys()),
            "tool_failures": sorted(conditions["tool_failures"].keys()),
            "mcp_mode": conditions["mcp"]["mode"],
            "mcp_fault": conditions["mcp"]["fault"],
        },
        "objective_checks": [],
        "objective_result": None,
        "subjective_criteria": subjective,
        "human_review": "pending" if subjective else "not_required",
        "run_error": None,
    }


def _grade(row: dict[str, Any], checks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    graded = []
    for spec in checks:
        passed, actual = _CHECKERS[spec["check"]](row, spec)
        item = dict(spec)
        item["actual"] = actual
        item["passed"] = passed
        graded.append(item)
    if not graded:
        return [], "unjudged"
    if all(item["passed"] for item in graded):
        return graded, "pass"
    return graded, "fail"


def _eq(observed: Any, expected: Any) -> tuple[bool, Any]:
    return observed == expected, observed


def _completion(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    return _eq(row.get("completion"), spec["value"])


def _stopped(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    return _eq(row.get("stopped_reason"), spec["value"])


def _step_count_value(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    return _eq(row.get("step_count"), spec["value"])


def _error_count(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    return _eq(row.get("tool_error_count"), spec["value"])


def _pending_count(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    return _eq(row.get("pending_approval_count"), spec["value"])


def _parent_tools(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    observed = list(row.get("parent_tools") or [])
    return observed == spec["value"], observed


def _called(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    found = _has_tool(row, spec["value"])
    return found, found


def _not_called(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    found = _has_tool(row, spec["value"])
    return not found, found


def _answer_has(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    found = spec["value"] in str(row.get("actual_response") or "")
    return found, found


def _answer_lacks(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    found = spec["value"] in str(row.get("actual_response") or "")
    return not found, found


def _tool_error(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    for item in _walk(row):
        if item.get("tool") != spec["tool"]:
            continue
        error = result_error(item.get("result"))
        if error is not None:
            return error == spec["error"], error
    return False, None


def _permission(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    for item in _walk(row):
        if item.get("tool") == spec["tool"]:
            return item.get("permission") == spec["value"], item.get("permission")
    return False, None


def _result_has(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    found = _result_contains(row, spec["tool"], spec["value"])
    return found, found


def _result_lacks(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    saw_tool = False
    for item in _walk(row):
        if item.get("tool") != spec["tool"]:
            continue
        saw_tool = True
        if spec["value"] in json.dumps(item.get("result"), default=str):
            return False, True
    if not saw_tool:
        return False, None
    return True, False


def _memory_field(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    for event in row.get("_events") or []:
        if not isinstance(event, dict):
            continue
        if event.get("event") == "memory_retrieval" and event.get("via") == "turn_context":
            included = event.get("included")
            if isinstance(included, dict) and spec["field"] in included:
                return included[spec["field"]] == spec["value"], included[spec["field"]]
            return False, None
    return False, None


def _discovery(row: dict[str, Any], spec: dict[str, Any]) -> tuple[bool, Any]:
    for event in row.get("_events") or []:
        if isinstance(event, dict) and event.get("event") == "mcp_discovery":
            return event.get("status") == spec["value"], event.get("status")
    return False, None


def _has_tool(row: dict[str, Any], name: str) -> bool:
    return any(item.get("tool") == name for item in _walk(row))


def _result_contains(row: dict[str, Any], tool: str, needle: str) -> bool:
    for item in _walk(row):
        if item.get("tool") == tool and needle in json.dumps(item.get("result"), default=str):
            return True
    return False


_CHECKERS: dict[str, Callable[[dict[str, Any], dict[str, Any]], tuple[bool, Any]]] = {
    "completion_equals": _completion,
    "stopped_reason_equals": _stopped,
    "step_count_equals": _step_count_value,
    "tool_error_count_equals": _error_count,
    "pending_approval_count_equals": _pending_count,
    "mcp_discovery_equals": _discovery,
    "tools_called_equals": _parent_tools,
    "tool_called": _called,
    "tool_not_called": _not_called,
    "answer_contains": _answer_has,
    "answer_excludes": _answer_lacks,
    "tool_error_equals": _tool_error,
    "permission_equals": _permission,
    "tool_result_contains": _result_has,
    "tool_result_excludes": _result_lacks,
    "memory_field_equals": _memory_field,
}


class _ScriptedModel:
    """Replay a case script. Extra model calls get a fixed closing sentence."""

    def __init__(self, responses: list[dict[str, Any]]):
        self._responses = responses
        self._index = 0

    def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        if self._index >= len(self._responses):
            return {"content": "Scripted model has no further response.", "tool_calls": []}
        spec = self._responses[self._index]
        self._index += 1
        calls = []
        for index, call in enumerate(spec["tool_calls"]):
            calls.append({
                "id": call["id"] or f"eval-{self._index}-{index}",
                "type": "function",
                "function": {
                    "name": call["name"],
                    "arguments": json.dumps(call["arguments"]),
                },
            })
        return {"content": spec["content"], "tool_calls": calls}


def _build_mock(spec: Any) -> Any:
    if spec == "demo":
        return DemoModel()
    return _ScriptedModel(spec["responses"])


class _tool_failures:
    """Return injected errors from the parent and the garden planner."""

    def __init__(self, failures: dict[str, dict[str, str]]):
        self._failures = failures
        self._patched: list[tuple[Any, str, Any]] = []

    def __enter__(self) -> _tool_failures:
        if not self._failures:
            return self
        import agent
        from subagents import garden_planner

        originals = (
            (agent, "execute_tool", agent.execute_tool),
            (garden_planner, "execute_tool", garden_planner.execute_tool),
        )
        registry_call = agent.execute_tool

        def wrapped(name: str, args: dict) -> dict:
            spec = self._failures.get(name)
            if spec is not None:
                return {"error": spec["error"], "message": spec["message"]}
            return registry_call(name, args)

        agent.execute_tool = wrapped
        garden_planner.execute_tool = wrapped
        self._patched = list(originals)
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        for module, attr, original in self._patched:
            setattr(module, attr, original)
        self._patched = []


def _prepare_plans(case: dict[str, Any], out_dir: Path) -> Path:
    plans = out_dir / "plans" / case["id"]
    plans.mkdir(parents=True, exist_ok=True)
    for child in plans.iterdir():
        if child.is_file():
            child.unlink()
    if case["conditions"]["mcp"]["mode"] == "isolated":
        for plan in case["conditions"]["mcp"]["plans"]:
            (plans / plan["id"]).write_text(json.dumps(plan["body"], indent=2) + "\n", encoding="utf-8")
    return plans


def _mcp_kwargs(mcp: dict[str, Any], plans: Path) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"mcp_plans_dir": plans}
    if mcp["timeout_seconds"] is not None:
        kwargs["mcp_timeout"] = mcp["timeout_seconds"]
    if mcp["mode"] == "unavailable":
        kwargs["mcp_server_command"] = [MISSING_MCP]
    elif mcp["mode"] == "fault":
        kwargs["mcp_server_command"] = [sys.executable, str(FAULT_SERVER)]
        kwargs["mcp_server_env"] = {"MCP_FAULT": mcp["fault"]}
    return kwargs


def _collect_tool_errors(trace: list) -> list[dict[str, Any]]:
    errors = []
    for item in _iter_records(trace):
        error = result_error(item.get("result"))
        if error is None:
            continue
        errors.append({
            "tool": item.get("tool"),
            "error": error,
            "step": item.get("step"),
            "nested": item.get("_nested") is True,
        })
    return errors


def _walk(row: dict[str, Any]) -> Iterator[dict]:
    yield from _iter_records(row.get("_trace") or [])


def _iter_records(trace: list) -> Iterator[dict]:
    for item in trace:
        if not isinstance(item, dict):
            continue
        yield item
        for nested in item.get("nested_trace") or []:
            if isinstance(nested, dict):
                stamped = dict(nested)
                stamped["_nested"] = True
                yield stamped


def _parent_model_steps(result: dict[str, Any]) -> int:
    recorded = result.get("parent_model_steps")
    if isinstance(recorded, int):
        return recorded
    return _step_count(result)


def _step_count(result: dict[str, Any]) -> int:
    steps = [
        item["step"]
        for item in result.get("trace") or []
        if isinstance(item, dict) and isinstance(item.get("step"), int)
    ]
    highest = max(steps) if steps else 0
    if result.get("stopped_reason") == "completed":
        return highest + 1
    if result.get("stopped_reason") == "step_limit":
        limit = result.get("max_steps")
        return int(limit) if isinstance(limit, int) else highest
    return highest


def _error_row(case: dict[str, Any], message: str) -> dict[str, Any]:
    return _finish_row(
        case,
        llm_mode=case["conditions"]["llm"],
        model_name=None,
        ran=False,
        objective_result="error",
        run_error=message,
    )


def _counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    keys = ("pass", "fail", "unjudged", "skipped", "error")
    return {key: sum(1 for row in rows if row["objective_result"] == key) for key in keys}


def _format_errors(errors: list[dict[str, Any]]) -> str:
    parts = []
    for item in errors:
        prefix = "nested " if item.get("nested") else ""
        parts.append(f"{prefix}{item.get('tool')}:{item.get('error')}")
    return " | ".join(parts)


def _format_line(row: dict[str, Any]) -> str:
    duration = "-" if row["duration_ms"] is None else row["duration_ms"]
    steps = "-" if row.get("model_steps") is None else row["model_steps"]
    trace = row["trace_id"] or "-"
    configuration = row.get("configuration") or "-"
    return (
        f"{row['case_id']}  objective={row['objective_result']}  human={row['human_review']}  "
        f"completion={row['completion'] or '-'}  llm={row['llm_mode']}  "
        f"configuration={configuration}  duration_ms={duration}  model_steps={steps}  trace={trace}"
    )


def _with_configuration(case: dict[str, Any], configuration: str | None) -> dict[str, Any]:
    if configuration is None:
        return case
    copied = copy.deepcopy(case)
    copied["conditions"]["configuration"] = configuration
    return copied


def _default_parent_steps() -> int:
    import os
    return int(os.getenv("MAX_AGENT_STEPS", "5"))


def _apply_configuration(conditions: dict[str, Any]) -> dict[str, Any]:
    """Resolve the shared model-step ceiling for configurations A and B."""
    configuration = conditions.get("configuration")
    requested_budget = conditions.get("execution_budget")
    if configuration is None:
        return {
            "configuration": None,
            "max_steps": conditions.get("max_steps"),
            "subagent_max_steps": conditions.get("subagent_max_steps"),
            "execution_budget": requested_budget,
            "budget_source": "execution_budget" if requested_budget is not None else None,
        }
    if requested_budget is not None:
        ceiling = requested_budget
        source = "execution_budget"
    else:
        parent = conditions["max_steps"] if conditions.get("max_steps") is not None else _default_parent_steps()
        planner = (
            conditions["subagent_max_steps"]
            if conditions.get("subagent_max_steps") is not None
            else planner_step_limit(None)
        )
        ceiling = parent + planner
        source = "parent_cap_plus_planner_cap"
    planner_cap = conditions["subagent_max_steps"] if conditions.get("subagent_max_steps") is not None else ceiling
    return {
        "configuration": configuration,
        "max_steps": ceiling,
        "subagent_max_steps": planner_cap,
        "execution_budget": ceiling,
        "budget_source": source,
    }


def _empty_investigation(applied: dict[str, Any]) -> dict[str, Any]:
    return {
        "configuration": applied["configuration"],
        "execution_budget": applied["execution_budget"],
        "budget_source": applied["budget_source"],
        "task_completion": None,
        "validation_outcome": {
            "present": False,
            "valid": None,
            "calculator_layout_match": None,
            "error": None,
            "feasible": None,
        },
        "constraint_violations": [],
        "unresolved_constraints": [],
        "parent_tool_calls": [],
        "nested_tool_calls": [],
        "parent_model_steps": None,
        "subagent_model_steps": None,
        "model_steps": None,
        "tool_errors": [],
        "revised": None,
        "delegated": False,
        "delegation_denied_count": 0,
        "duration_ms": None,
        "tools_offered": [],
        "guidance": "garden_planning" if applied["configuration"] else None,
    }


def _attach_investigation(
    row: dict[str, Any],
    trace: list,
    events: list,
    applied: dict[str, Any],
    duration_ms: float,
) -> None:
    parent_steps = row.get("step_count")
    subagent_steps = 0
    nested_calls = []
    parent_calls = []
    delegated = False
    denied = 0
    for item in trace:
        if not isinstance(item, dict):
            continue
        parent_calls.append(_call_record(item, nested=False))
        if item.get("tool") != "plan_garden":
            continue
        if item.get("permission") == "denied":
            denied += 1
        outcome = item.get("result") if isinstance(item.get("result"), dict) else {}
        used = outcome.get("steps_used")
        if isinstance(used, int):
            subagent_steps += used
        for nested in item.get("nested_trace") or []:
            if isinstance(nested, dict):
                nested_calls.append(_call_record(nested, nested=True))
    for event in events:
        if isinstance(event, dict) and event.get("event") == "subagent_handoff":
            delegated = True
    records, constraints = _planning_records(trace)
    summary = summarize_planning_records(records, constraints)
    validation = summary.get("validation")
    violations = []
    if isinstance(validation, dict):
        for item in validation.get("violations") or []:
            if isinstance(item, dict) and isinstance(item.get("message"), str):
                violations.append(item["message"])
            elif isinstance(item, str) and item:
                violations.append(item)
    match = summary.get("validation_used_calculator_layout")
    feasible = bool(
        isinstance(validation, dict)
        and validation.get("valid") is True
        and not validation.get("error")
        and match is True
    )
    tools_offered = []
    for event in events:
        if isinstance(event, dict) and event.get("event") == "tools_offered":
            tools_offered = [name for name in event.get("tools") or [] if isinstance(name, str)]
    unresolved = list(summary.get("unresolved_constraints") or [])
    model_steps = None if parent_steps is None else parent_steps + subagent_steps
    investigation = {
        "configuration": applied["configuration"],
        "execution_budget": applied["execution_budget"],
        "budget_source": applied["budget_source"],
        "task_completion": row.get("completion"),
        "validation_outcome": {
            "present": isinstance(validation, dict),
            "valid": validation.get("valid") if isinstance(validation, dict) else None,
            "calculator_layout_match": match,
            "error": result_error(validation) if isinstance(validation, dict) else None,
            "feasible": feasible,
        },
        "constraint_violations": violations,
        "unresolved_constraints": unresolved,
        "parent_tool_calls": parent_calls,
        "nested_tool_calls": nested_calls,
        "parent_model_steps": parent_steps,
        "subagent_model_steps": subagent_steps,
        "model_steps": model_steps,
        "tool_errors": row.get("tool_errors") or [],
        "revised": bool(summary.get("revised")),
        "delegated": delegated,
        "delegation_denied_count": denied,
        "duration_ms": duration_ms,
        "tools_offered": tools_offered,
        "guidance": "garden_planning" if applied["configuration"] else None,
    }
    row["investigation"] = investigation
    row["parent_model_steps"] = parent_steps
    row["subagent_model_steps"] = subagent_steps
    row["model_steps"] = model_steps
    row["delegated"] = delegated
    row["delegation_denied_count"] = denied
    row["revised"] = investigation["revised"]
    row["validation_valid"] = investigation["validation_outcome"]["valid"]
    row["feasible"] = feasible
    row["constraint_violation_count"] = len(violations)
    row["unresolved_constraint_count"] = len(unresolved)


def _planning_records(trace: list) -> tuple[list[dict], dict]:
    records = []
    constraints: dict = {}
    for item in trace:
        if not isinstance(item, dict):
            continue
        if item.get("tool") == "plan_garden":
            if item.get("permission") == "allowed":
                arguments = item.get("arguments")
                if isinstance(arguments, dict) and isinstance(arguments.get("constraints"), dict):
                    constraints = arguments["constraints"]
            for nested in item.get("nested_trace") or []:
                if isinstance(nested, dict):
                    records.append(nested)
            continue
        records.append(item)
    return records, constraints


def _call_record(item: dict, *, nested: bool) -> dict[str, Any]:
    return {
        "tool": item.get("tool"),
        "step": item.get("step"),
        "parent_step": item.get("parent_step") if nested else None,
        "permission": item.get("permission"),
        "permission_reason": item.get("permission_reason"),
        "error": result_error(item.get("result")),
        "nested": nested,
    }


def _configured_model_name() -> str:
    import os
    return os.getenv("OPENAI_MODEL", "gpt-4.1-mini")


def _optional_limit(value: Any, where: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise EvalError(f"{where} must be an integer >= 1")
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvalError(f"{where} must be a non-empty string")
    return value.strip()


def _reject_unknown(raw: dict, allowed: frozenset[str], where: str) -> None:
    extra = sorted(set(raw) - allowed)
    if extra:
        raise EvalError(f"{where} has unknown field: {', '.join(extra)}")


def _fullmatch(pattern: str, value: str) -> bool:
    import re
    return re.fullmatch(pattern, value) is not None


if __name__ == "__main__":
    raise SystemExit(main())
