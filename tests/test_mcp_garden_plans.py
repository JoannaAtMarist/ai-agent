"""Garden-plan MCP tests, including a real local stdio client and server."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent import run_agent
from mcp_integration.client import GardenPlansSession, list_mcp_tools
from permissions.policy import check_tool
from subagents.garden_planner import planner_tool_schemas
from tools.registry import execute_tool

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_PATH = PROJECT_ROOT / "data" / "garden_plans" / "sample_raised_bed.json"
FAULT_SERVER = PROJECT_ROOT / "tests" / "mcp_fault_server.py"
SERVER_MARKER = "mcp_integration.server"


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


def _pids(marker: str) -> set[int]:
    try:
        output = subprocess.check_output(["ps", "-eo", "pid,cmd"], text=True)
    except (OSError, subprocess.CalledProcessError):
        return set()
    found = set()
    for line in output.splitlines():
        if marker not in line:
            continue
        try:
            pid = int(line.split(None, 1)[0])
        except (ValueError, IndexError):
            continue
        if pid != os.getpid():
            found.add(pid)
    return found


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


class GardenPlanMcpTests(unittest.TestCase):
    def test_permissions_allow_only_the_two_read_tools(self):
        for name in ("list_saved_garden_plans", "read_saved_garden_plan"):
            decision = check_tool(name)
            self.assertEqual(decision.status, "allowed", name)
            self.assertIn("Read-only", decision.reason)
        for name in ("write_saved_garden_plan", "read_file", "execute_shell", "not_a_real_tool"):
            self.assertEqual(check_tool(name).status, "denied", name)
        for name in ("list_saved_garden_plans", "read_saved_garden_plan"):
            with self.assertRaises(ValueError):
                execute_tool(name, {})
        planner_names = [item["function"]["name"] for item in planner_tool_schemas()]
        self.assertNotIn("read_saved_garden_plan", planner_names)
        self.assertNotIn("list_saved_garden_plans", planner_names)

    def test_stdio_server_lists_and_reads_the_sample_plan(self):
        expected = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(expected["label"], "SAMPLE")
        self.assertTrue(expected["sample"])
        before = _pids(SERVER_MARKER)
        session = GardenPlansSession()
        try:
            discovered = session.start()
            during = _pids(SERVER_MARKER) - before
            self.assertEqual(discovered["status"], "ok")
            self.assertEqual(discovered["transport"], "stdio")
            self.assertEqual(discovered["server"], SERVER_MARKER)
            self.assertGreaterEqual(discovered["duration_ms"], 0)
            offered = [item for item in discovered["tools"] if item["offered_to_model"]]
            self.assertEqual(
                [item["name"] for item in offered],
                ["list_saved_garden_plans", "read_saved_garden_plan"],
            )
            for item in offered:
                self.assertEqual(item["permission"], "allowed")
            self.assertTrue(during, "stdio server process was not started")
            listed = session.call_tool("list_saved_garden_plans", {})
            self.assertEqual(listed["status"], "ok")
            plans = listed["result"]["plans"]
            sample = next(item for item in plans if item["plan_id"] == "sample_raised_bed.json")
            self.assertEqual(sample["label"], "SAMPLE")
            self.assertTrue(sample["sample"])
            self.assertNotIn("bed", sample)
            read = session.call_tool("read_saved_garden_plan", {"plan_id": "sample_raised_bed.json"})
            self.assertEqual(read["status"], "ok")
            self.assertEqual(read["result"]["plan"], expected)
            self.assertGreaterEqual(read["duration_ms"], 0)
            rejected = session.call_tool("write_saved_garden_plan", {"plan_id": "sample_raised_bed.json"})
            self.assertFalse(rejected["result"]["ok"])
            self.assertNotIn("written", rejected["result"])
            self.assertCountEqual(
                [item["name"] for item in list_mcp_tools()],
                ["list_saved_garden_plans", "read_saved_garden_plan"],
            )
        finally:
            session.close()
        self.assertFalse(any(_alive(pid) for pid in during))

    def test_server_rejects_traversal_symlinks_and_missing_plans(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plans = root / "garden_plans"
            plans.mkdir()
            outside = root / "outside.json"
            outside.write_text(
                json.dumps({"secret": "SECRET_OUTSIDE_PLAN", "bed": {"length": "1 ft", "width": "1 ft"}}),
                encoding="utf-8",
            )
            saved = {
                "label": "bed",
                "location": "Poughkeepsie, NY",
                "bed": {"length": "8 ft", "width": "4 ft"},
                "sunlight": "full_sun",
                "plant_preferences": ["carrot"],
            }
            (plans / "bed.json").write_text(json.dumps(saved), encoding="utf-8")
            (plans / "notes.txt").write_text("SECRET_OUTSIDE_PLAN", encoding="utf-8")
            nested = plans / "nested"
            nested.mkdir()
            (nested / "hidden.json").write_text(json.dumps({"secret": "SECRET_OUTSIDE_PLAN"}), encoding="utf-8")
            os.symlink(outside, plans / "escape.json")
            os.symlink(plans / "bed.json", plans / "alias.json")
            (plans / "dir.json").mkdir()
            (plans / "huge.json").write_text("A" * 70_000, encoding="utf-8")
            before = set(os.listdir(plans))
            session = GardenPlansSession(plans_dir=plans)
            try:
                discovered = session.start()
                self.assertEqual(discovered["status"], "ok")
                listed = session.call_tool("list_saved_garden_plans", {})["result"]
                self.assertTrue(listed["ok"])
                ids = [item["plan_id"] for item in listed["plans"]]
                self.assertEqual(ids, ["bed.json", "huge.json"])
                self.assertNotIn("SECRET_OUTSIDE_PLAN", json.dumps(listed))
                read = session.call_tool("read_saved_garden_plan", {"plan_id": "bed.json"})
                self.assertEqual(read["result"]["plan"], saved)
                for plan_id in (
                    "../outside.json",
                    "..\\outside.json",
                    str(outside),
                    "nested/hidden.json",
                    "notes.txt",
                    "escape.json",
                    "alias.json",
                    "dir.json",
                    "bed.json/../../outside.json",
                    "",
                    "nosuch.json",
                ):
                    result = session.call_tool("read_saved_garden_plan", {"plan_id": plan_id})["result"]
                    dumped = json.dumps(result)
                    self.assertIsNot(result.get("ok"), True, plan_id)
                    self.assertNotIn("plan", result, plan_id)
                    self.assertNotIn("SECRET_OUTSIDE_PLAN", dumped, plan_id)
                    self.assertNotIn("1 ft", dumped, plan_id)
                missing = session.call_tool("read_saved_garden_plan", {"plan_id": "missing.json"})["result"]
                self.assertEqual(missing["error"], "not_found")
                self.assertNotIn("carrot", json.dumps(missing))
                huge = session.call_tool("read_saved_garden_plan", {"plan_id": "huge.json"})["result"]
                self.assertEqual(huge["error"], "plan_too_large")
                self.assertNotIn("A" * 50, json.dumps(huge))
                self.assertEqual(set(os.listdir(plans)), before)
            finally:
                session.close()

    def test_agent_discovers_mcp_tools_and_the_model_chooses_them(self):
        expected = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
        seen_pids: list[int] = []

        class ChoosingModel:
            def complete(self, messages, tools):
                names = [item["function"]["name"] for item in tools]
                if "read_saved_garden_plan" not in names or "list_saved_garden_plans" not in names:
                    raise AssertionError(f"MCP tools were not offered: {names}")
                if "write_saved_garden_plan" in names:
                    raise AssertionError("write tool was offered")
                called = [message["name"] for message in messages if message["role"] == "tool"]
                if not called:
                    seen_pids.extend(_pids(SERVER_MARKER))
                    return _call("list_saved_garden_plans", {}, "list-plans")
                if called == ["list_saved_garden_plans"]:
                    payload = json.loads(messages[-1]["content"])
                    plan_id = payload["plans"][0]["plan_id"]
                    return _call("read_saved_garden_plan", {"plan_id": plan_id}, "read-plan")
                return _say("Read the saved sample plan.")

        with tempfile.TemporaryDirectory() as tmp:
            result = run_agent(
                "Read the saved sample garden plan.",
                model=ChoosingModel(),
                trace_dir=tmp,
                max_steps=4,
            )
        self.assertEqual(result["stopped_reason"], "completed")
        self.assertEqual(
            [item["tool"] for item in result["trace"]],
            ["list_saved_garden_plans", "read_saved_garden_plan"],
        )
        read = result["trace"][1]
        self.assertEqual(read["permission"], "allowed")
        self.assertTrue(read["mcp"])
        self.assertIsInstance(read["duration_ms"], (int, float))
        self.assertEqual(read["result"]["plan"], expected)
        events = result["events"]
        self.assertEqual(events[1]["event"], "mcp_discovery")
        self.assertEqual(events[1]["status"], "ok")
        self.assertLess(
            next(index for index, event in enumerate(events) if event["event"] == "mcp_discovery"),
            next(index for index, event in enumerate(events) if event.get("tool") == "read_saved_garden_plan"),
        )
        mcp_calls = [event for event in events if event["event"] == "mcp_call"]
        self.assertEqual([event["tool"] for event in mcp_calls], ["list_saved_garden_plans", "read_saved_garden_plan"])
        self.assertEqual(mcp_calls[1]["status"], "ok")
        self.assertEqual(mcp_calls[1]["arguments"]["plan_id"], "sample_raised_bed.json")
        self.assertTrue(seen_pids)
        self.assertFalse(any(_alive(pid) for pid in seen_pids))

    def test_unapproved_tool_is_denied_before_mcp_and_writes_nothing(self):
        class RogueModel:
            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    return _say("Blocked.")
                return _call("write_saved_garden_plan", {"plan_id": "new.json"}, "write")

        before = set(path.name for path in (PROJECT_ROOT / "data" / "garden_plans").iterdir())
        with tempfile.TemporaryDirectory() as tmp:
            result = run_agent("Save a plan", model=RogueModel(), trace_dir=tmp)
        self.assertEqual(result["trace"][0]["permission"], "denied")
        self.assertEqual(result["trace"][0]["result"]["error"], "Tool blocked by permission policy")
        self.assertNotIn("mcp", result["trace"][0])
        self.assertFalse(any(event["event"] == "mcp_call" for event in result["events"]))
        self.assertEqual(set(path.name for path in (PROJECT_ROOT / "data" / "garden_plans").iterdir()), before)

    def test_unavailable_server_does_not_invent_a_plan(self):
        class SilentModel:
            def complete(self, messages, tools):
                names = [item["function"]["name"] for item in tools]
                if "read_saved_garden_plan" in names:
                    raise AssertionError("MCP tools were offered without a server")
                return _say("No saved plan was read.")

        with tempfile.TemporaryDirectory() as tmp:
            result = run_agent(
                "Read the saved sample garden plan.",
                model=SilentModel(),
                trace_dir=tmp,
                mcp_server_command=["/no/such/garden-mcp-server"],
            )
        self.assertEqual(result["stopped_reason"], "completed")
        self.assertEqual(result["trace"], [])
        discovery = result["events"][1]
        self.assertEqual(discovery["event"], "mcp_discovery")
        self.assertEqual(discovery["status"], "error")
        self.assertEqual(discovery["error"]["error"], "mcp_unavailable")
        self.assertNotIn("Poughkeepsie", json.dumps(result["trace"]))
        self.assertNotIn("8 ft", result["answer"])

    def test_timeout_and_malformed_responses_stay_errors(self):
        class ListModel:
            def __init__(self):
                self.tools = []

            def complete(self, messages, tools):
                self.tools = [item["function"]["name"] for item in tools]
                if any(message["role"] == "tool" for message in messages):
                    return _say("The MCP call failed.")
                return _call("list_saved_garden_plans", {}, "list-plans")

        fault = [sys.executable, str(FAULT_SERVER)]
        with tempfile.TemporaryDirectory() as tmp:
            timeout_model = ListModel()
            timed = run_agent(
                "List saved plans",
                model=timeout_model,
                trace_dir=tmp,
                mcp_timeout=0.6,
                mcp_server_command=fault,
                mcp_server_env={"MCP_FAULT": "timeout"},
            )
            malformed_model = ListModel()
            malformed = run_agent(
                "List saved plans",
                model=malformed_model,
                trace_dir=tmp,
                mcp_server_command=fault,
                mcp_server_env={"MCP_FAULT": "malformed"},
            )
        self.assertNotIn("write_saved_garden_plan", timeout_model.tools)
        self.assertIn("list_saved_garden_plans", timeout_model.tools)
        timeout_result = timed["trace"][0]["result"]
        self.assertEqual(timeout_result["error"], "mcp_timeout")
        self.assertNotIn("plans", timeout_result)
        write_tool = next(item for item in timed["events"][1]["tools"] if item["name"] == "write_saved_garden_plan")
        self.assertEqual(write_tool["permission"], "denied")
        self.assertFalse(write_tool["offered_to_model"])
        malformed_result = malformed["trace"][0]["result"]
        self.assertEqual(malformed_result["error"], "malformed_mcp_response")
        self.assertNotIn("plan", malformed_result)
        self.assertNotIn("8 ft", json.dumps(malformed_result))
        self.assertNotIn("carrot", json.dumps(malformed_result))

    def test_trace_redacts_secret_shaped_plan_text(self):
        secret = "sk-mcpRedactionKey99"
        with tempfile.TemporaryDirectory() as tmp:
            plans = Path(tmp) / "plans"
            plans.mkdir()
            (plans / "secret.json").write_text(
                json.dumps({"label": "secret", "note": secret, "bed": {"length": "8 ft", "width": "4 ft"}}),
                encoding="utf-8",
            )
            traces = Path(tmp) / "traces"

            class ReadModel:
                def complete(self, messages, tools):
                    if any(message["role"] == "tool" for message in messages):
                        return _say("Read the plan.")
                    return _call("read_saved_garden_plan", {"plan_id": "secret.json"}, "read-secret")

            result = run_agent(
                "Read the saved plan.",
                model=ReadModel(),
                trace_dir=traces,
                mcp_plans_dir=plans,
            )
            saved = Path(result["trace_path"]).read_text(encoding="utf-8")
        self.assertEqual(result["trace"][0]["result"]["plan"]["bed"]["length"], "8 ft")
        self.assertNotIn(secret, saved)
        self.assertNotIn(secret, json.dumps(result))
        self.assertIn("[REDACTED]", saved)


if __name__ == "__main__":
    unittest.main()
