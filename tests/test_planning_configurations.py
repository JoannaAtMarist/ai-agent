"""Deterministic checks for planning configurations A and B. No live model."""
import io
import json
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from agent import run_agent
from eval.run_eval import EvalError, load_cases, main, run_suite
from llm_client import _ARM_LAYOUT, planning_system_prompt
from skills.loader import load_skill


def _suite(cases):
    return {"suite": "planning", "description": "", "cases": cases}


def _case(**overrides):
    case = {
        "id": "planning-case",
        "category": "planning",
        "input": "Place four tomatoes in an 8 ft by 4 ft full-sun bed.",
        "conditions": {
            "llm": "mock",
            "mock": "demo",
            "memory": {"location": "Poughkeepsie, NY"},
            "execution_budget": 18,
            "mcp": {"mode": "unavailable"},
        },
        "expected_behavior": "The arm plans from catalog facts and the layout tools.",
        "criteria": {"objective": [], "subjective": []},
    }
    case.update(overrides)
    return case


def _write(directory, cases):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "cases.json"
    path.write_text(json.dumps(_suite(cases)), encoding="utf-8")
    return path


def _call(name, arguments, call_id):
    return {
        "content": None,
        "tool_calls": [{
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }],
    }


def _say(text):
    return {"content": text, "tool_calls": []}


def _payloads(messages):
    return [json.loads(message["content"]) for message in messages if message["role"] == "tool"]


def _placements(layout):
    return [
        {"plant": item["plant"], "x": f"{item['x_in']} in", "y": f"{item['y_in']} in"}
        for item in layout["placements"]
    ]


_BED = {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"}
_CONSTRAINTS = {
    "bed_length": "8 ft",
    "bed_width": "4 ft",
    "sunlight": "full_sun",
    "plants": ["tomato"],
}


class DirectLayoutModel:
    def complete(self, messages, tools):
        called = [message["name"] for message in messages if message["role"] == "tool"]
        payloads = _payloads(messages)
        if not called:
            return _call("plan_garden", {"task": "Place four tomatoes.", "constraints": _CONSTRAINTS}, "denied")
        if called == ["plan_garden"]:
            return _call("get_plant_info", {"plant": "tomato"}, "info")
        if called == ["plan_garden", "get_plant_info"]:
            return _call("calculate_garden_layout", {"bed": _BED, "plants": [{"plant": "tomato", "quantity": 4}]}, "calc")
        if payloads[-1].get("ok") and "validate_garden_layout" not in called:
            return _call("validate_garden_layout", {"bed": _BED, "placements": _placements(payloads[-1])}, "check")
        return _say("Four tomato plants fit. Validation passed.")


class DelegatingLayoutModel:
    def complete(self, messages, tools):
        names = {item["function"]["name"] for item in tools}
        payloads = _payloads(messages)
        called = [message["name"] for message in messages if message["role"] == "tool"]
        if "plan_garden" in names:
            if not called:
                return _call("plan_garden", {
                    "task": "Place four tomatoes.",
                    "constraints": _CONSTRAINTS,
                }, "plan")
            return _say("Delegated plan: " + payloads[-1]["summary"])
        if not called:
            return _call("get_plant_info", {"plant": "tomato"}, "info")
        if called == ["get_plant_info"]:
            return _call("calculate_garden_layout", {"bed": _BED, "plants": [{"plant": "tomato", "quantity": 4}]}, "calc")
        if payloads[-1].get("ok"):
            return _call("validate_garden_layout", {"bed": _BED, "placements": _placements(payloads[-1])}, "check")
        return _say("Four tomato plants fit. Validation passed.")


def _plant_info(trace_path):
    saved = json.loads(Path(trace_path).read_text(encoding="utf-8"))
    found = []
    for item in saved["trace"]:
        if item.get("tool") == "get_plant_info" and item.get("permission") == "allowed":
            found.append(item["result"])
        for nested in item.get("nested_trace") or []:
            if nested.get("tool") == "get_plant_info" and nested.get("permission") == "allowed":
                found.append(nested["result"])
    return found


def _run(folder, case, model, block_delegation=False):
    with ExitStack() as stack:
        stack.enter_context(mock.patch("eval.run_eval._build_mock", return_value=model))
        stack.enter_context(mock.patch("urllib.request.urlopen", side_effect=AssertionError("network")))
        stack.enter_context(mock.patch("tools.weather.fetch_json", side_effect=AssertionError("weather")))
        stack.enter_context(mock.patch("tools.frost.fetch_json", side_effect=AssertionError("frost")))
        stack.enter_context(mock.patch("tools.hardiness.fetch_json", side_effect=AssertionError("zone")))
        if block_delegation:
            stack.enter_context(mock.patch(
                "agent.run_garden_planner",
                side_effect=AssertionError("baseline delegated"),
            ))
        return run_suite(_write(folder, [case]), out_dir=folder / "out")


class PlanningConfigurationTests(unittest.TestCase):
    def test_prompts_share_the_garden_planning_procedure(self):
        skill = load_skill("garden_planning")["instructions"]
        arm_a = planning_system_prompt("A")
        arm_b = planning_system_prompt("B")
        self.assertTrue(arm_a.endswith("\n\n" + skill))
        self.assertTrue(arm_b.endswith("\n\n" + skill))
        self.assertEqual(
            arm_a.replace(_ARM_LAYOUT["A"], "GUIDANCE"),
            arm_b.replace(_ARM_LAYOUT["B"], "GUIDANCE"),
        )
        self.assertIn("Delegation is unavailable: do not call plan_garden.", arm_a)
        self.assertIn("Delegate that full plan with plan_garden", arm_b)
        for prompt in (arm_a, arm_b):
            self.assertIn("Use get_plant_info for spacing", prompt)
            self.assertIn("Use calculate_garden_layout and validate_garden_layout", prompt)
            self.assertIn("Traditional and uncertain claims are not enforced layout constraints.", prompt)

    def test_live_configuration_installs_the_prompt_and_tool_gate(self):
        seen = {}

        class SpyModel:
            def __init__(self, system_prompt=None):
                seen["prompt"] = system_prompt

            def complete(self, messages, tools):
                seen["tools"] = [item["function"]["name"] for item in tools]
                return {"content": "ok", "tool_calls": []}

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("agent.get_model", side_effect=lambda system_prompt=None: SpyModel(system_prompt)):
                run_agent(
                    "Plan a bed",
                    configuration="A",
                    trace_dir=tmp,
                    mcp_server_command=["/no/such/garden-mcp-server"],
                )
        self.assertEqual(seen["prompt"], planning_system_prompt("A"))
        self.assertIn("get_plant_info", seen["tools"])
        self.assertIn("validate_garden_layout", seen["tools"])
        self.assertNotIn("plan_garden", seen["tools"])
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("agent.get_model", side_effect=lambda system_prompt=None: SpyModel(system_prompt)):
                run_agent(
                    "Plan a bed",
                    configuration="B",
                    trace_dir=tmp,
                    mcp_server_command=["/no/such/garden-mcp-server"],
                )
        self.assertEqual(seen["prompt"], planning_system_prompt("B"))
        self.assertIn("plan_garden", seen["tools"])

    def test_both_configurations_finish_a_valid_layout_and_baseline_cannot_delegate(self):
        direct = _case(id="direct-layout", conditions={
            "llm": "mock",
            "mock": "demo",
            "configuration": "A",
            "memory": {"location": "Poughkeepsie, NY"},
            "execution_budget": 18,
            "mcp": {"mode": "unavailable"},
        })
        delegated = _case(id="delegated-layout", conditions={
            "llm": "mock",
            "mock": "demo",
            "configuration": "B",
            "memory": {"location": "Poughkeepsie, NY"},
            "execution_budget": 18,
            "mcp": {"mode": "unavailable"},
        })
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            baseline = _run(folder / "a", direct, DirectLayoutModel(), block_delegation=True)
            experimental = _run(folder / "b", delegated, DelegatingLayoutModel())
            arm_a = baseline["results"][0]
            arm_b = experimental["results"][0]
            info_a = _plant_info(arm_a["trace_path"])
            info_b = _plant_info(arm_b["trace_path"])
        self.assertEqual(arm_a["objective_result"], "unjudged")
        self.assertEqual(arm_b["objective_result"], "unjudged")
        self.assertEqual(arm_a["configuration"], "A")
        self.assertEqual(arm_b["configuration"], "B")
        self.assertEqual(arm_a["input"], arm_b["input"])
        self.assertEqual(arm_a["execution_budget"], 18)
        self.assertEqual(arm_b["execution_budget"], 18)
        self.assertEqual(arm_a["budget_source"], "execution_budget")
        self.assertEqual(arm_a["conditions_applied"]["memory_fields"], ["location"])
        self.assertEqual(arm_b["conditions_applied"]["memory_fields"], ["location"])
        self.assertEqual(arm_a["conditions_applied"]["guidance"], "garden_planning")
        self.assertEqual(arm_b["conditions_applied"]["guidance"], "garden_planning")
        offered_a = set(arm_a["investigation"]["tools_offered"])
        offered_b = set(arm_b["investigation"]["tools_offered"])
        self.assertEqual(offered_b - offered_a, {"plan_garden"})
        self.assertEqual(offered_a - offered_b, set())
        for name in (
            "get_plant_info",
            "get_companion_planting",
            "calculate_garden_layout",
            "validate_garden_layout",
            "load_skill",
            "get_weather_forecast",
            "get_frost_dates",
            "get_hardiness_zone",
        ):
            self.assertIn(name, offered_a)
            self.assertIn(name, offered_b)
        self.assertFalse(arm_a["delegated"])
        self.assertEqual(arm_a["delegation_denied_count"], 1)
        self.assertEqual(arm_a["investigation"]["nested_tool_calls"], [])
        self.assertEqual(arm_a["subagent_model_steps"], 0)
        self.assertEqual(arm_a["parent_tools"][0], "plan_garden")
        self.assertEqual(arm_a["investigation"]["parent_tool_calls"][0]["permission"], "denied")
        self.assertIn("unavailable", arm_a["investigation"]["parent_tool_calls"][0]["permission_reason"])
        self.assertTrue(arm_b["delegated"])
        self.assertEqual(arm_b["delegation_denied_count"], 0)
        self.assertEqual(
            [item["tool"] for item in arm_b["investigation"]["nested_tool_calls"]],
            ["get_plant_info", "calculate_garden_layout", "validate_garden_layout"],
        )
        self.assertGreater(arm_b["subagent_model_steps"], 0)
        self.assertEqual(arm_b["model_steps"], arm_b["parent_model_steps"] + arm_b["subagent_model_steps"])
        self.assertEqual(arm_a["model_steps"], arm_a["parent_model_steps"])
        self.assertIsInstance(arm_a["duration_ms"], float)
        self.assertIsInstance(arm_b["duration_ms"], float)
        for row in (arm_a, arm_b):
            self.assertTrue(row["feasible"])
            self.assertIs(row["investigation"]["validation_outcome"]["valid"], True)
            self.assertIs(row["investigation"]["validation_outcome"]["calculator_layout_match"], True)
            self.assertEqual(row["investigation"]["constraint_violations"], [])
            self.assertFalse(row["revised"])
            self.assertEqual(row["investigation"]["task_completion"], row["completion"])
        self.assertEqual(arm_a["completion"], "partial")
        self.assertEqual(arm_b["completion"], "completed")
        self.assertEqual(len(info_a), 1)
        self.assertEqual(info_a, info_b)
        self.assertEqual(info_a[0]["plant"], "tomato")

    def test_shared_budget_is_the_same_ceiling(self):
        script = {
            "responses": [
                {"tool_calls": [{"name": "get_plant_info", "arguments": {"plant": "lettuce"}}]},
                {"tool_calls": [{"name": "get_plant_info", "arguments": {"plant": "lettuce"}}]},
                {"tool_calls": [{"name": "get_plant_info", "arguments": {"plant": "lettuce"}}]},
                {"content": "Done."},
            ]
        }
        delegated_script = {
            "responses": [
                {"tool_calls": [{"name": "plan_garden", "arguments": {"task": "Look up lettuce."}}]},
                {"tool_calls": [{"name": "get_plant_info", "arguments": {"plant": "lettuce"}}]},
                {"content": "Planner done."},
                {"content": "Parent done."},
            ]
        }
        direct = _case(
            id="budget-a",
            conditions={
                "llm": "mock",
                "mock": script,
                "configuration": "A",
                "execution_budget": 2,
                "mcp": {"mode": "unavailable"},
            },
            criteria={
                "objective": [{"check": "stopped_reason_equals", "value": "step_limit"}],
                "subjective": [],
            },
        )
        delegated = _case(
            id="budget-b",
            conditions={
                "llm": "mock",
                "mock": delegated_script,
                "configuration": "B",
                "execution_budget": 2,
                "mcp": {"mode": "unavailable"},
            },
            criteria={
                "objective": [{"check": "stopped_reason_equals", "value": "step_limit"}],
                "subjective": [],
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            arm_a = run_suite(_write(folder / "a", [direct]), out_dir=folder / "a-out")["results"][0]
            arm_b = run_suite(_write(folder / "b", [delegated]), out_dir=folder / "b-out")["results"][0]
        self.assertEqual(arm_a["objective_result"], "pass")
        self.assertEqual(arm_b["objective_result"], "pass")
        self.assertEqual(arm_a["execution_budget"], arm_b["execution_budget"])
        self.assertEqual(arm_a["model_steps"], 2)
        self.assertEqual(arm_b["model_steps"], 2)
        self.assertEqual(arm_a["parent_model_steps"], 2)
        self.assertEqual(arm_a["subagent_model_steps"], 0)
        self.assertEqual(arm_b["parent_model_steps"], 1)
        self.assertEqual(arm_b["subagent_model_steps"], 1)
        self.assertFalse(arm_a["delegated"])
        self.assertTrue(arm_b["delegated"])
        self.assertNotIn("plan_garden", arm_a["investigation"]["tools_offered"])
        self.assertIn("plan_garden", arm_b["investigation"]["tools_offered"])

    def test_unconfigured_run_can_still_delegate(self):
        case = _case(
            id="default-delegate",
            conditions={
                "llm": "mock",
                "mock": {
                    "responses": [
                        {"tool_calls": [{"name": "plan_garden", "arguments": {"task": "Place lettuce."}}]},
                        {"content": "Planner summary."},
                        {"content": "Parent summary."},
                    ]
                },
                "mcp": {"mode": "unavailable"},
            },
            criteria={
                "objective": [
                    {"check": "permission_equals", "tool": "plan_garden", "value": "allowed"},
                ],
                "subjective": [],
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            row = run_suite(_write(folder, [case]), out_dir=folder / "out")["results"][0]
        self.assertEqual(row["objective_result"], "pass", row["run_error"])
        self.assertEqual(row["completion"], "partial")
        self.assertIsNone(row["configuration"])
        self.assertIsNone(row["execution_budget"])
        self.assertTrue(row["delegated"])
        self.assertEqual(row["delegation_denied_count"], 0)
        self.assertEqual(row["subagent_model_steps"], 1)
        self.assertEqual(row["investigation"]["tools_offered"], [])

    def test_cli_override_selects_baseline_and_rejects_unknown_values(self):
        case = _case(
            id="override-me",
            conditions={
                "llm": "mock",
                "mock": {
                    "responses": [
                        {"tool_calls": [{"name": "plan_garden", "arguments": {"task": "Place lettuce."}}]},
                        {"content": "I planned directly."},
                    ]
                },
                "configuration": "B",
                "execution_budget": 4,
                "mcp": {"mode": "unavailable"},
            },
            criteria={
                "objective": [
                    {"check": "permission_equals", "tool": "plan_garden", "value": "denied"},
                ],
                "subjective": [],
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = _write(folder, [case])
            with redirect_stdout(io.StringIO()):
                code = main([
                    "--cases", str(path),
                    "--configuration", "A",
                    "--out-dir", str(folder / "out"),
                ])
            saved = json.loads((folder / "out" / "results.json").read_text(encoding="utf-8"))
            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    main(["--cases", str(path), "--configuration", "C", "--out-dir", str(folder / "bad")])
            broken = _case(conditions={
                "llm": "mock",
                "mock": "demo",
                "configuration": "C",
                "mcp": {"mode": "unavailable"},
            })
            with self.assertRaises(EvalError):
                load_cases(_write(folder, [broken]))
            zero_budget = _case(conditions={
                "llm": "mock",
                "mock": "demo",
                "configuration": "A",
                "execution_budget": 0,
                "mcp": {"mode": "unavailable"},
            })
            with self.assertRaises(EvalError):
                load_cases(_write(folder, [zero_budget]))
        self.assertEqual(code, 0)
        self.assertEqual(saved["configuration"], "A")
        row = saved["results"][0]
        self.assertEqual(row["configuration"], "A")
        self.assertEqual(row["objective_result"], "pass")
        self.assertFalse(row["delegated"])
        self.assertEqual(row["delegation_denied_count"], 1)
        self.assertEqual(row["investigation"]["nested_tool_calls"], [])
        self.assertNotIn("plan_garden", row["investigation"]["tools_offered"])


if __name__ == "__main__":
    unittest.main()
