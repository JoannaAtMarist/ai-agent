"""Parse a U.S. city or ZIP code for the frost-date and hardiness-zone tools.

The frost and zone datasets used here are United States records. A place outside
that coverage returns an error instead of a guessed match.
"""
import re
from typing import Any

from tools.weather import US_STATE_ABBREVIATIONS

MAX_LOCATION_LENGTH = 120
_COUNTRY_WORDS = {"usa", "us", "united states", "u s", "america"}


def parse_us_location(location: Any) -> tuple[dict | None, dict | None]:
    """Return a zip or city query, or an error dict. No network and no guessed place."""
    if not isinstance(location, str):
        return None, _error("invalid_input", "location must be a place name or ZIP code string.")
    cleaned = location.strip()
    if not cleaned:
        return None, _error("invalid_input", "location must be a non-empty place name or ZIP code.")
    if len(cleaned) > MAX_LOCATION_LENGTH:
        return None, _error("invalid_input", "location must be 120 characters or fewer.")
    if re.search(r"[\x00-\x1f]", cleaned) or "://" in cleaned:
        return None, _error("invalid_input", "location contains unsupported characters.")

    zip_match = re.fullmatch(r"(\d{5})(?:-\d{4})?", cleaned)
    if zip_match:
        return {"kind": "zip", "zip": zip_match.group(1), "location_query": cleaned}, None
    if not re.search(r"[A-Za-z]", cleaned):
        return None, _error("invalid_input", "location must include a place name or a 5-digit ZIP code.")

    if "," in cleaned:
        parts = [part.strip(" .") for part in cleaned.split(",") if part.strip(" .")]
        if len(parts) < 2:
            return None, _error("invalid_input", "Include a U.S. state or a 5-digit ZIP code.")
        city = parts[0]
        state_text, region_error = _state_from_parts(parts[1:])
        if region_error:
            return None, region_error
    else:
        tokens = cleaned.split()
        letters = re.sub(r"[^A-Za-z]", "", tokens[-1]) if tokens else ""
        if len(tokens) >= 2 and len(letters) == 2 and _resolve_state(tokens[-1]):
            city = " ".join(tokens[:-1])
            state_text = tokens[-1]
        else:
            return None, _error(
                "invalid_input",
                "Include a U.S. state, such as 'Poughkeepsie, NY', or a 5-digit ZIP code.",
            )

    state = _resolve_state(state_text)
    if state is None:
        return None, _error(
            "unsupported_location",
            "Frost dates and hardiness zones in these tools cover published United States places only.",
        )
    if not city or not re.search(r"[A-Za-z]", city):
        return None, _error("invalid_input", "location must include a city name.")
    city_slug = _slug(city)
    if not city_slug:
        return None, _error("invalid_input", "location must include a city name.")
    abbrev, state_name, state_slug = state
    return {
        "kind": "city",
        "city": city,
        "city_slug": city_slug,
        "state_abbrev": abbrev,
        "state_name": state_name,
        "state_slug": state_slug,
        "location_query": cleaned,
    }, None


def _state_from_parts(parts: list[str]) -> tuple[str | None, dict | None]:
    state_text = None
    saw_foreign = False
    for candidate in parts:
        if _resolve_state(candidate):
            state_text = candidate
            continue
        if _normalize_region(candidate) in _COUNTRY_WORDS:
            continue
        saw_foreign = True
    if state_text:
        return state_text, None
    if saw_foreign:
        return None, _error(
            "unsupported_location",
            "Frost dates and hardiness zones in these tools cover published United States places only.",
        )
    return None, _error("invalid_input", "Include a U.S. state or a 5-digit ZIP code.")


def _resolve_state(text: str) -> tuple[str, str, str] | None:
    key = _normalize_region(text)
    if key in US_STATE_ABBREVIATIONS:
        name = US_STATE_ABBREVIATIONS[key]
        return key.upper(), name, _slug(name)
    for abbrev, name in US_STATE_ABBREVIATIONS.items():
        if key == name:
            return abbrev.upper(), name, _slug(name)
    return None


def _normalize_region(text: str) -> str:
    cleaned = text.strip().lower().replace("'", "").replace("’", "").replace(".", "")
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _slug(text: str) -> str:
    cleaned = text.strip().lower().replace("'", "").replace("’", "")
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned)
    return cleaned.strip("-")


def _error(code: str, message: str) -> dict:
    return {"error": code, "message": message}
