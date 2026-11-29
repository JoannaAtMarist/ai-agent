"""Gardening chatbot interface. Run: streamlit run app.py"""
import os
import uuid
from pathlib import Path
import streamlit as st
from dotenv import load_dotenv
from agent import run_agent
from memory.store import diff_form, load_profile
from permissions.policy import approve_and_commit, commit_form, deny_memory_change, propose_memory_change
from tracing import sanitize
from ui_session import (
    MAX_STEP_LIMIT,
    MIN_STEP_LIMIT,
    clamp_step_limit,
    completion_label,
    reset_conversation,
    tool_error_lines,
    trace_download,
)

load_dotenv()
PROFILE_FILE = Path(os.getenv("GARDEN_PROFILE_FILE", "data/profile.json"))
LEDGER_FILE = Path(os.getenv("GARDEN_APPROVAL_LEDGER", "data/approval_ledger.json"))
TRACE_DIR = Path(os.getenv("TRACE_DIR", "traces"))
st.set_page_config(page_title="Gardening Chatbot", page_icon="🌱")
st.title("Gardening Chatbot")
st.caption(
    "Ask about garden conditions, plant choice, frost, and bed layouts. "
    "The model can call forecast, frost, hardiness, plant, and layout tools, "
    "load the garden planning skill, delegate a layout to the garden planner, "
    "or read a saved garden plan through the local MCP server. "
    "Stored garden notes are read on their own. Saving or forgetting them waits for your approval."
)

if "form_generation" not in st.session_state:
    st.session_state.form_generation = 0
if "pending" not in st.session_state:
    st.session_state.pending = []
if "last_result" not in st.session_state:
    st.session_state.last_result = None
if "last_decision" not in st.session_state:
    st.session_state.last_decision = None
if "prompt_generation" not in st.session_state:
    st.session_state.prompt_generation = 0
if "pending_trace_id" not in st.session_state:
    st.session_state.pending_trace_id = None

profile = load_profile(PROFILE_FILE)
generation = st.session_state.form_generation


def _list_text(field: str) -> str:
    value = profile.get(field) or []
    if not isinstance(value, list):
        return ""
    return ", ".join(str(item) for item in value)


with st.sidebar:
    st.header("Garden notes")
    if profile.get("_load_status") == "corrupted":
        st.error("Stored garden notes could not be read. The file was left unchanged.")
    elif profile.get("_load_status") == "missing":
        st.info("No garden notes are stored yet.")
    location = st.text_input("Garden location", value=profile.get("location") or "", key=f"location-{generation}")
    bed_length = st.text_input("Bed length", value=profile.get("bed_length") or "", key=f"length-{generation}")
    bed_width = st.text_input("Bed width", value=profile.get("bed_width") or "", key=f"width-{generation}")
    sunlight = st.text_input("Sunlight", value=profile.get("sunlight") or "", key=f"sun-{generation}")
    preferred_plants = st.text_input("Preferred plants (comma-separated)", value=_list_text("preferred_plants"), key=f"plants-{generation}")
    preferences = st.text_input("Gardening preferences (comma-separated)", value=_list_text("preferences"), key=f"prefs-{generation}")
    interests = st.text_input("Interests (comma-separated)", value=_list_text("interests"), key=f"interests-{generation}")
    form = {
        "location": location,
        "bed_length": bed_length,
        "bed_width": bed_width,
        "sunlight": sunlight,
        "preferred_plants": preferred_plants,
        "preferences": preferences,
        "interests": interests,
    }
    edits = diff_form(profile, form)
    if edits:
        st.caption("Save notes approves only the changes listed here. Editing the form does not save it.")
        for tool, arguments in edits:
            proposal = propose_memory_change(tool, arguments)
            st.write(proposal.get("description") or proposal.get("error"))
    else:
        st.caption("These fields match the stored notes. Editing them does not save anything.")
    if st.button("Save notes"):
        if not edits:
            st.info("No changes to save.")
        else:
            outcomes = commit_form(
                PROFILE_FILE,
                LEDGER_FILE,
                edits,
                TRACE_DIR,
                f"form-{uuid.uuid4()}",
            )
            st.session_state.last_decision = outcomes[-1] if outcomes else None
            if outcomes and all(item.get("executed") for item in outcomes):
                st.session_state.form_generation += 1
                st.rerun()
            else:
                st.error("The notes were not saved.")
    mode = os.getenv("AGENT_MODE", "demo")
    st.write("Mode:", mode)
    if mode.lower() != "openai":
        st.info("Demo mode does not use a real LLM. Set AGENT_MODE=openai in .env for live tool selection.")
    st.header("Step limits")
    parent_steps = st.number_input(
        "Parent step limit",
        min_value=MIN_STEP_LIMIT,
        max_value=MAX_STEP_LIMIT,
        value=clamp_step_limit(os.getenv("MAX_AGENT_STEPS", "5"), 5),
        step=1,
        help="Use 10–15 for a longer parent run. The default is 5.",
    )
    planner_steps = st.number_input(
        "Planner step limit",
        min_value=MIN_STEP_LIMIT,
        max_value=MAX_STEP_LIMIT,
        value=clamp_step_limit(os.getenv("MAX_GARDEN_PLANNER_STEPS", "16"), 16),
        step=1,
        help="Use 10–15 to cap the planner. The default 16 leaves room for 15 tool steps and a summary.",
    )

DEFAULT_PROMPT = (
    "I have a raised garden bed in Poughkeepsie, NY, with lettuce growing in it. "
    "Check the weather for the next three days and tell me whether I should be concerned about frost."
)
prompt = st.text_area(
    "Ask the gardening assistant",
    value=DEFAULT_PROMPT,
    height=140,
    key=f"prompt-{st.session_state.prompt_generation}",
)
run_col, reset_col = st.columns(2)
if run_col.button("Run agent"):
    try:
        result = run_agent(
            prompt,
            load_profile(PROFILE_FILE),
            trace_dir=TRACE_DIR,
            max_steps=int(parent_steps),
            subagent_max_steps=int(planner_steps),
        )
        st.session_state.last_result = result
        st.session_state.pending = list(result.get("pending_approvals") or [])
        st.session_state.pending_trace_id = result.get("trace_id")
    except Exception as exc:
        saved = getattr(exc, "agent_trace", None)
        st.session_state.last_result = saved if isinstance(saved, dict) else None
        st.session_state.pending = []
        st.session_state.pending_trace_id = saved.get("trace_id") if isinstance(saved, dict) else None
        st.error(sanitize(str(exc)))
if reset_col.button("Reset session"):
    reset_conversation(st.session_state)
    st.rerun()
st.caption("Reset session clears this page only. Stored garden notes and the approval ledger stay on disk.")

result = st.session_state.last_result
if result:
    completion = result.get("completion") or result.get("status")
    label = completion_label(completion if isinstance(completion, str) else None)
    if completion == "completed":
        st.success(label)
    elif completion in {"tool_failure", "error"}:
        st.error(label)
    else:
        st.warning(label)
    st.caption(f"Loop status: {result.get('status')}. Outcome: {label}.")
    st.markdown("**Run id**")
    st.code(str(result.get("trace_id") or ""), language=None)
    st.download_button(
        "Download execution trace",
        data=trace_download(result),
        file_name=f"{result.get('trace_id') or 'trace'}.json",
        mime="application/json",
    )
    error_lines = tool_error_lines(result.get("events"))
    if error_lines:
        st.subheader("Tool errors")
        for line in error_lines:
            st.error(line)
    if result.get("pending_approvals"):
        st.warning("Approval is still pending. Stored notes were not changed.")
    st.subheader("Answer")
    st.markdown(result["answer"])
    retrieval = next((event for event in result.get("events") or [] if event.get("via") == "turn_context"), None)
    if retrieval:
        with st.expander("Notes used for this reply"):
            st.markdown("**Remembered**")
            st.json(retrieval.get("included") or {})
            st.markdown("**This message**")
            st.json(retrieval.get("current_user_input") or {})
            st.markdown("**Conflicts**")
            st.caption("This message wins for this reply. Stored notes are not changed by the conflict.")
            st.json(retrieval.get("conflicts") or [])
    with st.expander("Execution trace", expanded=True):
        st.json({
            "trace_id": result.get("trace_id"),
            "started_at": result.get("started_at"),
            "finished_at": result.get("finished_at"),
            "request": result.get("request"),
            "status": result.get("status"),
            "completion": result.get("completion"),
            "max_steps": result.get("max_steps"),
            "subagent_max_steps": result.get("subagent_max_steps"),
            "tool_error_count": result.get("tool_error_count"),
            "answer": result.get("answer"),
            "events": result.get("events"),
        })
    if result.get("trace_path"):
        st.caption(f"Saved trace: {result['trace_path']}")

pending = st.session_state.pending
if pending:
    st.subheader("Approval needed")
    st.warning("A garden-note change is waiting. Nothing is written until you approve that exact change.")
    st.caption("Approve or deny one proposed change. That choice cannot be reused for a different change.")
    trace_id = st.session_state.get("pending_trace_id")
    for index, proposal in enumerate(list(pending)):
        st.write(proposal.get("description") or "Proposed garden-note change")
        approve_col, deny_col = st.columns(2)
        if approve_col.button("Approve", key=f"approve-{index}-{proposal.get('proposal_id')}"):
            outcome = approve_and_commit(PROFILE_FILE, LEDGER_FILE, proposal, TRACE_DIR, trace_id)
            st.session_state.last_decision = outcome
            st.session_state.pending.pop(index)
            if outcome.get("executed"):
                st.session_state.form_generation += 1
            st.rerun()
        if deny_col.button("Deny", key=f"deny-{index}-{proposal.get('proposal_id')}"):
            outcome = deny_memory_change(proposal, TRACE_DIR, trace_id, PROFILE_FILE)
            st.session_state.last_decision = outcome
            st.session_state.pending.pop(index)
            st.rerun()

decision = st.session_state.last_decision
if isinstance(decision, dict):
    if decision.get("executed"):
        st.success(decision.get("description") or "The approved garden-note change was saved.")
    elif decision.get("decision") == "denied" or decision.get("error") == "denied":
        st.warning("The change was denied. Stored notes were not modified.")
    elif decision.get("error"):
        st.error("The change was not saved.")

st.divider()
st.caption(
    "Forecasts, frost dates, hardiness zones, and layout checks are used when the model calls those tools. "
    "A layout plan can load the garden planning skill and delegate to a bounded planner. "
    "A saved garden plan can be listed and read through the local MCP server. The server cannot write plans. "
    "Remembered notes, this message, sample plan files, and model guesses stay separate."
)
