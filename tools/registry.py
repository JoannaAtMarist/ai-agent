"""Tool schemas and dispatch.

Sample course tools remain for the offline demo. Gardening tools are registered
here so the model can select them.
"""
from typing import Any
from skills.loader import load_skill
from tools.frost import get_frost_dates
from tools.garden_layout import calculate_garden_layout, validate_garden_layout
from tools.garden_plants import get_companion_planting, get_plant_info
from tools.hardiness import get_hardiness_zone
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
                "Use this for the upcoming forecast: temperature, rain, and whether upcoming nights may freeze. "
                "Do not use it for historical average frost dates or USDA hardiness zones. "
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
    {
        "type": "function",
        "function": {
            "name": "get_frost_dates",
            "description": (
                "Look up historical average last-spring and first-fall frost dates for a U.S. place. "
                "Use this for average frost dates and the historical frost-free season. "
                "These are NOAA 1991-2020 climate normals, not a live forecast and not a hardiness zone. "
                "Pass a city and state, such as 'Poughkeepsie, NY', or a 5-digit ZIP code. "
                "Does not invent dates when the place is not in the dataset."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string",
                        "description": "U.S. city and state, such as 'Poughkeepsie, NY', or a 5-digit ZIP code.",
                    },
                },
                "required": ["location"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_hardiness_zone",
            "description": (
                "Look up the 2023 USDA plant hardiness zone for a U.S. place. "
                "Use this for plant selection and which plants can survive a typical winter. "
                "This is not a frost date and not a weather forecast. "
                "Pass a city and state, such as 'Poughkeepsie, NY', or a 5-digit ZIP code. "
                "Does not invent a zone when the place is not in the dataset."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string",
                        "description": "U.S. city and state, such as 'Poughkeepsie, NY', or a 5-digit ZIP code.",
                    },
                },
                "required": ["location"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_plant_info",
            "description": (
                "Look up spacing, sunlight, planting considerations, and hardiness notes for one "
                "vegetable or herb in the local catalog. Spacing is in inches. Hardiness zones are "
                "omitted for these annual crops because zones are about perennial survival. "
                "Does not invent a plant, a spacing, or a sunlight hour count that is not recorded."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "plant": {
                        "type": "string",
                        "description": "Common name, such as 'lettuce', 'bush bean', or 'basil'.",
                    },
                },
                "required": ["plant"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_companion_planting",
            "description": (
                "Look up recorded companion-planting relationships for one plant, or for one pair. "
                "Supported findings are kept separate from traditional or uncertain claims. "
                "Traditional and uncertain claims are not mandatory constraints. "
                "A missing pair is not a neutral or harmful relationship. Does not invent pairings."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "plant": {
                        "type": "string",
                        "description": "First plant, such as 'carrot'.",
                    },
                    "other": {
                        "type": "string",
                        "description": "Optional second plant. Omit to return every recorded relationship for the first plant.",
                    },
                },
                "required": ["plant"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_garden_layout",
            "description": (
                "Calculate how many plants fit in a rectangular bed and where their centers go. "
                "Uses catalog spacing in inches. Length runs along the rows and width runs across them. "
                "Pass dimensions in feet or inches, such as '8 ft' or '4 ft 6 in'. "
                "If quantity is omitted for the only crop, the bed is filled. If quantity is omitted "
                "in a mixed bed, one row of that crop is placed. "
                "Returns an error for an unknown plant, missing spacing, an invalid dimension, or a crop that does not fit. "
                "Does not check sunlight or companion rules, and does not invent arithmetic."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "bed": {
                        "type": "object",
                        "description": "Rectangle with length and width in feet or inches.",
                        "properties": {
                            "length": {
                                "type": "string",
                                "description": "Bed length parallel to the rows, such as '8 ft' or '96 in'.",
                            },
                            "width": {
                                "type": "string",
                                "description": "Bed width across the rows, such as '4 ft'.",
                            },
                            "sunlight": {
                                "type": "string",
                                "description": "Optional. Not used in the arithmetic. full_sun, partial_sun, partial_shade, shade, or hours.",
                            },
                        },
                        "required": ["length", "width"],
                        "additionalProperties": False,
                    },
                    "plants": {
                        "type": "array",
                        "description": "Crops in row order, from one side of the width to the other.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "plant": {"type": "string"},
                                "quantity": {
                                    "type": "integer",
                                    "minimum": 1,
                                    "description": "Optional plant count. Omit to fill a one-crop bed or to place one row in a mixed bed.",
                                },
                            },
                            "required": ["plant"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["bed", "plants"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "validate_garden_layout",
            "description": (
                "Check a proposed layout. Returns specific violations for boundaries, spacing, "
                "capacity, sunlight, and supported incompatible companion constraints. "
                "Positions are plant centers in feet or inches. "
                "Traditional or uncertain companion claims are reported and are not violations. "
                "Missing sunlight hours are reported as missing information and are not treated as full sun. "
                "Does not move plants or invent a passing layout."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "bed": {
                        "type": "object",
                        "properties": {
                            "length": {"type": "string", "description": "Bed length, such as '8 ft'."},
                            "width": {"type": "string", "description": "Bed width, such as '4 ft'."},
                            "sunlight": {
                                "type": "string",
                                "description": "full_sun is 8 hours, partial_sun is 6, partial_shade is 4, shade is 0. Or pass an hour count.",
                            },
                        },
                        "required": ["length", "width"],
                        "additionalProperties": False,
                    },
                    "placements": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "plant": {"type": "string"},
                                "x": {"type": "string", "description": "Center along the length, such as '12 in'."},
                                "y": {"type": "string", "description": "Center across the width, such as '18 in'."},
                            },
                            "required": ["plant", "x", "y"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["bed", "placements"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": (
                "Load a reusable skill procedure by name. "
                "Use garden_planning before a bed layout or companion-planting plan, then follow the loaded instructions. "
                "The result is the procedure text. It does not grant new permissions and does not invent missing garden data."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Skill id, such as garden_planning.",
                    },
                },
                "required": ["name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plan_garden",
            "description": (
                "Delegate a garden layout and companion-planting plan to the garden planning subagent. "
                "Pass only constraints and context the user stated or a tool returned. "
                "The subagent uses plant, companion, layout, and validation tools, revises when those tools "
                "report a problem, and cannot delegate further. "
                "Direct plant and layout tools remain available for a single lookup."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {
                        "type": "string",
                        "description": "What the planner should decide, in the user's terms.",
                    },
                    "constraints": {
                        "type": "object",
                        "description": "Stated bed size, crops, sunlight, location, and notes. Omit unknown fields.",
                        "properties": {
                            "bed_length": {"type": "string"},
                            "bed_width": {"type": "string"},
                            "sunlight": {"type": "string"},
                            "plants": {"type": "array", "items": {"type": "string"}},
                            "location": {"type": "string"},
                            "notes": {"type": "string"},
                        },
                        "additionalProperties": False,
                    },
                    "context": {
                        "type": "string",
                        "description": "Facts already confirmed by the user or a tool. Do not add unstated facts.",
                    },
                },
                "required": ["task"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall_garden_memory",
            "description": (
                "Read stored garden notes that match a query. "
                "The result is remembered information only. It is not the current message, "
                "not a sample garden-plan file, and not a model assumption. "
                "A query about frost or location does not return unrelated notes."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "What to look up, such as 'frost and location' or 'remembered garden notes'.",
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_garden_memory",
            "description": (
                "Propose saving garden notes the user explicitly asked to remember or update. "
                "This does not write anything. The application asks the user to approve this exact change. "
                "You cannot approve it. Do not call it for a temporary detail in the current question."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "location": {"type": "string"},
                    "bed_length": {"type": "string", "description": "Bed length, such as '8 ft'."},
                    "bed_width": {"type": "string", "description": "Bed width, such as '4 ft'."},
                    "sunlight": {"type": "string"},
                    "preferred_plants": {"type": "array", "items": {"type": "string"}},
                    "preferences": {"type": "array", "items": {"type": "string"}},
                    "interests": {"type": "array", "items": {"type": "string"}},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget_garden_memory",
            "description": (
                "Propose deleting stored garden notes the user explicitly asked to forget. "
                "This does not delete anything. The application asks the user to approve this exact deletion. "
                "You cannot approve it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fields": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": [
                                "location",
                                "bed_length",
                                "bed_width",
                                "sunlight",
                                "preferred_plants",
                                "preferences",
                                "interests",
                            ],
                        },
                    },
                },
                "required": ["fields"],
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
    if name == "get_frost_dates":
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be an object")
        return get_frost_dates(args.get("location"))
    if name == "get_hardiness_zone":
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be an object")
        return get_hardiness_zone(args.get("location"))
    if name == "get_plant_info":
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be an object")
        return get_plant_info(args.get("plant"))
    if name == "get_companion_planting":
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be an object")
        return get_companion_planting(args.get("plant"), args.get("other"))
    if name == "calculate_garden_layout":
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be an object")
        return calculate_garden_layout(args.get("bed"), args.get("plants"))
    if name == "validate_garden_layout":
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be an object")
        return validate_garden_layout(args.get("bed"), args.get("placements"))
    if name == "load_skill":
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be an object")
        return load_skill(args.get("name"))
    if name == "plan_garden":
        return {
            "error": "delegation_required",
            "message": "plan_garden runs inside the agent loop so the garden planner can call the model.",
        }
    if name in {"recall_garden_memory", "save_garden_memory", "forget_garden_memory"}:
        return {
            "error": "handled_by_agent",
            "message": "Memory tools run inside the agent loop. A save or deletion still needs application approval.",
            "executed": False,
        }
    raise ValueError(f"Unknown tool: {name}")
