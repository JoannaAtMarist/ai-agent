"""USDA plant hardiness zone for a U.S. place.

The zone value comes only from phzmapi.org, a static ZIP-code listing derived
from the 2023 USDA Plant Hardiness Zone Map bulk data published by the PRISM
Climate Group at Oregon State University. It is not the official USDA map viewer.

A city and state are resolved to the source's representative ZIP code through
the BlissGarden place index (U.S. Census place names). That response also
contains a zone and frost dates. Those fields are ignored. If the ZIP is not
in the phzmapi listing, this tool returns an error and does not substitute the
other source's zone. A ZIP code is looked up directly and does not call the
place index.

Coverage and limitations:
- United States ZIP codes present in the 2023 phzmapi listing. Not every ZIP
  is listed. A 404 means there is no zone to report.
- City lookup works when the place index publishes that city and its
  representative ZIP is in the zone listing. The zone is for the ZIP area,
  not a particular garden bed.
- Outside the United States, or a city without a state, returns an error.
- The zone is not a frost date and is not a weather forecast.
"""
import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable

from tools.http_json import SourceServiceError, fetch_json
from tools.places import parse_us_location

PLACE_API = "https://blissgarden.com/api/v1"
ZONE_API = "https://phzmapi.org"
DEFAULT_TIMEOUT_SECONDS = 15

Fetch = Callable[[str, float], dict]

COVERAGE = (
    "2023 USDA/PRISM half-zones for U.S. ZIP codes listed by phzmapi.org. "
    "Not every ZIP is listed. A city is zoned only through its representative ZIP. "
    "The zone covers that ZIP area, not one garden bed."
)
NOTE = (
    "2023 USDA plant hardiness half-zone for this ZIP code area, from the PRISM ZIP listing. "
    "It is not a frost date, not a forecast, and not a measurement of one garden bed."
)


def get_hardiness_zone(
    location: str,
    *,
    fetch: Fetch | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Return a hardiness zone, or an error object with no invented zone."""
    parsed, problem = parse_us_location(location)
    if problem:
        return problem

    fetch_json_fn = fetch or fetch_json
    clock_fn = clock or (lambda: datetime.now(timezone.utc))
    if parsed["kind"] == "zip":
        return _zone_from_zip(
            parsed["zip"],
            parsed,
            place_url=None,
            place=None,
            fetch_json_fn=fetch_json_fn,
            timeout=timeout,
            clock_fn=clock_fn,
        )

    place_url = place_index_url(parsed)
    try:
        payload = fetch_json_fn(place_url, timeout)
    except SourceServiceError as exc:
        return _with_retrieval(_service_error(exc, parsed["location_query"]), {"place": place_url}, clock_fn)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        return _with_retrieval(
            _error("invalid_response", "Place index returned an unexpected payload."),
            {"place": place_url},
            clock_fn,
        )
    place = payload["data"]
    zip_code = place.get("representativeZip")
    if not isinstance(zip_code, str) or not re.fullmatch(r"\d{5}", zip_code):
        return _with_retrieval(
            _error(
                "incomplete_source",
                "Place index did not include a ZIP code, so no hardiness zone is reported.",
            ),
            {"place": place_url},
            clock_fn,
        )
    return _zone_from_zip(
        zip_code,
        parsed,
        place_url=place_url,
        place=place,
        fetch_json_fn=fetch_json_fn,
        timeout=timeout,
        clock_fn=clock_fn,
    )


def place_index_url(parsed: dict) -> str:
    state = urllib.parse.quote(parsed["state_slug"])
    city = urllib.parse.quote(parsed["city_slug"])
    return f"{PLACE_API}/states/{state}/places/{city}"


def zone_url(zip_code: str) -> str:
    return f"{ZONE_API}/{urllib.parse.quote(zip_code)}.json"


def _zone_from_zip(
    zip_code: str,
    parsed: dict,
    *,
    place_url: str | None,
    place: dict | None,
    fetch_json_fn: Fetch,
    timeout: float,
    clock_fn: Callable[[], datetime],
) -> dict:
    url = zone_url(zip_code)
    source_urls = {"zone": url}
    if place_url:
        source_urls = {"place": place_url, "zone": url}
    try:
        payload = fetch_json_fn(url, timeout)
    except SourceServiceError as exc:
        if exc.code == "not_found":
            message = f"No 2023 USDA hardiness zone is published for ZIP {zip_code}."
            if place and isinstance(place.get("name"), str):
                message = (
                    f"No 2023 USDA hardiness zone is published for ZIP {zip_code}, "
                    f"the representative ZIP for {place['name']}."
                )
            failure = _error("location_not_found", message)
        else:
            failure = _error(exc.code, exc.message)
        return _with_retrieval(failure, source_urls, clock_fn)

    if not isinstance(payload, dict):
        return _with_retrieval(
            _error("invalid_response", "Hardiness-zone source returned an unexpected payload."),
            source_urls,
            clock_fn,
        )
    zone = payload.get("zone")
    if not isinstance(zone, str) or not zone.strip():
        return _with_retrieval(
            _error("incomplete_source", "Hardiness-zone source did not include a zone."),
            source_urls,
            clock_fn,
        )

    temperature_range = payload.get("temperature_range")
    missing = []
    if isinstance(temperature_range, str) and temperature_range.strip():
        temperature_range = temperature_range.strip()
    else:
        temperature_range = None
        missing.append("temperature_range_f")
    latitude, longitude, coord_missing = _zip_coordinates(payload.get("coordinates"))
    missing.extend(coord_missing)
    resolved, place_missing = _resolved_location(parsed, zip_code, place, latitude, longitude)
    missing.extend(place_missing)
    return _with_retrieval(
        {
            "location_query": parsed["location_query"],
            "resolved_location": resolved,
            "zone": zone.strip(),
            "temperature_range_f": temperature_range,
            "missing_fields": missing,
            "data_kind": "hardiness_zone",
            "map_year": 2023,
            "source": {
                "dataset": "USDA Plant Hardiness Zone Map 2023",
                "publisher": "PRISM Climate Group, Oregon State University",
                "provider": "phzmapi.org",
                "provider_docs": "https://phzmapi.org/",
                "place_index": (
                    "U.S. Census place names via BlissGarden, used only to choose a ZIP code"
                    if place_url else None
                ),
            },
            "coverage": COVERAGE,
            "note": NOTE,
        },
        source_urls,
        clock_fn,
    )


def _resolved_location(
    parsed: dict,
    zip_code: str,
    place: dict | None,
    latitude: float | None,
    longitude: float | None,
) -> tuple[dict, list[str]]:
    missing = []
    name = None
    admin1 = None
    county_name = None
    if isinstance(place, dict):
        if isinstance(place.get("name"), str) and place.get("name").strip():
            name = place["name"].strip()
        state = place.get("state") if isinstance(place.get("state"), dict) else {}
        if isinstance(state.get("name"), str) and state.get("name").strip():
            admin1 = state["name"].strip()
        county = place.get("county") if isinstance(place.get("county"), dict) else {}
        if isinstance(county.get("name"), str) and county.get("name").strip():
            county_name = county["name"].strip()
    if name is None and parsed["kind"] == "city":
        missing.append("resolved_location.name")
    if admin1 is None and parsed["kind"] == "city":
        admin1 = parsed["state_name"]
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


def _zip_coordinates(coordinates: Any) -> tuple[float | None, float | None, list[str]]:
    if not isinstance(coordinates, dict):
        return None, None, ["resolved_location.latitude", "resolved_location.longitude"]
    latitude = _coordinate(coordinates.get("lat"))
    longitude = _coordinate(coordinates.get("lon"))
    if latitude is None or longitude is None or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None, None, ["resolved_location.latitude", "resolved_location.longitude"]
    return latitude, longitude, []


def _coordinate(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _service_error(exc: SourceServiceError, query: str) -> dict:
    if exc.code == "not_found":
        return _error("location_not_found", f"No published U.S. place matched {query!r}.")
    return _error(exc.code, exc.message)


def _with_retrieval(payload: dict, source_urls: dict, clock: Callable[[], datetime]) -> dict:
    result = dict(payload)
    result["source_urls"] = source_urls
    result["retrieved_at"] = clock().isoformat()
    return result


def _error(code: str, message: str) -> dict:
    return {"error": code, "message": message}
