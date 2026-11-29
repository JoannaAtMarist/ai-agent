"""Offline smoke tests; use python -m unittest discover -s tests -v."""
import tempfile
import unittest
from pathlib import Path
from agent import run_agent
from permissions.policy import check_tool
from memory.store import load_profile, save_profile

class StarterTests(unittest.TestCase):
    def setUp(self):
        self._traces = tempfile.TemporaryDirectory()
        self.trace_dir = self._traces.name

    def tearDown(self):
        self._traces.cleanup()

    def test_demo_tool_loop(self):
        result=run_agent("Plan my week", trace_dir=self.trace_dir)
        self.assertEqual(result["stopped_reason"], "completed")
        self.assertEqual([t["tool"] for t in result["trace"]],["get_assignments","get_events"])
        self.assertIn("sample-data",result["answer"])
        self.assertEqual(result["request"], "Plan my week")
        self.assertTrue(result["trace_id"])
        self.assertEqual(result["events"][0]["event"], "user_request")
        self.assertEqual(result["events"][1]["event"], "mcp_discovery")
        self.assertEqual(result["events"][2]["event"], "memory_retrieval")
        self.assertEqual(result["events"][3]["event"], "llm_tool_selection")
        self.assertEqual(result["events"][3]["tool"], "get_assignments")
        self.assertEqual(result["events"][-1]["event"], "final_response")
        self.assertTrue(Path(result["trace_path"]).is_file())

    def test_non_tool_question(self):
        result=run_agent("Hello", trace_dir=self.trace_dir)
        self.assertEqual(result["trace"],[])
        self.assertEqual(result["request"], "Hello")

    def test_step_limit(self):
        result=run_agent("Plan my week", max_steps=1, trace_dir=self.trace_dir)
        self.assertEqual(result["stopped_reason"],"step_limit")

    def test_permissions(self):
        self.assertEqual(check_tool("send_email").status,"approval_required")
        self.assertEqual(check_tool("execute_shell").status,"denied")
        self.assertEqual(check_tool("get_events").status,"allowed")

    def test_profile_persists(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"profile.json"
            save_profile(path,{"major":"Math","interests":["data"]})
            self.assertEqual(load_profile(path)["major"],"Math")

    def test_block_unauthorized_model_tool_call(self):
        class RogueModel:
            def complete(self,messages,tools):
                if any(x["role"]=="tool" for x in messages):
                    return {"content":"Blocked as expected","tool_calls":[]}
                return {"content":None,"tool_calls":[{"id":"x","type":"function","function":{"name":"place_trade","arguments":"{}"}}]}
        result=run_agent("Buy shares", model=RogueModel(), trace_dir=self.trace_dir)
        self.assertEqual(result["trace"][0]["permission"],"denied")
        self.assertEqual(result["stopped_reason"],"completed")

if __name__=="__main__": unittest.main()
