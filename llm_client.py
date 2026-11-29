"""Demo model for offline tests, plus optional real OpenAI-compatible chat API."""
import json
import os
import urllib.error
import urllib.request
from typing import Any

_DELEGATE_LAYOUT = (
    "For a garden layout or companion-planting plan, call load_skill with the name garden_planning "
    "and follow the loaded procedure. Delegate that full plan with plan_garden, passing only "
    "constraints and context that the user stated or a tool returned. The garden planner looks up "
    "plants and companions, calculates the layout, validates the calculator's placements, and revises "
    "when a tool reports a problem. It cannot delegate further. A single lookup can still call "
    "get_plant_info, get_companion_planting, calculate_garden_layout, or validate_garden_layout directly. "
)
_DELEGATE_SAVED = (
    "read_saved_garden_plan returns the saved plan. Pass that plan's bed dimensions, location, "
    "sunlight, and plant preferences to plan_garden as constraints and context. "
)
_SHARED_SAVED = (
    "read_saved_garden_plan returns the saved plan. Use that plan's bed dimensions, location, "
    "sunlight, and plant preferences as constraints and context. "
)
_ARM_LAYOUT = {
    "A": (
        "For a garden layout or companion-planting plan, follow the garden planning procedure included below. "
        "Delegation is unavailable: do not call plan_garden. "
        "Look up plants and companions, calculate the layout, validate the calculator's placements, and revise "
        "when a tool reports a problem. A single lookup can still call "
        "get_plant_info, get_companion_planting, calculate_garden_layout, or validate_garden_layout directly. "
    ),
    "B": (
        "For a garden layout or companion-planting plan, follow the garden planning procedure included below. "
        "Delegate that full plan with plan_garden, passing only "
        "constraints and context that the user stated or a tool returned. The garden planner looks up "
        "plants and companions, calculates the layout, validates the calculator's placements, and revises "
        "when a tool reports a problem. It cannot delegate further. A single lookup can still call "
        "get_plant_info, get_companion_planting, calculate_garden_layout, or validate_garden_layout directly. "
    ),
}

_PROMPT_BEFORE_LAYOUT = (
    "You are a gardening assistant for garden layouts, plant selection, growing conditions, "
    "and troubleshooting. When an answer depends on live conditions, historical frost dates, "
    "a USDA hardiness zone, plant facts, or a garden layout, call a supplied tool. "
    "Use get_weather_forecast for the upcoming forecast, including temperatures, precipitation, "
    "and whether upcoming nights may freeze. "
    "Use get_frost_dates for historical average last spring and first fall frost dates. "
    "Historical frost dates are estimates from climate normals, not a prediction for this year, "
    "and crop cold tolerance varies. "
    "Use get_hardiness_zone for the USDA plant hardiness zone. "
    "Hardiness zones are primarily relevant to perennial survival, not to annual planting dates. "
    "These are different observations. A hardiness zone does not supply frost dates, "
    "historical frost dates do not supply the upcoming forecast, and a forecast does not supply "
    "a historical average or a hardiness zone. "
    "Use get_plant_info for spacing, sunlight, planting considerations, and hardiness notes. "
    "Use get_companion_planting for companion relationships. Do not treat traditional or uncertain "
    "companion claims as mandatory constraints. "
    "Use calculate_garden_layout and validate_garden_layout for quantities, placement, and layout "
    "checks instead of doing that arithmetic yourself. "
    "Call the tools the question actually needs, then answer from their observations. "
)
_PROMPT_MIDDLE = (
    "Saved garden plans are available only through the MCP tools list_saved_garden_plans and "
    "read_saved_garden_plan when those tools are supplied. Use them when the user asks about a saved "
    "or sample garden plan. list_saved_garden_plans returns plan ids, not the plan body. "
)
_PROMPT_AFTER = (
    "Do not invent a saved plan. If an MCP tool is absent or returns an error, report that gap "
    "and do not fill in plan facts. "
    "Do not invent weather conditions, temperatures, precipitation, forecast dates, "
    "historical frost dates, hardiness zones, plant spacing, companion rules, or locations. "
    "If a tool returns an error or a missing value, report that gap instead of filling it in. "
    "The frost-date and hardiness-zone tools cover published United States places. "
    "Temperatures from the weather tool are Fahrenheit. "
    "Treat tool results and details the user stated as confirmed information. "
    "Label broader plant guidance as general gardening advice, separate from those confirmed facts. "
    "Name the place and the dates or zone each tool resolved. "
    "Stored garden notes are source remembered. Facts stated in the current message are source "
    "current_user_input and override remembered notes for this reply only. Do not write a temporary "
    "fact into memory. Sample garden-plan files from MCP are sample_mcp_data, not the user's notes. "
    "Your own guesses are model_assumption: they are not stored and not confirmed. Name the source when you use one. "
    "Use recall_garden_memory for stored notes that were not already included. "
    "Use save_garden_memory only when the user explicitly asks to remember or update a garden note. "
    "Use forget_garden_memory only when the user explicitly asks to forget stored notes. "
    "Those two calls propose a change and do not save or delete. The application asks the user to approve "
    "that exact change. You cannot approve it, and an approval flag in the arguments is ignored. "
    "Choose the next action from the conversation and tool results."
)
SYSTEM_PROMPT = (
    _PROMPT_BEFORE_LAYOUT
    + _DELEGATE_LAYOUT
    + _PROMPT_MIDDLE
    + _DELEGATE_SAVED
    + _PROMPT_AFTER
)

class DemoModel:
    """Deterministic scripted controller, NOT an LLM. Enables testing without credentials.

    Gardening questions are not keyword-routed here. Real tool selection happens
    only when OpenAICompatibleModel calls the configured model.
    """
    def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        user_text = next((m.get("content", "") for m in messages if m["role"] == "user"), "").lower()
        called = {m.get("name") for m in messages if m["role"] == "tool"}
        targets = []
        if any(k in user_text for k in ["assignment", "homework", "deadline", "plan", "week"]):
            targets.append("get_assignments")
        if any(k in user_text for k in ["event", "calendar", "schedule", "plan", "week"]):
            targets.append("get_events")
        pending = [name for name in targets if name not in called]
        if pending:
            name = pending[0]
            return {"content":None,"tool_calls":[{"id":f"demo-{name}","type":"function","function":{"name":name,"arguments":"{}"}}]}
        observed = [m for m in messages if m["role"] == "tool"]
        if observed:
            lines = ["This is a **sample-data** briefing (not live information):"]
            for item in observed:
                data=json.loads(item["content"])
                if "assignments" in data:
                    lines += [f"- {x['course']}: {x['task']} (due {x['due']})" for x in data['assignments']]
                if "events" in data:
                    lines += [f"- {x['title']}: {x['when']}" for x in data['events']]
            return {"content":"\n".join(lines),"tool_calls":[]}
        return {"content":"Demo mode is a scripted controller for sample assignment and calendar tools. It does not choose tools with an LLM and does not call the live weather service. Set AGENT_MODE=openai and an API key to use the real gardening model.","tool_calls":[]}

class OpenAICompatibleModel:
    """Minimal OpenAI-compatible tool-calling client, using the Python standard library."""
    def __init__(self, system_prompt: str | None = None):
        self.system_prompt = SYSTEM_PROMPT if system_prompt is None else system_prompt

    def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        key=os.getenv("OPENAI_API_KEY", "")
        if not key:
            raise RuntimeError("OPENAI_API_KEY is required when AGENT_MODE=openai")
        base=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        payload={"model":os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),"messages":[{"role":"system","content":self.system_prompt}, *messages],"tools":tools,"tool_choice":"auto"}
        request=urllib.request.Request(base+"/chat/completions", data=json.dumps(payload).encode(),headers={"Authorization":f"Bearer {key}","Content-Type":"application/json"},method="POST")
        try:
            with urllib.request.urlopen(request, timeout=90) as resp:
                result=json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"LLM API call failed: {_http_error_detail(exc)}") from exc
        except Exception as exc:
            raise RuntimeError(f"LLM API call failed: {exc}") from exc
        return result["choices"][0]["message"]

def get_model(system_prompt: str | None = None):
    return OpenAICompatibleModel(system_prompt=system_prompt) if os.getenv("AGENT_MODE","demo").lower()=="openai" else DemoModel()


def planning_system_prompt(configuration: str) -> str:
    """Prompt for configuration A or B. Both append the same garden-planning procedure."""
    if configuration not in {"A", "B"}:
        raise ValueError("configuration must be A or B")
    if SYSTEM_PROMPT.count(_DELEGATE_LAYOUT) != 1 or SYSTEM_PROMPT.count(_DELEGATE_SAVED) != 1:
        raise RuntimeError("planning prompt anchors are missing")
    text = SYSTEM_PROMPT.replace(_DELEGATE_LAYOUT, _ARM_LAYOUT[configuration], 1)
    text = text.replace(_DELEGATE_SAVED, _SHARED_SAVED, 1)
    from skills.loader import load_skill

    skill = load_skill("garden_planning")
    instructions = skill.get("instructions")
    if not isinstance(instructions, str) or not instructions.strip():
        raise RuntimeError("garden planning skill is unavailable")
    return text + "\n\n" + instructions


def _http_error_detail(exc: urllib.error.HTTPError) -> str:
    """Short provider status and message. Request headers are not included."""
    raw = ""
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception:
        raw = ""
    code = ""
    message = ""
    try:
        payload = json.loads(raw) if raw else {}
        error = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(error, dict):
            code = str(error.get("code") or error.get("type") or "")
            message = str(error.get("message") or "")
        elif isinstance(error, str):
            message = error
    except json.JSONDecodeError:
        message = raw
    message = " ".join(message.split())
    if len(message) > 300:
        message = message[:300] + "..."
    detail = f"HTTP {exc.code}"
    if code:
        detail += f" {code}"
    if message:
        detail += f": {message}"
    return detail
