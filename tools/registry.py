"""Tool schemas and dispatch.

Sample course tools remain for the offline demo. The gardening forecast tool
lives in tools.weather and is registered here so the model can select it.
"""
from typing import Any
from tools.weather import get_weather_forecast

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_assignments",
            "description": "List assignments in the sample course dataset. Sample data only, not live garden data.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_events",
            "description": "List upcoming sample calendar events. Sample data only, not live garden data.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_weather_forecast",
            "description": (
                "Retrieve a live daily weather forecast for a place from Open-Meteo. "
                "Use this for weather, temperature, rain, and frost questions. "
                "Returns forecast dates, minimum and maximum temperatures in Fahrenheit, "
                "and daily precipitation. Does not invent missing values."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string",
                        "description": "Place to forecast, such as 'Poughkeepsie, NY'.",
                    },
                    "days": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 16,
                        "description": "Number of forecast days to request, from 1 to 16. Defaults to 3.",
                    },
                },
                "required": ["location"],
                "additionalProperties": False,
            },
        },
    },
]

SAMPLE_ASSIGNMENTS = [
    {"course": "Algorithms", "task": "Problem set on dynamic programming", "due": "Friday", "priority": "high"},
    {"course": "GenAI", "task": "Review agent architecture", "due": "Thursday", "priority": "medium"},
]
SAMPLE_EVENTS = [
    {"title": "Career workshop", "when": "Wednesday 4 PM"},
    {"title": "Study group", "when": "Tuesday 3 PM"},
]


def execute_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    # TODO (students): Add further domain tools here and keep each schema in TOOL_SCHEMAS.
    if name == "get_assignments":
        return {"source": "sample dataset (not live)", "assignments": SAMPLE_ASSIGNMENTS}
    if name == "get_events":
        return {"source": "sample dataset (not live)", "events": SAMPLE_EVENTS}
    if name == "get_weather_forecast":
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be an object")
        location = args.get("location")
        days = args["days"] if "days" in args else 3
        return get_weather_forecast(location, days)
    raise ValueError(f"Unknown tool: {name}")
