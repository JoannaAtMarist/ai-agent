"""Deterministic garden-planning skill and subagent tests. No network."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent import run_agent
from permissions.policy import check_tool
from skills.loader import list_skills, load_skill
from subagents.garden_planner import (
    PLANNER_TOOL_NAMES,
    check_subagent_tool,
    planner_step_limit,
    run_garden_planner,
)
from tools.registry import TOOL_SCHEMAS, execute_tool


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


def _tool_payloads(messages):
    return [json.loads(message["content"]) for message in messages if message["role"] == "tool"]


def _placements(layout):
    return [
        {"plant": item["plant"], "x": f"{item['x_in']} in", "y": f"{item['y_in']} in"}
        for item in layout["placements"]
    ]


class GardenPlanningTests(unittest.TestCase):
    def setUp(self):
        self._traces = tempfile.TemporaryDirectory()
        self.trace_dir = self._traces.name

    def tearDown(self):
        self._traces.cleanup()

    def test_skill_loads_from_disk_and_separates_traditional_claims(self):
        names = [item["name"] for item in list_skills()]
        self.assertIn("garden_planning", names)
        skill = load_skill("garden_planning")
        self.assertNotIn("error", skill)
        self.assertEqual(skill["source"], "skills/garden_planning/SKILL.md")
        text = skill["instructions"]
        self.assertIn("Traditional and uncertain claims are not enforced layout constraints.", text)
        self.assertIn("get_plant_info", text)
        self.assertIn("get_companion_planting", text)
        self.assertIn("calculate_garden_layout", text)
        self.assertIn("validate_garden_layout", text)
        self.assertIn("Do not invent", text)
        for name in ("load_skill", "plan_garden", *PLANNER_TOOL_NAMES):
            decision = check_tool(name)
            self.assertEqual(decision.status, "allowed", name)
            self.assertIn("Read-only", decision.reason)
        self.assertEqual(check_subagent_tool("get_plant_info").status, "allowed")
        self.assertEqual(check_subagent_tool("get_weather_forecast").status, "denied")
        self.assertEqual(check_subagent_tool("plan_garden").status, "denied")
        self.assertIn("cannot delegate", check_subagent_tool("plan_garden").reason)
        missing = load_skill("not_a_skill")
        self.assertEqual(missing["error"], "unknown_skill")
        self.assertNotIn("instructions", missing)
        self.assertIn("garden_planning", missing["available"])

    def test_parent_loads_the_skill_and_delegates(self):
        parent_tools = [item["function"]["name"] for item in TOOL_SCHEMAS]
        for name in ("plan_garden", "load_skill", "calculate_garden_layout", "get_weather_forecast"):
            self.assertIn(name, parent_tools)

        class PlanningModel:
            def complete(self, messages, tools):
                names = {item["function"]["name"] for item in tools}
                if "plan_garden" in names:
                    payloads = _tool_payloads(messages)
                    if not payloads:
                        return _call("load_skill", {"name": "garden_planning"}, "skill")
                    if payloads[-1].get("name") == "garden_planning":
                        if "Traditional and uncertain claims are not enforced layout constraints." not in payloads[-1]["instructions"]:
                            raise AssertionError("loaded skill is missing the companion rule")
                        return _call("plan_garden", {
                            "task": "Place four tomatoes in the raised bed.",
                            "constraints": {
                                "bed_length": "8 ft",
                                "bed_width": "4 ft",
                                "sunlight": "full_sun",
                                "plants": ["tomato"],
                            },
                            "context": "The user asked for four tomato plants.",
                        }, "plan")
                    return _say("Delegated plan: " + payloads[-1]["summary"])
                joined = "\n".join(message.get("content") or "" for message in messages)
                if "Traditional and uncertain claims are not enforced layout constraints." not in joined:
                    raise AssertionError("planner did not receive the loaded skill")
                if "plan_garden" in names:
                    raise AssertionError("planner was offered delegation")
                payloads = _tool_payloads(messages)
                called = [message["name"] for message in messages if message["role"] == "tool"]
                if not called:
                    return _call("get_plant_info", {"plant": "tomato"}, "info")
                if called == ["get_plant_info"]:
                    return _call("calculate_garden_layout", {
                        "bed": {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
                        "plants": [{"plant": "tomato", "quantity": 4}],
                    }, "calc")
                if payloads[-1].get("ok"):
                    return _call("validate_garden_layout", {
                        "bed": {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
                        "placements": _placements(payloads[-1]),
                    }, "check")
                return _say("Four tomato plants fit. Validation passed.")

        result = run_agent("Lay out four tomatoes", model=PlanningModel(), trace_dir=self.trace_dir)
        self.assertEqual(result["stopped_reason"], "completed")
        self.assertEqual([item["tool"] for item in result["trace"]], ["load_skill", "plan_garden"])
        outcome = result["trace"][1]["result"]
        self.assertEqual(outcome["stopped_reason"], "completed")
        self.assertTrue(outcome["validation"]["valid"])
        self.assertTrue(outcome["validation_used_calculator_layout"])
        self.assertEqual(outcome["layout"]["crops"][0]["feasible_quantity"], 4)
        self.assertEqual(len(result["trace"][1]["nested_trace"]), 3)
        saved = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))
        events = saved["events"]
        self.assertEqual(
            [event["event"] for event in events if event["event"] in {"skill_loaded", "subagent_handoff", "subagent_result"}],
            ["skill_loaded", "subagent_handoff", "skill_loaded", "subagent_result"],
        )
        parent_skill = next(event for event in events if event["event"] == "skill_loaded" and "subagent" not in event)
        child_skill = next(event for event in events if event["event"] == "skill_loaded" and event.get("subagent") == "garden_planner")
        self.assertEqual(parent_skill["skill"], "garden_planning")
        self.assertTrue(child_skill["supplied_to_model"])
        self.assertIn("calculate_garden_layout", child_skill["instructions"])
        handoff = next(event for event in events if event["event"] == "subagent_handoff")
        self.assertEqual(handoff["constraints"]["plants"], ["tomato"])
        self.assertGreaterEqual(handoff["max_steps"], 15)
        nested_tools = [
            event["tool"]
            for event in events
            if event["event"] == "llm_tool_selection" and event.get("subagent") == "garden_planner"
        ]
        self.assertEqual(nested_tools, ["get_plant_info", "calculate_garden_layout", "validate_garden_layout"])
        self.assertIn("Four tomato plants fit", result["answer"])

    def test_planner_revises_an_invalid_layout_and_validates_the_calculator_result(self):
        class RevisingModel:
            def complete(self, messages, tools):
                names = {item["function"]["name"] for item in tools}
                if names != set(PLANNER_TOOL_NAMES):
                    raise AssertionError(names)
                payloads = _tool_payloads(messages)
                called = [message["name"] for message in messages if message["role"] == "tool"]
                if not called:
                    return _call("get_plant_info", {"plant": "tomato"}, "info")
                if called == ["get_plant_info"]:
                    return _call("calculate_garden_layout", {
                        "bed": {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
                        "plants": [{"plant": "tomato", "quantity": 10}],
                    }, "too-many")
                if payloads[-1].get("error") == "impossible_layout":
                    return _call("calculate_garden_layout", {
                        "bed": {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
                        "plants": [{"plant": "tomato", "quantity": payloads[-1]["feasible_quantity"]}],
                    }, "fit")
                if payloads[-1].get("ok") and "validate_garden_layout" not in called:
                    return _call("validate_garden_layout", {
                        "bed": {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
                        "placements": [{"plant": "tomato", "x": "1 in", "y": "1 in"}],
                    }, "bad")
                if payloads[-1].get("calculator_layout_match") is False:
                    layout = next(item for item in payloads if item.get("ok"))
                    return _call("validate_garden_layout", {
                        "bed": {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
                        "placements": _placements(layout),
                    }, "good")
                if not payloads[-1].get("valid") or not payloads[-1].get("calculator_layout_match"):
                    raise AssertionError(payloads[-1])
                return _say("Revised to the feasible count and validated the calculator layout.")

        result = run_garden_planner(
            "Place tomatoes.",
            constraints={"plants": ["tomato"], "bed_length": "8 ft", "bed_width": "4 ft", "sunlight": "full_sun"},
            model=RevisingModel(),
            max_steps=8,
        )
        outcome = result["outcome"]
        self.assertEqual(outcome["stopped_reason"], "completed")
        self.assertTrue(outcome["revised"])
        self.assertTrue(outcome["validation"]["valid"], outcome["validation"]["violations"])
        self.assertTrue(outcome["validation_used_calculator_layout"])
        self.assertEqual(outcome["layout"]["crops"][0]["feasible_quantity"], 4)
        matches = [item.get("calculator_layout_match") for item in result["nested_trace"] if item["tool"] == "validate_garden_layout"]
        self.assertEqual(matches, [False, True])
        self.assertFalse(any("outside the bed" in item for item in outcome["unresolved_constraints"]))
        self.assertTrue(outcome["limitations"])

    def test_parent_trace_records_denied_subagent_tools(self):
        class RoguePlanner:
            def complete(self, messages, tools):
                names = {item["function"]["name"] for item in tools}
                if "plan_garden" in names:
                    if any(message["role"] == "tool" for message in messages):
                        return _say("The planner was blocked.")
                    return _call("plan_garden", {"task": "Place lettuce."}, "plan")
                called = [message["name"] for message in messages if message["role"] == "tool"]
                if "execute_shell" not in called:
                    return _call("execute_shell", {}, "shell")
                if "get_weather_forecast" not in called:
                    return _call("get_weather_forecast", {"location": "Poughkeepsie, NY"}, "weather")
                if "plan_garden" not in called:
                    return _call("plan_garden", {"task": "Plan again."}, "again")
                return _say("Stopped after the denials.")

        executed = []

        def spy(name, args):
            executed.append(name)
            return execute_tool(name, args)

        with mock.patch("subagents.garden_planner.execute_tool", side_effect=spy):
            result = run_agent("Place lettuce", model=RoguePlanner(), trace_dir=self.trace_dir)
        self.assertEqual(executed, [])
        self.assertEqual(result["stopped_reason"], "completed")
        denied = [
            event for event in result["events"]
            if event["event"] == "permission_decision" and event.get("subagent") == "garden_planner"
        ]
        self.assertEqual(
            [event["tool"] for event in denied],
            ["execute_shell", "get_weather_forecast", "plan_garden"],
        )
        self.assertTrue(all(event["status"] == "denied" for event in denied))
        self.assertIn("cannot use this tool", denied[1]["reason"])
        self.assertIn("cannot delegate", denied[2]["reason"])
        parent_permission = next(
            event for event in result["events"]
            if event["event"] == "permission_decision" and event["tool"] == "plan_garden" and "subagent" not in event
        )
        self.assertEqual(parent_permission["status"], "allowed")
        nested = result["trace"][0]["nested_trace"]
        self.assertTrue(all(item["permission"] == "denied" for item in nested))
        self.assertTrue(all(item["result"]["error"] == "Tool blocked by permission policy" for item in nested))

    def test_step_limit_is_recorded_on_the_parent_trace(self):
        class LimitedPlanner:
            def complete(self, messages, tools):
                names = {item["function"]["name"] for item in tools}
                if "plan_garden" in names:
                    if any(message["role"] == "tool" for message in messages):
                        return _say("The planner stopped.")
                    return _call("plan_garden", {"task": "Keep looking up lettuce."}, "plan")
                return _call("get_plant_info", {"plant": "lettuce"}, "info")

        result = run_agent(
            "Plan lettuce",
            model=LimitedPlanner(),
            trace_dir=self.trace_dir,
            subagent_max_steps=2,
        )
        outcome = result["trace"][0]["result"]
        self.assertEqual(result["stopped_reason"], "completed")
        self.assertEqual(outcome["stopped_reason"], "step_limit")
        self.assertEqual(outcome["steps_used"], 2)
        self.assertEqual(len(result["trace"][0]["nested_trace"]), 2)
        self.assertIn("step limit", outcome["summary"].lower())
        recorded = next(event for event in result["events"] if event["event"] == "subagent_result")
        self.assertEqual(recorded["stopped_reason"], "step_limit")
        self.assertEqual(recorded["subagent"], "garden_planner")

    def test_planner_budget_can_reach_15_steps(self):
        class LoopingModel:
            def __init__(self):
                self.calls = 0

            def complete(self, messages, tools):
                self.calls += 1
                return _call("get_plant_info", {"plant": "lettuce"}, f"info-{self.calls}")

        self.assertGreaterEqual(planner_step_limit(None), 15)
        self.assertEqual(planner_step_limit(None), 16)
        with mock.patch.dict(os.environ, {"MAX_GARDEN_PLANNER_STEPS": "20"}):
            self.assertEqual(planner_step_limit(None), 20)
        with self.assertRaises(ValueError):
            planner_step_limit(0)
        model = LoopingModel()
        result = run_garden_planner("Keep going.", model=model, max_steps=15)
        self.assertEqual(model.calls, 15)
        self.assertEqual(result["outcome"]["stopped_reason"], "step_limit")
        self.assertEqual(result["outcome"]["steps_used"], 15)
        self.assertEqual(len(result["nested_trace"]), 15)
        self.assertTrue(all(item["tool"] == "get_plant_info" for item in result["nested_trace"]))

    def test_recursive_delegation_is_refused(self):
        class ReenteringModel:
            def complete(self, messages, tools):
                self.nested = run_garden_planner("Plan again.", model=self, max_steps=2)
                return _say("Outer planner finished.")

        model = ReenteringModel()
        outer = run_garden_planner("Plan the bed.", model=model, max_steps=2)
        self.assertEqual(outer["outcome"]["stopped_reason"], "completed")
        self.assertEqual(model.nested["outcome"]["error"], "recursive_delegation")
        self.assertEqual(model.nested["outcome"]["stopped_reason"], "error")
        self.assertEqual(model.nested["nested_trace"], [])
        self.assertEqual(model.nested["events"], [])

    def test_main_agent_can_call_the_layout_tool_directly(self):
        class DirectModel:
            def complete(self, messages, tools):
                names = {item["function"]["name"] for item in tools}
                if "calculate_garden_layout" not in names or "plan_garden" not in names:
                    raise AssertionError(names)
                if any(message["role"] == "tool" for message in messages):
                    return _say("Used the layout tool directly.")
                return _call("calculate_garden_layout", {
                    "bed": {"length": "8 ft", "width": "4 ft"},
                    "plants": [{"plant": "tomato", "quantity": 4}],
                }, "direct")

        result = run_agent("Lay out four tomatoes", model=DirectModel(), trace_dir=self.trace_dir)
        self.assertEqual(result["trace"][0]["tool"], "calculate_garden_layout")
        self.assertNotIn("nested_trace", result["trace"][0])
        self.assertEqual(result["trace"][0]["result"]["crops"][0]["feasible_quantity"], 4)
        self.assertFalse(any(event["event"] == "subagent_handoff" for event in result["events"]))

    def test_traditional_companion_advice_stays_out_of_unresolved_constraints(self):
        class CompanionModel:
            def complete(self, messages, tools):
                payloads = _tool_payloads(messages)
                called = [message["name"] for message in messages if message["role"] == "tool"]
                if not called:
                    return _call("get_plant_info", {"plant": "bean"}, "bean")
                if called == ["get_plant_info"]:
                    return _call("get_plant_info", {"plant": "onion"}, "onion")
                if called == ["get_plant_info", "get_plant_info"]:
                    return _call("get_companion_planting", {"plant": "bean", "other": "onion"}, "pair")
                if called[-1] == "get_companion_planting":
                    relationship = payloads[-1]["relationships"][0]
                    if relationship["evidence"] != "traditional" or relationship["enforced_constraint"]:
                        raise AssertionError(relationship)
                    return _call("calculate_garden_layout", {
                        "bed": {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
                        "plants": [{"plant": "bean"}, {"plant": "onion"}],
                    }, "calc")
                if payloads[-1].get("ok"):
                    return _call("validate_garden_layout", {
                        "bed": {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
                        "placements": _placements(payloads[-1]),
                    }, "check")
                return _say("The bean and onion caution is traditional advice, not an enforced constraint.")

        result = run_garden_planner(
            "Consider beans and onions.",
            constraints={"plants": ["bean", "onion"], "sunlight": "full_sun"},
            model=CompanionModel(),
            max_steps=6,
        )
        outcome = result["outcome"]
        self.assertTrue(outcome["validation"]["valid"], outcome["validation"])
        self.assertTrue(outcome["validation_used_calculator_layout"])
        finding = outcome["validation"]["companion_findings"][0]
        self.assertEqual(finding["plants"], ["bean", "onion"])
        self.assertEqual(finding["evidence"], "traditional")
        self.assertFalse(finding["enforced_constraint"])
        self.assertFalse(any("incompatible" in item.lower() for item in outcome["unresolved_constraints"]))
        self.assertTrue(any("sunlight" in item.lower() for item in outcome["unresolved_constraints"]))
        self.assertFalse(any("No plant-info result" in item for item in outcome["unresolved_constraints"]))

    def test_unknown_skill_does_not_invent_a_procedure(self):
        class MissingSkillModel:
            def complete(self, messages, tools):
                payloads = _tool_payloads(messages)
                if payloads:
                    if payloads[-1].get("error") != "unknown_skill" or "instructions" in payloads[-1]:
                        raise AssertionError(payloads[-1])
                    return _say("That skill is not available.")
                return _call("load_skill", {"name": "../garden_planning"}, "bad")

        result = run_agent("Plan a bed", model=MissingSkillModel(), trace_dir=self.trace_dir)
        self.assertEqual(result["trace"][0]["result"]["error"], "unknown_skill")
        self.assertFalse(any(event["event"] == "skill_loaded" for event in result["events"]))
        self.assertNotIn("calculate_garden_layout", result["answer"])


if __name__ == "__main__":
    unittest.main()
