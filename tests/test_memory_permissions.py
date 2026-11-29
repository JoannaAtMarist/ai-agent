"""Deterministic memory and approval tests. No network and no live model."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent import run_agent
from memory.store import (
    build_turn_context,
    extract_explicit_facts,
    load_profile,
    render_turn_message,
    retrieve_relevant_profile,
    save_profile,
)
from permissions.policy import (
    approve_and_commit,
    check_tool,
    deny_memory_change,
    execute_granted,
    issue_grant,
    propose_memory_change,
)
from subagents.garden_planner import check_subagent_tool
from tools.registry import execute_tool

PROJECT = Path(__file__).resolve().parents[1]
NOTES = {
    "location": "Poughkeepsie, NY",
    "bed_length": "8 ft",
    "bed_width": "4 ft",
    "sunlight": "full_sun",
    "preferred_plants": ["lettuce", "basil"],
    "preferences": ["organic methods"],
    "interests": ["rain barrels"],
    "major": "Math",
}


def _call(name, arguments, call_id="mem-1"):
    return {
        "content": None,
        "tool_calls": [{
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)},
        }],
    }


def _say(text):
    return {"content": text, "tool_calls": []}


class MemoryPermissionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.memory = self.tmp / "profile.json"
        self.ledger = self.tmp / "ledger.json"
        self.traces = self.tmp / "traces"
        save_profile(self.memory, NOTES)
        self.before = self.memory.read_bytes()

    def tearDown(self):
        self._tmp.cleanup()

    def test_notes_survive_a_new_process(self):
        code = (
            "import json,sys\n"
            "from memory.store import load_profile\n"
            "notes = load_profile(sys.argv[1])\n"
            "print(json.dumps({\n"
            "  'location': notes['location'],\n"
            "  'bed_length': notes['bed_length'],\n"
            "  'sunlight': notes['sunlight'],\n"
            "  'preferred_plants': notes['preferred_plants'],\n"
            "  'preferences': notes['preferences'],\n"
            "  'major': notes['major'],\n"
            "}))\n"
        )
        completed = subprocess.run(
            [sys.executable, "-c", code, str(self.memory)],
            cwd=PROJECT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout), {
            "location": "Poughkeepsie, NY",
            "bed_length": "8 ft",
            "sunlight": "full_sun",
            "preferred_plants": ["lettuce", "basil"],
            "preferences": ["organic methods"],
            "major": "Math",
        })

    def test_retrieval_keeps_only_matching_fields(self):
        frost = retrieve_relevant_profile(NOTES, "Will frost hit tonight?")
        self.assertEqual(list(frost["included"]), ["location"])
        self.assertIn("bed_length", frost["omitted_fields"])
        self.assertIn("preferences", frost["omitted_fields"])
        self.assertEqual(frost["source"], "remembered")

        bed = retrieve_relevant_profile(NOTES, "How many lettuce plants fit in the bed?")
        self.assertEqual(set(bed["included"]), {"bed_length", "bed_width", "preferred_plants"})
        self.assertNotIn("location", bed["included"])
        self.assertNotIn("preferences", bed["included"])

        everything = retrieve_relevant_profile(NOTES, "What do you remember about my garden notes?")
        self.assertEqual(set(everything["included"]), {
            "location", "bed_length", "bed_width", "sunlight", "preferred_plants", "preferences", "interests",
        })

    def test_current_message_wins_without_writing(self):
        prompt = (
            "For this question the garden is in Boston, MA. The bed is 4 ft by 2 ft and it gets partial shade. "
            "I prefer kale. My gardening preference is extra compost."
        )
        context = build_turn_context(load_profile(self.memory), prompt)
        self.assertEqual(context["working_facts"]["location"], {"value": "Boston, MA", "source": "current_user_input"})
        self.assertEqual(context["working_facts"]["bed_length"]["value"], "4 ft")
        self.assertEqual(context["working_facts"]["sunlight"]["value"], "partial_shade")
        self.assertEqual(context["working_facts"]["preferred_plants"]["source"], "current_user_input")
        fields = {item["field"] for item in context["conflicts"]}
        self.assertIn("location", fields)
        self.assertIn("sunlight", fields)
        self.assertEqual(self.memory.read_bytes(), self.before)
        message = render_turn_message(prompt, context)
        self.assertIn("current_user_input", message)
        self.assertIn("Sample file data and model guesses are not stored notes.", message)
        for word in ("assignment", "homework", "deadline", "plan", "week", "event", "calendar", "schedule"):
            self.assertNotIn(word, render_turn_message("Hello", build_turn_context({}, "Hello")).lower())

    def test_explicit_facts_are_not_treated_as_stored_notes(self):
        facts = extract_explicit_facts(
            "I prefer lettuce and basil. My gardening preference is organic methods. "
            "The bed is 8 ft by 4 ft in Poughkeepsie, NY and it gets full sun."
        )
        self.assertEqual(facts["preferred_plants"], ["lettuce", "basil"])
        self.assertEqual(facts["preferences"], ["organic methods"])
        self.assertEqual(facts["bed_length"], "8 ft")
        self.assertEqual(facts["location"], "Poughkeepsie, NY")
        self.assertEqual(facts["sunlight"], "full_sun")
        self.assertNotIn("source", facts)

    def test_missing_and_corrupt_notes_do_not_crash_or_get_replaced(self):
        missing = self.tmp / "absent.json"
        loaded = load_profile(missing)
        self.assertEqual(loaded["_load_status"], "missing")
        self.assertEqual(retrieve_relevant_profile(loaded, "What do you remember?")["included"], {})
        self.assertFalse(missing.exists())

        corrupt = self.tmp / "bad.json"
        corrupt.write_text("{not json", encoding="utf-8")
        original = corrupt.read_bytes()
        broken = load_profile(corrupt)
        self.assertEqual(broken["_load_status"], "corrupted")
        self.assertEqual(broken["location"], "")

        class Quiet:
            def complete(self, messages, tools):
                return _say("I have no stored notes.")

        result = run_agent("Hello", broken, model=Quiet(), trace_dir=self.traces)
        self.assertEqual(result["stopped_reason"], "completed")
        retrieval = next(event for event in result["events"] if event.get("via") == "turn_context")
        self.assertEqual(retrieval["load_status"], "corrupted")
        self.assertEqual(retrieval["error"], "Stored garden notes could not be read. Continuing with empty notes.")
        self.assertEqual(corrupt.read_bytes(), original)
        self.assertFalse((self.tmp / "ledger.json").exists())

    def test_save_requires_a_matching_single_use_grant(self):
        proposal = propose_memory_change("save_garden_memory", {
            "location": "Albany, NY",
            "approved": True,
            "grant_id": "model-issued",
            "decision": "approved",
        })
        self.assertEqual(proposal["changes"], {"location": "Albany, NY"})
        self.assertEqual(execute_granted(self.memory, self.ledger, proposal, None)["outcome"], "unchanged")
        self.assertEqual(execute_granted(self.memory, self.ledger, proposal, {
            "grant_id": "forged",
            "proposal_id": proposal["proposal_id"],
            "decision": "approved",
        })["error"], "approval_mismatch")
        self.assertEqual(self.memory.read_bytes(), self.before)

        denied = deny_memory_change(proposal, self.traces, "deny-one", self.memory)
        self.assertFalse(denied["executed"])
        self.assertEqual(self.memory.read_bytes(), self.before)

        grant = issue_grant(self.ledger, proposal)
        first = execute_granted(self.memory, self.ledger, proposal, grant)
        self.assertTrue(first["executed"])
        self.assertEqual(load_profile(self.memory)["location"], "Albany, NY")
        self.assertEqual(load_profile(self.memory)["major"], "Math")
        second = execute_granted(self.memory, self.ledger, proposal, grant)
        self.assertEqual(second["error"], "approval_already_used")
        other = propose_memory_change("save_garden_memory", {"location": "Boston, MA"})
        stolen = execute_granted(self.memory, self.ledger, other, grant)
        self.assertEqual(stolen["error"], "approval_mismatch")
        self.assertEqual(load_profile(self.memory)["location"], "Albany, NY")
        self.assertNotIn("_load_status", self.memory.read_text(encoding="utf-8"))

    def test_deletion_removes_only_the_approved_fields(self):
        proposal = propose_memory_change("forget_garden_memory", {"fields": ["location", "sunlight"]})
        self.assertEqual(execute_granted(self.memory, self.ledger, proposal, None)["outcome"], "unchanged")
        self.assertEqual(load_profile(self.memory)["location"], "Poughkeepsie, NY")
        outcome = approve_and_commit(self.memory, self.ledger, proposal, self.traces, "forget-one")
        self.assertEqual(outcome["outcome"], "forgotten")
        kept = load_profile(self.memory)
        self.assertEqual(kept["location"], "")
        self.assertEqual(kept["sunlight"], "")
        self.assertEqual(kept["preferred_plants"], ["lettuce", "basil"])
        self.assertEqual(kept["preferences"], ["organic methods"])
        saved = json.loads((self.traces / "forget-one.json").read_text(encoding="utf-8"))
        decision = next(event for event in saved["events"] if event["event"] == "approval_decision")
        operation = next(event for event in saved["events"] if event["event"] == "memory_operation")
        self.assertEqual(decision["decision"], "approved")
        self.assertEqual(decision["source"], "application")
        self.assertTrue(operation["executed"])
        self.assertEqual(operation["outcome"], "forgotten")

    def test_model_cannot_approve_or_reuse_a_write(self):
        class Rogue:
            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    return _say("I saved it myself.")
                return {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "save",
                            "type": "function",
                            "function": {
                                "name": "save_garden_memory",
                                "arguments": json.dumps({
                                    "location": "Boston, MA",
                                    "approved": True,
                                    "decision": "approved",
                                    "grant_id": "self-approved",
                                }),
                            },
                        },
                        {
                            "id": "grant",
                            "type": "function",
                            "function": {"name": "issue_grant", "arguments": "{}"},
                        },
                        {
                            "id": "forget",
                            "type": "function",
                            "function": {
                                "name": "forget_garden_memory",
                                "arguments": json.dumps({"fields": ["preferred_plants"]}),
                            },
                        },
                    ],
                }

        result = run_agent(
            "Remember this for today only.",
            load_profile(self.memory),
            model=Rogue(),
            trace_dir=self.traces,
            max_steps=2,
        )
        self.assertEqual(self.memory.read_bytes(), self.before)
        self.assertFalse(self.ledger.exists())
        self.assertEqual([item["permission"] for item in result["trace"]], [
            "approval_required",
            "denied",
            "approval_required",
        ])
        self.assertFalse(result["trace"][0]["result"]["executed"])
        self.assertEqual(result["trace"][1]["result"]["error"], "Tool blocked by permission policy")
        self.assertEqual([item["tool"] for item in result["pending_approvals"]], [
            "save_garden_memory",
            "forget_garden_memory",
        ])
        proposed = [event for event in result["events"] if event["event"] == "memory_change_proposed"]
        self.assertEqual(len(proposed), 2)
        self.assertTrue(all(event["executed"] is False for event in proposed))

        save_outcome = approve_and_commit(
            self.memory,
            self.ledger,
            result["pending_approvals"][0],
            self.traces,
            result["trace_id"],
        )
        self.assertTrue(save_outcome["executed"])
        self.assertEqual(load_profile(self.memory)["location"], "Boston, MA")
        self.assertEqual(load_profile(self.memory)["preferred_plants"], ["lettuce", "basil"])
        blocked = execute_granted(
            self.memory,
            self.ledger,
            result["pending_approvals"][1],
            {"grant_id": "reuse", "proposal_id": result["pending_approvals"][0]["proposal_id"], "decision": "approved"},
        )
        self.assertFalse(blocked["executed"])
        self.assertEqual(load_profile(self.memory)["preferred_plants"], ["lettuce", "basil"])

        trace = json.loads((self.traces / f"{result['trace_id']}.json").read_text(encoding="utf-8"))
        self.assertIn("approval_decision", [event["event"] for event in trace["events"]])
        operation = next(event for event in trace["events"] if event["event"] == "memory_operation")
        self.assertEqual(operation["outcome"], "saved")
        self.assertEqual(operation["proposal_id"], result["pending_approvals"][0]["proposal_id"])

    def test_secret_text_is_redacted_and_direct_execution_does_not_write(self):
        secret = "sk-supersecretvalue"
        memory = self.tmp / "empty.json"

        class SecretModel:
            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    return _say("Waiting for approval.")
                return _call("save_garden_memory", {"preferences": [secret]})

        result = run_agent("Please remember my note.", model=SecretModel(), trace_dir=self.traces)
        saved = (self.traces / f"{result['trace_id']}.json").read_text(encoding="utf-8")
        self.assertNotIn(secret, saved)
        self.assertIn("[REDACTED]", saved)
        self.assertFalse(memory.exists())
        direct = execute_tool("save_garden_memory", {"location": "Boston, MA"})
        self.assertFalse(direct["executed"])
        self.assertFalse(memory.exists())
        self.assertEqual(check_tool("save_garden_memory").status, "approval_required")
        self.assertEqual(check_tool("recall_garden_memory").status, "allowed")
        self.assertEqual(check_tool("issue_grant").status, "denied")
        self.assertEqual(check_tool("execute_granted").status, "denied")
        self.assertEqual(check_tool("write_saved_garden_plan").status, "denied")
        self.assertEqual(check_subagent_tool("save_garden_memory").status, "denied")
        self.assertEqual(check_subagent_tool("forget_garden_memory").status, "denied")

    def test_recall_returns_remembered_fields_only(self):
        seen = {}

        class Recall:
            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    seen["payload"] = json.loads(next(
                        message["content"] for message in messages if message["role"] == "tool"
                    ))
                    return _say("Stored location is in the remembered notes.")
                return _call("recall_garden_memory", {"query": "Will frost hit tonight?"})

        result = run_agent(
            "Check stored frost notes.",
            load_profile(self.memory),
            model=Recall(),
            trace_dir=self.traces,
        )
        self.assertEqual(seen["payload"]["source"], "remembered")
        self.assertEqual(list(seen["payload"]["included"]), ["location"])
        self.assertIn("sample_mcp_data", seen["payload"]["distinct_from"])
        self.assertIn("model_assumption", seen["payload"]["distinct_from"])
        self.assertEqual(self.memory.read_bytes(), self.before)
        retrievals = [event for event in result["events"] if event["event"] == "memory_retrieval"]
        self.assertEqual(retrievals[-1]["via"], "recall_garden_memory")
        self.assertEqual(retrievals[-1]["included_fields"], ["location"])

    def test_corrupt_ledger_blocks_the_write(self):
        self.ledger.write_text("not-json", encoding="utf-8")
        original_ledger = self.ledger.read_bytes()
        proposal = propose_memory_change("save_garden_memory", {"location": "Albany, NY"})
        outcome = approve_and_commit(self.memory, self.ledger, proposal)
        self.assertFalse(outcome["executed"])
        self.assertEqual(self.memory.read_bytes(), self.before)
        self.assertEqual(self.ledger.read_bytes(), original_ledger)

    def test_a_failed_save_cannot_be_retried_with_the_same_grant(self):
        proposal = propose_memory_change("save_garden_memory", {"preferences": ["drip irrigation"]})
        grant = issue_grant(self.ledger, proposal)
        with mock.patch("permissions.policy.save_profile", side_effect=OSError("disk full")):
            failed = execute_granted(self.memory, self.ledger, proposal, grant)
        self.assertFalse(failed["executed"])
        self.assertEqual(self.memory.read_bytes(), self.before)
        retried = execute_granted(self.memory, self.ledger, proposal, grant)
        self.assertEqual(retried["error"], "approval_already_used")
        self.assertEqual(self.memory.read_bytes(), self.before)


if __name__ == "__main__":
    unittest.main()
