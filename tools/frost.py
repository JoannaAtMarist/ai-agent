"""Historical average frost dates for a U.S. place.

Source: NOAA NCEI U.S. Climate Normals 1991-2020, 50% probability of the last
spring and first fall 32 F freeze, as published by BlissGarden for a city or
ZIP code. BlissGarden joins each place to the nearest NOAA station within
50 km that has a complete 32 F freeze normal. This tool copies that labeled
statistic. It does not compute frost dates, and it does not read the hardiness
zone that the same response happens to include.

Coverage and limitations:
- United States only. A city needs a state, or the location must be a ZIP code.
- Published cities are generally those with at least about 10,000 people and a
  qualifying station. ZIP codes resolve to the source record for that ZIP.
- Unlisted places, neighborhoods, and places outside the United States return
  an error. The city slug is the place name as written, so a different spelling
  can miss a city that is published under another name.
- These dates are climate normals, not a forecast for the coming week.
- This client does not recompute the normals from the NOAA bulk files. The
  station id is included so the record can be checked against NOAA.
"""
import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable

from tools.http_json import SourceServiceError, fetch_json
from tools.places import parse_us_location

FROST_API = "https://blissgarden.com/api/v1"
DEFAULT_TIMEOUT_SECONDS = 15
MONTH_DAY = re.compile(r"^\d{2}-\d{2}$")

Fetch = Callable[[str, float], dict]

COVERAGE = (
    "United States only. Historical NOAA 1991-2020 frost normals published for "
    "many cities and ZIP codes, not every place. A missing place returns an error."
)
NOTE = (
    "Historical NOAA 1991-2020 normal: the 50% probability date of the last spring "
    "and first fall 32 F freeze at the named station. About half of years freeze later "
    "in spring or earlier in fall. This is not a forecast and not a hardiness zone."
)
FROST_FREE_NOTE = (
    "The source did not publish last-spring or first-fall frost dates for this place. "
    "No dates were estimated from a hardiness zone or from other temperatures."
)


def get_frost_dates(
    location: str,
    *,
    fetch: Fetch | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Return historical frost dates, or an error object with no invented dates."""
    parsed, problem = parse_us_location(location)
    if problem:
        return problem

    fetch_json_fn = fetch or fetch_json
    clock_fn = clock or (lambda: datetime.now(timezone.utc))
    url = frost_url(parsed)
    try:
        payload = fetch_json_fn(url, timeout)
    except SourceServiceError as exc:
        return _with_retrieval(_service_error(exc, parsed["location_query"]), {"frost": url}, clock_fn)

    if not isinstance(payload, dict):
        return _with_retrieval(
            _error("invalid_response", "Frost-date source returned an unexpected payload."),
            {"frost": url},
            clock_fn,
        )
    record = payload.get("data")
    if not isinstance(record, dict):
        return _with_retrieval(
            _error("invalid_response", "Frost-date source returned an unexpected place record."),
            {"frost": url},
            clock_fn,
        )
    parsed_frost, failure = _read_frost(record)
    if failure:
        return _with_retrieval(failure, {"frost": url}, clock_fn)

    resolved, missing = _resolved_location(record, parsed)
    missing.extend(parsed_frost["missing_fields"])
    result = {
        "location_query": parsed["location_query"],
        "resolved_location": resolved,
        "frost_status": parsed_frost["frost_status"],
        "threshold_f": parsed_frost["threshold_f"],
        "probability_percent": parsed_frost["probability_percent"],
        "last_spring_frost": parsed_frost["last_spring_frost"],
        "first_fall_frost": parsed_frost["first_fall_frost"],
        "growing_season_days": parsed_frost["growing_season_days"],
        "station": parsed_frost["station"],
        "missing_fields": missing,
        "data_kind": "historical_frost_normals",
        "normals_period": "1991-2020",
        "source": {
            "dataset": "NOAA NCEI U.S. Climate Normals 1991-2020",
            "statistic": "50% probability of the last spring and first fall 32 F freeze",
            "provider": "BlissGarden",
            "provider_docs": "https://blissgarden.com/methodology",
        },
        "coverage": COVERAGE,
        "note": parsed_frost["note"],
    }
    return _with_retrieval(result, {"frost": url}, clock_fn)


def frost_url(parsed: dict) -> str:
    if parsed["kind"] == "zip":
        zip_code = urllib.parse.quote(parsed["zip"])
        return f"{FROST_API}/zips/{zip_code}?include=frost"
    state = urllib.parse.quote(parsed["state_slug"])
    city = urllib.parse.quote(parsed["city_slug"])
    return f"{FROST_API}/states/{state}/places/{city}?include=frost"


def _read_frost(record: dict) -> tuple[dict | None, dict | None]:
    """Copy the labeled 32 F / 50% dates. Ignore any hardiness zone on the record."""
    frost = record.get("frost")
    if not isinstance(frost, dict):
        return None, _error("incomplete_source", "Frost-date source did not include a frost record.")

    status = frost.get("status") if isinstance(frost.get("status"), str) else None
    spring, fall, season, date_missing = _labeled_dates(frost)
    station, station_missing = _station(record.get("station"))
    if spring and fall:
        missing = list(date_missing)
        missing.extend(station_missing)
        return {
            "frost_status": status,
            "threshold_f": 32,
            "probability_percent": 50,
            "last_spring_frost": spring,
            "first_fall_frost": fall,
            "growing_season_days": season,
            "station": station,
            "missing_fields": missing,
            "note": NOTE,
        }, None
    if status == "frost_free":
        missing = [
            "last_spring_frost",
            "first_fall_frost",
            "growing_season_days",
            *station_missing,
        ]
        return {
            "frost_status": status,
            "threshold_f": None,
            "probability_percent": None,
            "last_spring_frost": None,
            "first_fall_frost": None,
            "growing_season_days": None,
            "station": station,
            "missing_fields": missing,
            "note": FROST_FREE_NOTE,
        }, None
    return None, _error(
        "incomplete_source",
        "Frost-date source did not include the 50% probability 32 F spring and fall dates.",
    )


def _labeled_dates(frost: dict) -> tuple[dict | None, dict | None, int | float | None, list[str]]:
    thresholds = frost.get("thresholds")
    if not isinstance(thresholds, list):
        return None, None, None, []
    matches = [
        item for item in thresholds
        if isinstance(item, dict) and item.get("thresholdF") == 32
    ]
    if len(matches) != 1:
        return None, None, None, []
    block = matches[0]
    spring, spring_missing = _probability_date(block.get("lastSpring"), "last_spring_frost")
    fall, fall_missing = _probability_date(block.get("firstFall"), "first_fall_frost")
    season, season_missing = _season_days(block.get("growingSeasonDays"))
    if spring is None or fall is None:
        return None, None, None, []
    missing = [*spring_missing, *fall_missing]
    if season is None:
        missing.append("growing_season_days")
    else:
        missing.extend(season_missing)
    return spring, fall, season, missing


def _probability_date(block: Any, field: str) -> tuple[dict | None, list[str]]:
    if not isinstance(block, dict):
        return None, []
    p50 = block.get("p50")
    if not isinstance(p50, dict):
        return None, []
    month_day = p50.get("monthDay")
    month_day = month_day.strip() if isinstance(month_day, str) else ""
    if not MONTH_DAY.fullmatch(month_day):
        return None, []
    doy = p50.get("doy")
    missing = []
    if not _is_day_of_year(doy):
        doy = None
        missing.append(f"{field}.day_of_year")
    return {"month_day": month_day, "day_of_year": doy}, missing


def _season_days(block: Any) -> tuple[int | float | None, list[str]]:
    """Copy the labeled 50% season length. Do not subtract the frost dates."""
    if not isinstance(block, dict) or "p50" not in block:
        return None, []
    value = _optional_number(block.get("p50"))
    if value is None:
        return None, []
    return value, []


def _station(station: Any) -> tuple[dict | None, list[str]]:
    if not isinstance(station, dict):
        return None, ["station"]
    result = {}
    missing = []
    station_id = station.get("id")
    name = station.get("name")
    distance = station.get("km")
    if isinstance(station_id, str) and station_id.strip():
        result["id"] = station_id.strip()
    else:
        result["id"] = None
        missing.append("station.id")
    if isinstance(name, str) and name.strip():
        result["name"] = name.strip()
    else:
        result["name"] = None
        missing.append("station.name")
    if _is_number(distance):
        result["distance_km"] = distance
    else:
        result["distance_km"] = None
        missing.append("station.distance_km")
    return result, missing


def _resolved_location(record: dict, parsed: dict) -> tuple[dict, list[str]]:
    missing = []
    state = record.get("state") if isinstance(record.get("state"), dict) else {}
    county = record.get("county") if isinstance(record.get("county"), dict) else {}
    admin1 = state.get("name") if isinstance(state.get("name"), str) and state.get("name").strip() else None
    if admin1 is None and parsed["kind"] == "city":
        admin1 = parsed["state_name"]
    county_name = county.get("name") if isinstance(county.get("name"), str) and county.get("name").strip() else None
    if parsed["kind"] == "zip":
        nearest = record.get("nearestPlace") if isinstance(record.get("nearestPlace"), dict) else {}
        name = nearest.get("name") if isinstance(nearest.get("name"), str) and nearest.get("name").strip() else None
        zip_code = parsed["zip"]
    else:
        name = record.get("name") if isinstance(record.get("name"), str) and record.get("name").strip() else None
        zip_code = record.get("representativeZip")
        zip_code = zip_code if isinstance(zip_code, str) and re.fullmatch(r"\d{5}", zip_code) else None
    if name is None:
        missing.append("resolved_location.name")
    if admin1 is None:
        missing.append("resolved_location.admin1")
    latitude, longitude, coord_missing = _coordinates(record.get("location"))
    missing.extend(coord_missing)
    return {
        "name": name,
        "admin1": admin1,
        "county": county_name,
        "country": "United States",
        "country_code": "US",
        "zip": zip_code,
        "latitude": latitude,
        "longitude": longitude,
        "matched_by": parsed["kind"],
    }, missing


def _coordinates(location: Any) -> tuple[float | None, float | None, list[str]]:
    if not isinstance(location, dict):
        return None, None, ["resolved_location.latitude", "resolved_location.longitude"]
    latitude = _optional_number(location.get("lat"))
    longitude = _optional_number(location.get("lon"))
    if latitude is None or longitude is None or not (-90 <= float(latitude) <= 90 and -180 <= float(longitude) <= 180):
        return None, None, ["resolved_location.latitude", "resolved_location.longitude"]
    return float(latitude), float(longitude), []


def _service_error(exc: SourceServiceError, query: str) -> dict:
    if exc.code == "not_found":
        return _error(
            "location_not_found",
            f"No historical frost-date record is published for {query!r}.",
        )
    return _error(exc.code, exc.message)


def _with_retrieval(payload: dict, source_urls: dict, clock: Callable[[], datetime]) -> dict:
    result = dict(payload)
    result["source_urls"] = source_urls
    result["retrieved_at"] = clock().isoformat()
    return result


def _error(code: str, message: str) -> dict:
    return {"error": code, "message": message}


def _optional_number(value: Any) -> int | float | None:
    if _is_number(value):
        return value
    return None


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_day_of_year(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 366
