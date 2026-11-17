"""Live daily forecast tool backed by Open-Meteo.

The tool returns service data or a structured error. It does not fill in
temperatures, precipitation, or dates when a response is missing or fails.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

GEOCODE_ENDPOINT = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "GardeningChatbot/0.1 (student project)"
DEFAULT_TIMEOUT_SECONDS = 15
MAX_LOCATION_LENGTH = 120
MIN_FORECAST_DAYS = 1
MAX_FORECAST_DAYS = 16

FAHRENHEIT_UNITS = {"°f", "℉", "f", "fahrenheit"}
CELSIUS_UNITS = {"°c", "℃", "c", "celsius"}

# Postal abbreviations used only to match a place the user already named.
US_STATE_ABBREVIATIONS = {
    "al": "alabama",
    "ak": "alaska",
    "az": "arizona",
    "ar": "arkansas",
    "ca": "california",
    "co": "colorado",
    "ct": "connecticut",
    "de": "delaware",
    "dc": "district of columbia",
    "fl": "florida",
    "ga": "georgia",
    "hi": "hawaii",
    "id": "idaho",
    "il": "illinois",
    "in": "indiana",
    "ia": "iowa",
    "ks": "kansas",
    "ky": "kentucky",
    "la": "louisiana",
    "me": "maine",
    "md": "maryland",
    "ma": "massachusetts",
    "mi": "michigan",
    "mn": "minnesota",
    "ms": "mississippi",
    "mo": "missouri",
    "mt": "montana",
    "ne": "nebraska",
    "nv": "nevada",
    "nh": "new hampshire",
    "nj": "new jersey",
    "nm": "new mexico",
    "ny": "new york",
    "nc": "north carolina",
    "nd": "north dakota",
    "oh": "ohio",
    "ok": "oklahoma",
    "or": "oregon",
    "pa": "pennsylvania",
    "ri": "rhode island",
    "sc": "south carolina",
    "sd": "south dakota",
    "tn": "tennessee",
    "tx": "texas",
    "ut": "utah",
    "vt": "vermont",
    "va": "virginia",
    "wa": "washington",
    "wv": "west virginia",
    "wi": "wisconsin",
    "wy": "wyoming",
}

Fetch = Callable[[str, float], dict]


class WeatherServiceError(Exception):
    """A weather request failed. The message is safe to show and contains no forecast."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def get_weather_forecast(
    location: str,
    days: int = 3,
    *,
    fetch: Fetch | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Return a daily forecast, or an error object with no invented weather values."""
    cleaned, valid_days, problem = validate_weather_inputs(location, days)
    if problem:
        return problem

    fetch_json_fn = fetch or fetch_json
    clock_fn = clock or (lambda: datetime.now(timezone.utc))
    geo_url = geocode_url(cleaned)
    try:
        geocode_payload = fetch_json_fn(geo_url, timeout)
    except WeatherServiceError as exc:
        return _with_retrieval(
            {"error": exc.code, "message": exc.message},
            {"geocoding": geo_url},
            clock_fn,
        )

    if not isinstance(geocode_payload, dict):
        return _with_retrieval(
            {"error": "invalid_response", "message": "Geocoding service returned an unexpected payload."},
            {"geocoding": geo_url},
            clock_fn,
        )

    raw_results = geocode_payload.get("results")
    if raw_results is None:
        raw_results = []
    if not isinstance(raw_results, list):
        return _with_retrieval(
            {"error": "invalid_response", "message": "Geocoding service returned an unexpected location list."},
            {"geocoding": geo_url},
            clock_fn,
        )

    chosen, choice_error = choose_location(cleaned, raw_results)
    if choice_error:
        return _with_retrieval(choice_error, {"geocoding": geo_url}, clock_fn)

    forecast_request = forecast_url(chosen["latitude"], chosen["longitude"], valid_days)
    source_urls = {"geocoding": geo_url, "forecast": forecast_request}
    try:
        forecast_payload = fetch_json_fn(forecast_request, timeout)
    except WeatherServiceError as exc:
        return _with_retrieval(
            {"error": exc.code, "message": exc.message},
            source_urls,
            clock_fn,
        )

    parsed = parse_forecast(forecast_payload, valid_days)
    if "error" in parsed:
        return _with_retrieval(parsed, source_urls, clock_fn)

    return _with_retrieval(
        {
            "location_query": cleaned,
            "resolved_location": {
                "name": chosen.get("name"),
                "admin1": chosen.get("admin1"),
                "country": chosen.get("country"),
                "country_code": chosen.get("country_code"),
                "latitude": chosen.get("latitude"),
                "longitude": chosen.get("longitude"),
                "timezone": parsed.get("timezone") or chosen.get("timezone"),
            },
            "requested_days": valid_days,
            "temperature_unit": "fahrenheit",
            "precipitation_unit": parsed.get("precipitation_unit"),
            "daily": parsed["daily"],
            "missing_fields": parsed["missing_fields"],
            "partial": parsed["partial"],
            "data_kind": "forecast",
            "note": "These are forecast values from Open-Meteo, not measurements taken in the garden.",
        },
        source_urls,
        clock_fn,
    )


def validate_weather_inputs(location: Any, days: Any) -> tuple[str | None, int | None, dict | None]:
    """Return a cleaned location and day count, or an input error."""
    if not isinstance(location, str):
        return None, None, _error("invalid_input", "location must be a place name string.")
    cleaned = location.strip()
    if not cleaned:
        return None, None, _error("invalid_input", "location must be a non-empty place name.")
    if len(cleaned) > MAX_LOCATION_LENGTH:
        return None, None, _error("invalid_input", "location must be 120 characters or fewer.")
    if re.search(r"[\x00-\x1f]", cleaned) or "://" in cleaned:
        return None, None, _error("invalid_input", "location contains unsupported characters.")
    if not re.search(r"[A-Za-z]", cleaned):
        return None, None, _error("invalid_input", "location must include a place name.")
    if isinstance(days, bool) or not isinstance(days, int):
        return None, None, _error("invalid_input", "days must be an integer from 1 to 16.")
    if days < MIN_FORECAST_DAYS or days > MAX_FORECAST_DAYS:
        return None, None, _error("invalid_input", "days must be an integer from 1 to 16.")
    return cleaned, days, None


def choose_location(query: str, results: list) -> tuple[dict | None, dict | None]:
    """Pick one geocoding hit, or return an ambiguity / not-found error with no forecast."""
    if not isinstance(results, list):
        return None, _error("invalid_response", "Geocoding response did not include a location list.")

    usable = [item for item in results if _usable_location(item)]
    if not usable:
        if not results:
            return None, _error("location_not_found", f"No location matched {query!r}.")
        return None, _error(
            "invalid_response",
            "Geocoding results were missing a name or coordinates.",
        )

    primary = _norm(query.split(",", 1)[0])
    exact = [item for item in usable if _norm(str(item.get("name") or "")) == primary]
    pool = exact or usable
    if len(pool) == 1:
        return pool[0], None

    regional = [item for item in pool if _region_mentioned(query, item)]
    if len(regional) == 1:
        return regional[0], None
    if len(regional) > 1:
        picked = _prefer_one(regional)
        return (picked, None) if picked else (None, _ambiguous(query, regional))

    picked = _prefer_one(pool)
    return (picked, None) if picked else (None, _ambiguous(query, pool))


def parse_forecast(payload: Any, requested_days: int) -> dict[str, Any]:
    """Copy daily values that the service actually returned."""
    if not isinstance(payload, dict):
        return _error("invalid_response", "Forecast service returned an unexpected payload.")
    daily = payload.get("daily")
    units = payload.get("daily_units") if isinstance(payload.get("daily_units"), dict) else {}
    if not isinstance(daily, dict):
        return _error("incomplete_forecast", "Forecast response did not include daily data.")

    dates = daily.get("time")
    minimums = daily.get("temperature_2m_min")
    maximums = daily.get("temperature_2m_max")
    precipitation = daily.get("precipitation_sum")
    series = {
        "time": dates,
        "temperature_2m_min": minimums,
        "temperature_2m_max": maximums,
        "precipitation_sum": precipitation,
    }
    if not all(isinstance(values, list) for values in series.values()):
        return _error(
            "incomplete_forecast",
            "Forecast response was missing daily dates, temperatures, or precipitation.",
        )

    count = min(len(dates), len(minimums), len(maximums), len(precipitation), requested_days)
    if count == 0:
        return _error("incomplete_forecast", "Forecast response did not include any daily values.")

    temperature_unit = str(units.get("temperature_2m_max") or units.get("temperature_2m_min") or "")
    unit_name = temperature_unit.strip().lower()
    if unit_name in CELSIUS_UNITS or unit_name not in FAHRENHEIT_UNITS:
        return _error(
            "incomplete_forecast",
            "Forecast service did not return Fahrenheit temperatures, so no temperatures are reported.",
        )

    precipitation_unit = units.get("precipitation_sum")
    if not isinstance(precipitation_unit, str) or not precipitation_unit.strip():
        precipitation_unit = None

    days_out = []
    missing = []
    if precipitation_unit is None:
        missing.append("precipitation_unit")
    for index in range(count):
        date = dates[index] if isinstance(dates[index], str) and dates[index].strip() else None
        low = _optional_number(minimums[index])
        high = _optional_number(maximums[index])
        rain = _optional_number(precipitation[index])
        if date is None:
            missing.append(f"daily[{index}].date")
        if low is None:
            missing.append(f"daily[{index}].temperature_min_f")
        if high is None:
            missing.append(f"daily[{index}].temperature_max_f")
        if rain is None:
            missing.append(f"daily[{index}].precipitation")
        days_out.append({
            "date": date,
            "temperature_min_f": low,
            "temperature_max_f": high,
            "precipitation": rain,
        })

    lengths = {len(dates), len(minimums), len(maximums), len(precipitation)}
    timezone_name = payload.get("timezone")
    return {
        "daily": days_out,
        "missing_fields": missing,
        "precipitation_unit": precipitation_unit,
        "partial": count < requested_days or len(lengths) != 1,
        "timezone": timezone_name if isinstance(timezone_name, str) else None,
    }


def geocode_url(location: str) -> str:
    query = urllib.parse.urlencode({
        "name": location,
        "count": 5,
        "language": "en",
        "format": "json",
    })
    return f"{GEOCODE_ENDPOINT}?{query}"


def forecast_url(latitude: float, longitude: float, days: int) -> str:
    query = urllib.parse.urlencode({
        "latitude": f"{float(latitude):.6f}",
        "longitude": f"{float(longitude):.6f}",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "inch",
        "timezone": "auto",
        "forecast_days": days,
    })
    return f"{FORECAST_ENDPOINT}?{query}"


def fetch_json(url: str, timeout: float) -> dict:
    """GET a JSON object. Failures raise WeatherServiceError and do not invent a body."""
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except TimeoutError as exc:
        raise WeatherServiceError("timeout", "Weather service request timed out.") from exc
    except urllib.error.HTTPError as exc:
        raise WeatherServiceError("http_error", f"Weather service returned HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        if _is_timeout(exc.reason):
            raise WeatherServiceError("timeout", "Weather service request timed out.") from exc
        raise WeatherServiceError("network_error", "Weather service could not be reached.") from exc

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WeatherServiceError("invalid_response", "Weather service returned data that was not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise WeatherServiceError("invalid_response", "Weather service returned an unexpected payload.")
    return payload


def _with_retrieval(payload: dict, source_urls: dict, clock: Callable[[], datetime]) -> dict:
    result = dict(payload)
    result["source_urls"] = source_urls
    result["retrieved_at"] = clock().isoformat()
    return result


def _error(code: str, message: str) -> dict:
    return {"error": code, "message": message}


def _usable_location(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        return False
    return _valid_coordinate(item.get("latitude"), item.get("longitude"))


def _valid_coordinate(latitude: Any, longitude: Any) -> bool:
    if not _is_number(latitude) or not _is_number(longitude):
        return False
    return -90 <= float(latitude) <= 90 and -180 <= float(longitude) <= 180


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _optional_number(value: Any) -> int | float | None:
    if _is_number(value):
        return value
    return None


def _norm(text: str) -> str:
    cleaned = text.strip().lower().replace("'", "").replace("’", "")
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _region_mentioned(query: str, result: dict) -> bool:
    hints = [_norm(part) for part in query.split(",")[1:]]
    hints = [hint for hint in hints if hint]
    if not hints:
        return False
    admin = _norm(str(result.get("admin1") or ""))
    country = _norm(str(result.get("country") or ""))
    country_code = _norm(str(result.get("country_code") or ""))
    for hint in hints:
        expanded = US_STATE_ABBREVIATIONS.get(hint)
        if admin and (hint == admin or admin in hint or (expanded and expanded == admin)):
            return True
        if country and (hint == country or country in hint):
            return True
        if country_code and hint == country_code:
            return True
    return False


def _is_populated(result: dict) -> bool:
    return str(result.get("feature_code") or "").startswith("PPL")


def _population(result: dict) -> int:
    value = result.get("population")
    if isinstance(value, bool) or not isinstance(value, int):
        return -1
    return value


def _collapse(items: list[dict]) -> list[dict]:
    best: dict[tuple[str, str, str], dict] = {}
    order: list[tuple[str, str, str]] = []
    for item in items:
        key = (
            _norm(str(item.get("name") or "")),
            _norm(str(item.get("admin1") or "")),
            _norm(str(item.get("country") or "")),
        )
        current = best.get(key)
        if current is None:
            best[key] = item
            order.append(key)
        elif _population(item) > _population(current):
            best[key] = item
    return [best[key] for key in order]


def _prefer_one(items: list[dict]) -> dict | None:
    collapsed = _collapse(items)
    if len(collapsed) == 1:
        return collapsed[0]
    populated = [item for item in collapsed if _is_populated(item)]
    if len(populated) == 1:
        return populated[0]
    return None


def _ambiguous(query: str, items: list[dict]) -> dict:
    candidates = []
    for item in _collapse(items)[:5]:
        candidates.append({
            "name": item.get("name"),
            "admin1": item.get("admin1"),
            "country": item.get("country"),
            "latitude": item.get("latitude"),
            "longitude": item.get("longitude"),
        })
    return {
        "error": "ambiguous_location",
        "message": f"Multiple locations match {query!r}. Ask which place is meant.",
        "candidates": candidates,
    }


def _is_timeout(reason: Any) -> bool:
    if isinstance(reason, TimeoutError):
        return True
    return "timed out" in str(reason).lower()
