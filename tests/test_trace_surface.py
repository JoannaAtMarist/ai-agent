"""Trace fields, completion status, portable plan reads, and session reset."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent import run_agent
from mcp_integration.server import (
    _final_path_is_child,
    _list_portable,
    _read_portable,
    _use_dir_fd,
    _windows_attributes_rejected,
)
from memory.store import load_profile, save_profile
from permissions.policy import approve_and_commit, propose_memory_change
from subagents.garden_planner import planner_step_limit
from ui_session import clamp_step_limit, reset_conversation, tool_error_lines, trace_download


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


class TraceSurfaceTests(unittest.TestCase):
    def test_events_carry_run_id_links_and_completion(self):
        class Planner:
            def complete(self, messages, tools):
                names = {item["function"]["name"] for item in tools}
                called = [message["name"] for message in messages if message["role"] == "tool"]
                if "plan_garden" in names:
                    if not called:
                        return _call("load_skill", {"name": "garden_planning"}, "skill")
                    if called == ["load_skill"]:
                        return _call("plan_garden", {
                            "task": "Place lettuce.",
                            "constraints": {"plants": ["lettuce"], "bed_length": "4 ft", "bed_width": "2 ft"},
                        }, "plan")
                    return _say("Delegated.")
                if not called:
                    return _call("get_plant_info", {"plant": "lettuce"}, "info")
                return _say("Looked up lettuce.")

        with tempfile.TemporaryDirectory() as tmp:
            result = run_agent(
                "Plan the remembered bed.",
                model=Planner(),
                trace_dir=tmp,
                max_steps=15,
                subagent_max_steps=15,
            )
        self.assertEqual(result["max_steps"], 15)
        self.assertEqual(result["subagent_max_steps"], 15)
        self.assertEqual(result["stopped_reason"], "completed")
        self.assertEqual(result["completion"], "partial")
        events = result["events"]
        ids = [event["event_id"] for event in events]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(event["trace_id"] == result["trace_id"] for event in events))
        self.assertTrue(all(event["timestamp"] for event in events))
        parent_skill = next(
            event for event in events
            if event["event"] == "skill_loaded" and event["agent"] == "parent"
        )
        skill_call = next(
            event for event in events
            if event["event"] == "llm_tool_selection" and event["tool"] == "load_skill"
        )
        self.assertEqual(parent_skill["parent_event_id"], skill_call["event_id"])
        self.assertEqual(parent_skill["tool_call_id"], "skill")
        plan_call = next(
            event for event in events
            if event["event"] == "llm_tool_selection" and event["tool"] == "plan_garden" and event["agent"] == "parent"
        )
        nested = [event for event in events if event["agent"] == "garden_planner"]
        self.assertTrue(nested)
        self.assertTrue(all(event["parent_event_id"] == plan_call["event_id"] for event in nested))
        self.assertTrue(all(event["parent_step"] == plan_call["step"] for event in nested))
        handoff = next(event for event in nested if event["event"] == "subagent_handoff")
        self.assertEqual(handoff["max_steps"], 15)
        child_info = next(event for event in nested if event["event"] == "llm_tool_selection")
        child_permission = next(
            event for event in nested
            if event["event"] == "permission_decision" and event["tool_call_id"] == child_info["tool_call_id"]
        )
        child_result = next(
            event for event in nested
            if event["event"] == "tool_result" and event["tool_call_id"] == child_info["tool_call_id"]
        )
        self.assertEqual(child_permission["agent"], "garden_planner")
        self.assertEqual(child_result["step"], child_info["step"])
        self.assertIsNone(child_result["error"])
        self.assertGreaterEqual(child_result["duration_ms"], 0)
        self.assertEqual(result["events"][-1]["completion"], "partial")

    def test_completion_distinguishes_tool_failure_partial_and_step_limit(self):
        class OneTool:
            def __init__(self, name, arguments, call_id):
                self.name = name
                self.arguments = arguments
                self.call_id = call_id

            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    return _say("Stopped.")
                return _call(self.name, self.arguments, self.call_id)

        class TwoTools:
            def complete(self, messages, tools):
                called = [message["name"] for message in messages if message["role"] == "tool"]
                if not called:
                    return _call("get_plant_info", {"plant": "lettuce"}, "ok")
                if called == ["get_plant_info"]:
                    return _call("get_weather", {"location": "Paris"}, "bad")
                return _say("One lookup worked and one tool failed.")

        with tempfile.TemporaryDirectory() as tmp:
            failed = run_agent("Nope", model=OneTool("place_trade", {}, "trade"), trace_dir=tmp)
            partial = run_agent("Check", model=TwoTools(), trace_dir=tmp)
            limited = run_agent("Plan my week", max_steps=1, trace_dir=tmp)
            waiting = run_agent(
                "Remember Boston, MA.",
                model=OneTool("save_garden_memory", {"location": "Boston, MA"}, "save"),
                trace_dir=tmp,
            )
        self.assertEqual(failed["stopped_reason"], "completed")
        self.assertEqual(failed["completion"], "tool_failure")
        self.assertEqual(tool_error_lines(failed["events"]), [
            "parent step 1: place_trade: Tool blocked by permission policy",
        ])
        self.assertEqual(partial["completion"], "partial")
        self.assertEqual(partial["tool_error_count"], 1)
        self.assertEqual(limited["completion"], "step_limit")
        self.assertEqual(limited["stopped_reason"], "step_limit")
        self.assertEqual(waiting["completion"], "partial")
        self.assertTrue(waiting["pending_approvals"])
        self.assertEqual(planner_step_limit(10), 10)
        self.assertEqual(planner_step_limit(15), 15)
        self.assertEqual(clamp_step_limit("10", 5), 10)
        self.assertEqual(clamp_step_limit(15, 5), 15)
        self.assertEqual(clamp_step_limit(0, 5), 5)
        self.assertEqual(clamp_step_limit(100, 5), 30)

    def test_tool_error_text_is_redacted_in_the_saved_trace(self):
        secret = "sk-traceSurfaceSecret99"

        def leak(name, arguments):
            return {"error": f"lookup failed {secret}", "plant": "lettuce"}

        class Once:
            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    return _say(f"The tool failed with {secret}.")
                return _call("get_plant_info", {"plant": "lettuce"}, "leak")

        previous = os.environ.get("OPENAI_API_KEY")
        os.environ["OPENAI_API_KEY"] = secret
        try:
            with mock.patch("agent.execute_tool", side_effect=leak):
                with tempfile.TemporaryDirectory() as tmp:
                    result = run_agent("Look up lettuce.", model=Once(), trace_dir=tmp)
                    saved = Path(result["trace_path"]).read_text(encoding="utf-8")
        finally:
            if previous is None:
                os.environ.pop("OPENAI_API_KEY", None)
            else:
                os.environ["OPENAI_API_KEY"] = previous
        self.assertNotIn(secret, saved)
        self.assertNotIn(secret, json.dumps(result))
        self.assertIn("[REDACTED]", saved)
        error_event = next(event for event in result["events"] if event["event"] == "tool_result")
        self.assertIn("[REDACTED]", str(error_event["error"]))

    def test_approval_events_link_to_the_proposal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            memory = root / "profile.json"
            ledger = root / "ledger.json"
            traces = root / "traces"
            save_profile(memory, {"location": "Ithaca, NY"})
            result = run_agent(
                "Please remember Boston, MA.",
                load_profile(memory),
                model=_SaveModel(),
                trace_dir=traces,
            )
            proposal = result["pending_approvals"][0]
            approve_and_commit(memory, ledger, proposal, traces, result["trace_id"])
            saved = json.loads((traces / f"{result['trace_id']}.json").read_text(encoding="utf-8"))
        proposal_event = next(event for event in saved["events"] if event["event"] == "memory_change_proposed")
        decision = next(event for event in saved["events"] if event["event"] == "approval_decision")
        operation = next(event for event in saved["events"] if event["event"] == "memory_operation")
        self.assertEqual(decision["agent"], "application")
        self.assertEqual(operation["agent"], "application")
        self.assertEqual(decision["parent_event_id"], proposal_event["event_id"])
        self.assertEqual(operation["parent_event_id"], proposal_event["event_id"])
        self.assertEqual(operation["tool_call_id"], proposal_event["tool_call_id"])
        self.assertEqual(operation["trace_id"], result["trace_id"])
        self.assertNotEqual(decision["event_id"], operation["event_id"])

    def test_portable_reader_rejects_links_and_windows_path_escapes(self):
        if os.name == "posix":
            self.assertTrue(_use_dir_fd())
        self.assertTrue(_windows_attributes_rejected(0x400))
        self.assertTrue(_windows_attributes_rejected(0x10))
        self.assertFalse(_windows_attributes_rejected(0x80))
        root = Path(r"C:\plans")
        self.assertTrue(_final_path_is_child(root, "bed.json", r"\\?\C:\plans\bed.json"))
        self.assertFalse(_final_path_is_child(root, "bed.json", r"\\?\C:\other\bed.json"))
        self.assertFalse(_final_path_is_child(root, "bed.json", r"\\?\C:\plans\nested\bed.json"))
        self.assertFalse(_final_path_is_child(root, "../outside.json", r"\\?\C:\outside.json"))
        with tempfile.TemporaryDirectory() as tmp:
            plans = Path(tmp) / "garden_plans"
            plans.mkdir()
            outside = Path(tmp) / "outside.json"
            outside.write_text(json.dumps({"secret": "SECRET_OUTSIDE_PLAN"}), encoding="utf-8")
            (plans / "bed.json").write_text(
                json.dumps({"label": "bed", "bed": {"length": "4 ft", "width": "2 ft"}}),
                encoding="utf-8",
            )
            os.symlink(outside, plans / "escape.json")
            os.symlink(plans / "bed.json", plans / "alias.json")
            listed = _list_portable(plans)
            self.assertEqual([item["plan_id"] for item in listed["plans"]], ["bed.json"])
            self.assertNotIn("SECRET_OUTSIDE_PLAN", json.dumps(listed))
            read = _read_portable(plans, "bed.json")
            self.assertEqual(read["plan"]["label"], "bed")
            for plan_id in ("escape.json", "alias.json", "../outside.json", "nested/hidden.json"):
                rejected = _read_portable(plans, plan_id)
                self.assertNotEqual(rejected.get("ok"), True, plan_id)
                self.assertNotIn("SECRET_OUTSIDE_PLAN", json.dumps(rejected), plan_id)

    def test_reset_clears_the_session_and_leaves_notes_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "profile.json"
            save_profile(notes, {"location": "Ithaca, NY", "preferred_plants": ["lettuce"]})
            before = notes.read_bytes()
            state = {
                "last_result": {"trace_id": "abc", "answer": "old"},
                "pending": [{"proposal_id": "p1"}],
                "pending_trace_id": "abc",
                "last_decision": {"executed": True},
                "prompt_generation": 2,
            }
            reset_conversation(state)
            self.assertIsNone(state["last_result"])
            self.assertEqual(state["pending"], [])
            self.assertIsNone(state["pending_trace_id"])
            self.assertIsNone(state["last_decision"])
            self.assertEqual(state["prompt_generation"], 3)
            self.assertEqual(notes.read_bytes(), before)
            self.assertEqual(load_profile(notes)["location"], "Ithaca, NY")
            download = trace_download({"trace_id": "missing", "answer": "kept"})
            self.assertIn("kept", download)
            self.assertTrue(notes.is_file())


class _SaveModel:
    def complete(self, messages, tools):
        if any(message["role"] == "tool" for message in messages):
            return _say("Proposed.")
        return _call("save_garden_memory", {"location": "Boston, MA"}, "save-one")


if __name__ == "__main__":
    unittest.main()
