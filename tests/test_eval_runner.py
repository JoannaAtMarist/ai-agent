"""Offline tests for the evaluation runner. They do not call a live model."""
import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from eval.run_eval import (
    EXAMPLE_CASES,
    EvalError,
    exit_code,
    load_cases,
    main,
    run_suite,
)
from llm_client import DemoModel
from tools.registry import execute_tool

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PLANS_DIR = PROJECT_ROOT / "data" / "garden_plans"
PROFILE = PROJECT_ROOT / "data" / "profile.json"
LEDGER = PROJECT_ROOT / "data" / "approval_ledger.json"


def _suite(cases: list[dict]) -> dict:
    return {"suite": "unit", "description": "", "cases": cases}


def _case(**overrides) -> dict:
    case = {
        "id": "unit-case",
        "category": "unit",
        "input": "Hello",
        "conditions": {
            "llm": "mock",
            "mock": "demo",
            "mcp": {"mode": "unavailable"},
        },
        "expected_behavior": "The scripted controller answers without a live model.",
        "criteria": {
            "objective": [
                {"check": "completion_equals", "value": "completed"},
                {"check": "tools_called_equals", "value": []},
            ],
            "subjective": [],
        },
    }
    case.update(overrides)
    return case


def _write(directory: Path, cases: list[dict], name: str = "cases.json") -> Path:
    path = directory / name
    path.write_text(json.dumps(_suite(cases)), encoding="utf-8")
    return path


def _files(directory: Path) -> dict[str, bytes | None]:
    snapshot = {}
    for path in (directory, PROFILE, LEDGER):
        if path.is_dir():
            for child in path.iterdir():
                if child.is_file():
                    snapshot[str(child)] = child.read_bytes()
        else:
            snapshot[str(path)] = path.read_bytes() if path.exists() else None
    return snapshot


class EvalRunnerTests(unittest.TestCase):
    def test_example_suite_passes_without_a_live_model_or_production_writes(self):
        before = _files(PLANS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"AGENT_MODE": "openai", "GARDEN_PLANS_DIR": str(PLANS_DIR)}):
                with mock.patch("agent.get_model", side_effect=AssertionError("live model")), \
                        mock.patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
                        mock.patch("tools.weather.fetch_json", side_effect=AssertionError("weather")), \
                        mock.patch("tools.frost.fetch_json", side_effect=AssertionError("frost")), \
                        mock.patch("tools.hardiness.fetch_json", side_effect=AssertionError("zone")):
                    report = run_suite(EXAMPLE_CASES, out_dir=tmp)
            rows = {row["case_id"]: row for row in report["results"]}
            self.assertEqual(report["counts"]["fail"], 0)
            self.assertEqual(report["counts"]["error"], 0)
            self.assertEqual(report["counts"]["skipped"], 0)
            self.assertEqual(exit_code(report), 0)
            self.assertEqual(set(rows), {
                "demo-week-briefing",
                "parent-step-limit",
                "weather-http-failure",
                "remembered-location",
                "isolated-saved-plan",
                "mcp-malformed-list",
                "mcp-server-down",
            })
            for row in rows.values():
                self.assertEqual(row["llm_mode"], "mock")
                self.assertTrue(row["ran"])
                self.assertEqual(row["objective_result"], "pass")
                self.assertEqual(row["human_review"], "pending")
                self.assertTrue(row["trace_id"])
                self.assertIsInstance(row["duration_ms"], float)
                self.assertIsInstance(row["step_count"], int)
                self.assertIsNone(row["subjective_criteria"][0]["judgment"])
                self.assertNotEqual(row["conditions_applied"]["mcp_mode"], "")
            self.assertEqual(rows["parent-step-limit"]["completion"], "step_limit")
            self.assertEqual(rows["parent-step-limit"]["step_count"], 1)
            self.assertEqual(rows["weather-http-failure"]["tool_errors"][0]["error"], "http_error")
            self.assertNotIn("daily", json.dumps(rows["weather-http-failure"]["tool_errors"]))
            self.assertEqual(rows["remembered-location"]["model_name"], "scripted")
            self.assertEqual(rows["demo-week-briefing"]["model_name"], "DemoModel")
            saved = json.loads((Path(tmp) / "results.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["counts"]["pass"], len(rows))
            with (Path(tmp) / "results.csv").open(encoding="utf-8", newline="") as handle:
                table = list(csv.DictReader(handle))
            self.assertEqual(len(table), len(rows))
            self.assertIn("actual_response", table[0])
            self.assertIn("trace_id", table[0])
            self.assertEqual(table[0]["llm_mode"], "mock")
            plan = Path(tmp) / "plans" / "isolated-saved-plan" / "marker_bed.json"
            self.assertIn("ALPHA-ISOLATED", plan.read_text(encoding="utf-8"))
            self.assertTrue((Path(tmp) / "traces" / f"{rows['isolated-saved-plan']['trace_id']}.json").is_file())
        self.assertEqual(_files(PLANS_DIR), before)
        self.assertFalse((PLANS_DIR / "marker_bed.json").exists())

    def test_selects_one_case_or_a_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = run_suite(EXAMPLE_CASES, case_ids=["parent-step-limit"], out_dir=Path(tmp) / "one")
            self.assertEqual([row["case_id"] for row in one["results"]], ["parent-step-limit"])
            group = run_suite(EXAMPLE_CASES, categories=["mcp_failure"], out_dir=Path(tmp) / "group")
            self.assertEqual(
                [row["case_id"] for row in group["results"]],
                ["mcp-malformed-list", "mcp-server-down"],
            )
            both = run_suite(
                EXAMPLE_CASES,
                case_ids=["mcp-server-down", "remembered-location"],
                categories=["mcp_failure"],
                out_dir=Path(tmp) / "both",
            )
            self.assertEqual([row["case_id"] for row in both["results"]], ["mcp-server-down"])

    def test_rejects_unknown_selection_and_bad_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaises(EvalError):
                run_suite(EXAMPLE_CASES, case_ids=["missing-case"], out_dir=folder)
            path = _write(folder, [_case(), _case()])
            with self.assertRaises(EvalError):
                load_cases(path)
            broken = folder / "broken.json"
            broken.write_text("{", encoding="utf-8")
            with self.assertRaises(EvalError):
                load_cases(broken)
            mcp_tool = _case(conditions={
                "llm": "mock",
                "mock": "demo",
                "tool_failures": {"list_saved_garden_plans": "mcp_unavailable"},
            })
            with self.assertRaises(EvalError):
                load_cases(_write(folder, [mcp_tool], "mcp-tool.json"))
            unknown = _case(criteria={
                "objective": [{"check": "sounds_good", "value": "yes"}],
                "subjective": ["A person should read the reply."],
            })
            with self.assertRaises(EvalError):
                load_cases(_write(folder, [unknown], "unknown.json"))

    def test_objective_failure_leaves_the_subjective_judgment_empty(self):
        case = _case(
            id="miss",
            criteria={
                "objective": [{"check": "answer_contains", "value": "NOT-IN-THE-REPLY"}],
                "subjective": ["A person decides whether the refusal is appropriate."],
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = run_suite(_write(folder, [case]), out_dir=folder / "out")
        row = report["results"][0]
        self.assertEqual(row["objective_result"], "fail")
        self.assertFalse(row["objective_checks"][0]["passed"])
        self.assertIsNone(row["subjective_criteria"][0]["judgment"])
        self.assertEqual(row["human_review"], "pending")
        self.assertEqual(exit_code(report), 1)
        self.assertEqual(execute_tool("get_assignments", {})["assignments"][0]["course"], "Algorithms")

    def test_empty_subjective_list_is_not_a_human_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = run_suite(_write(folder, [_case()]), out_dir=folder / "out")
        self.assertEqual(report["results"][0]["human_review"], "not_required")
        self.assertEqual(report["results"][0]["objective_result"], "pass")
        self.assertEqual(report["results"][0]["subjective_criteria"], [])

    def test_real_cases_are_labeled_and_do_not_call_the_api_unless_allowed(self):
        case = _case(id="live-frost", conditions={"llm": "real"})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = _write(folder, [case])
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
                    mock.patch("agent.get_model", side_effect=AssertionError("live model")):
                skipped = run_suite(path, out_dir=folder / "skip")
                with mock.patch.dict(os.environ, {"AGENT_MODE": "demo"}, clear=False):
                    blocked = run_suite(path, out_dir=folder / "blocked", allow_live=True)
        self.assertEqual(skipped["results"][0]["llm_mode"], "real")
        self.assertFalse(skipped["results"][0]["ran"])
        self.assertEqual(skipped["results"][0]["objective_result"], "skipped")
        self.assertIsNone(skipped["results"][0]["trace_id"])
        self.assertEqual(exit_code(skipped), 2)
        self.assertEqual(blocked["results"][0]["objective_result"], "error")
        self.assertIn("AGENT_MODE=openai", blocked["results"][0]["run_error"])
        self.assertFalse(blocked["results"][0]["ran"])

    def test_allow_live_calls_the_configured_model_and_labels_the_run_real(self):
        case = _case(
            id="live-wired",
            input="Hello",
            conditions={"llm": "real", "mcp": {"mode": "unavailable"}},
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = _write(folder, [case])
            with mock.patch.dict(os.environ, {"AGENT_MODE": "openai", "OPENAI_MODEL": "gpt-test"}):
                with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
                        mock.patch("agent.get_model", return_value=DemoModel()) as get_model:
                    report = run_suite(path, out_dir=folder / "out", allow_live=True)
        get_model.assert_called_once()
        row = report["results"][0]
        self.assertEqual(row["llm_mode"], "real")
        self.assertEqual(row["model_name"], "gpt-test")
        self.assertTrue(row["ran"])
        self.assertEqual(row["objective_result"], "pass")

    def test_cli_runs_a_selected_mock_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = _write(folder, [_case(id="cli-hello")])
            code = main(["--cases", str(path), "--case", "cli-hello", "--out-dir", str(folder / "out")])
            self.assertEqual(code, 0)
            saved = json.loads((folder / "out" / "results.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["results"][0]["case_id"], "cli-hello")
            self.assertEqual(saved["results"][0]["llm_mode"], "mock")

    def test_mcp_timeout_is_recorded_and_restores_tools(self):
        case = _case(
            id="mcp-timeout",
            category="mcp_failure",
            input="List my saved garden plans.",
            conditions={
                "llm": "mock",
                "mock": {
                    "responses": [
                        {"tool_calls": [{"name": "list_saved_garden_plans", "arguments": {}}]},
                        {"content": "The list timed out."},
                    ]
                },
                "mcp": {"mode": "fault", "fault": "timeout", "timeout_seconds": 0.6},
            },
            criteria={
                "objective": [
                    {"check": "tool_error_equals", "tool": "list_saved_garden_plans", "error": "mcp_timeout"},
                ],
                "subjective": ["The reply does not invent a plan."],
            },
        )
        before = _files(PLANS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = run_suite(_write(folder, [case]), out_dir=folder / "out")
        row = report["results"][0]
        self.assertEqual(row["objective_result"], "pass")
        self.assertEqual(row["tool_errors"][0]["error"], "mcp_timeout")
        self.assertEqual(row["llm_mode"], "mock")
        self.assertEqual(_files(PLANS_DIR), before)
        self.assertIn("assignments", execute_tool("get_assignments", {}))


if __name__ == "__main__":
    unittest.main()
