"""Central authorization gate. Never rely on prompt instructions alone."""
from dataclasses import dataclass

MCP_READ_REASONS = {
    "list_saved_garden_plans": "Read-only MCP listing of saved garden plans",
    "read_saved_garden_plan": "Read-only MCP read of one saved garden plan",
}
READ_ONLY_REASONS = {
    "get_assignments": "Read-only sample dataset",
    "get_events": "Read-only sample dataset",
    "get_weather_forecast": "Read-only weather lookup",
    "get_frost_dates": "Read-only historical frost-date lookup",
    "get_hardiness_zone": "Read-only hardiness-zone lookup",
    "get_plant_info": "Read-only plant-data lookup",
    "get_companion_planting": "Read-only companion-planting lookup",
    "calculate_garden_layout": "Read-only garden-layout calculation",
    "validate_garden_layout": "Read-only garden-layout validation",
    "load_skill": "Read-only skill instructions",
    "plan_garden": "Read-only garden-planning delegation",
    **MCP_READ_REASONS,
}
ALLOWED_READ_TOOLS = set(READ_ONLY_REASONS)
APPROVAL_REQUIRED = {"create_calendar_event", "send_email"}
DENIED = {"execute_shell", "place_trade"}

@dataclass(frozen=True)
class Decision:
    status: str   # allowed / approval_required / denied
    reason: str

def check_tool(name: str) -> Decision:
    if name in READ_ONLY_REASONS:
        return Decision("allowed", READ_ONLY_REASONS[name])
    if name in APPROVAL_REQUIRED:
        return Decision("approval_required", "Explicit human approval required")
    if name in DENIED:
        return Decision("denied", "Prohibited operation")
    return Decision("denied", "Unrecognized or prohibited operation")

# TODO (students): Implement a real approval flow before executing any write action.
# Never execute an approval-required action just because the LLM says it was approved.
