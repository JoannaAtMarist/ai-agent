"""Gardening chatbot interface. Run: streamlit run app.py"""
import os
from pathlib import Path
import streamlit as st
from dotenv import load_dotenv
from agent import run_agent
from memory.store import load_profile, save_profile
from tracing import sanitize

load_dotenv()
PROFILE_FILE = Path("data/profile.json")
st.set_page_config(page_title="Gardening Chatbot", page_icon="🌱")
st.title("Gardening Chatbot")
st.caption(
    "Ask about garden conditions, plant choice, frost, and bed layouts. "
    "The model can call forecast, frost, hardiness, plant, and layout tools, "
    "load the garden planning skill, delegate a layout to the garden planner, "
    "or read a saved garden plan through the local MCP server."
)

with st.sidebar:
    st.header("Garden notes")
    profile = load_profile(PROFILE_FILE)
    location = st.text_input("Garden location", value=profile.get("location") or "")
    saved_interests = profile.get("interests") or []
    if not isinstance(saved_interests, list):
        saved_interests = []
    interests = st.text_input(
        "Interests (comma-separated)",
        value=", ".join(str(item) for item in saved_interests),
    )
    if st.button("Save notes"):
        save_profile(PROFILE_FILE, {
            "location": location.strip(),
            "interests": [item.strip() for item in interests.split(",") if item.strip()],
        })
        st.success("Saved to local data/profile.json")
    mode = os.getenv("AGENT_MODE", "demo")
    st.write("Mode:", mode)
    if mode.lower() != "openai":
        st.info("Demo mode does not use a real LLM. Set AGENT_MODE=openai in .env for live tool selection.")

prompt = st.text_area(
    "Ask the gardening assistant",
    value=(
        "I have a raised garden bed in Poughkeepsie, NY, with lettuce growing in it. "
        "Check the weather for the next three days and tell me whether I should be concerned about frost."
    ),
    height=140,
)
if st.button("Run agent"):
    try:
        result = run_agent(prompt, load_profile(PROFILE_FILE))
        st.subheader("Answer")
        st.markdown(result["answer"])
        st.caption(f"Status: {result['status']}")
        with st.expander("Execution trace", expanded=True):
            st.json({
                "trace_id": result.get("trace_id"),
                "started_at": result.get("started_at"),
                "finished_at": result.get("finished_at"),
                "request": result.get("request"),
                "status": result.get("status"),
                "answer": result.get("answer"),
                "events": result.get("events"),
            })
        if result.get("trace_path"):
            st.caption(f"Saved trace: {result['trace_path']}")
    except Exception as exc:
        st.error(sanitize(str(exc)))

st.divider()
st.caption(
    "Forecasts, frost dates, hardiness zones, and layout checks are used when the model calls those tools. "
    "A layout plan can load the garden planning skill and delegate to a bounded planner. "
    "A saved garden plan can be listed and read through the local MCP server. "
    "Selective memory and write approval are still open."
)
