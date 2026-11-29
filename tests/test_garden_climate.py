"""Offline frost-date and hardiness-zone tests. Values here are mocked, not live."""
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from agent import run_agent
from llm_client import SYSTEM_PROMPT
from permissions.policy import check_tool
from tools.frost import get_frost_dates
from tools.hardiness import get_hardiness_zone
from tools.http_json import SourceServiceError, fetch_json
from tools.registry import TOOL_SCHEMAS, execute_tool

PROMPT = (
    "Based on historical frost dates and the upcoming forecast, is it safe to plant "
    "lettuce outdoors this week in Poughkeepsie, NY?"
)
DECOY_ZONE = "9z"
DECOY_DATE = "01-01"


def _fixed_clock():
    return datetime(2026, 11, 16, 15, 0, tzinfo=timezone.utc)


def _frost_record(status="seasonal", season=183, zone=DECOY_ZONE):
    return {
        "data": {
            "name": "Poughkeepsie",
            "state": {"name": "New York", "abbrev": "NY"},
            "county": {"name": "Dutchess County"},
            "location": {"lat": 41.694595, "lon": -73.919869},
            "representativeZip": "12601",
            "zone": zone,
            "station": {"id": "USC00306820", "name": "POUGHKEEPSIE", "km": 3.59},
            "frost": {
                "status": status,
                "lastSpring": {"doy": 1, "monthDay": DECOY_DATE},
                "firstFall": {"doy": 2, "monthDay": "01-02"},
                "growingSeasonDays": 1,
                "thresholds": [
                    {
                        "thresholdF": 32,
                        "lastSpring": {"p50": {"doy": 111, "monthDay": "04-21"}},
                        "firstFall": {"p50": {"doy": 294, "monthDay": "10-21"}},
                        "growingSeasonDays": {"p50": season},
                    }
                ],
            },
        }
    }


def _zip_frost_record():
    payload = _frost_record()
    payload["data"]["nearestPlace"] = {"name": "Poughkeepsie"}
    payload["data"]["location"] = {"lat": 41.707792, "lon": -73.910601}
    return payload


def _place_index(zone=DECOY_ZONE, zip_code="12601"):
    return {
        "data": {
            "name": "Poughkeepsie",
            "state": {"name": "New York", "abbrev": "NY"},
            "county": {"name": "Dutchess County"},
            "location": {"lat": 1.0, "lon": 2.0},
            "representativeZip": zip_code,
            "zone": zone,
            "frost": {"lastSpring": {"monthDay": DECOY_DATE}},
        }
    }


def _zone_record():
    return {
        "zone": "6b",
        "temperature_range": "-5 to 0",
        "coordinates": {"lat": "41.701443", "lon": "-73.91922"},
    }


def _forecast():
    return {
        "timezone": "America/New_York",
        "daily_units": {
            "time": "iso8601",
            "temperature_2m_max": "°F",
            "temperature_2m_min": "°F",
            "precipitation_sum": "inch",
        },
        "daily": {
            "time": ["2026-11-28"],
            "temperature_2m_max": [48.0],
            "temperature_2m_min": [31.0],
            "precipitation_sum": [0.0],
        },
    }


class GardenClimateToolTests(unittest.TestCase):
    def test_schemas_permissions_and_prompt_keep_the_three_observations_apart(self):
        names = [item["function"]["name"] for item in TOOL_SCHEMAS]
        self.assertIn("get_frost_dates", names)
        self.assertIn("get_hardiness_zone", names)
        frost = next(item for item in TOOL_SCHEMAS if item["function"]["name"] == "get_frost_dates")
        zone = next(item for item in TOOL_SCHEMAS if item["function"]["name"] == "get_hardiness_zone")
        weather = next(item for item in TOOL_SCHEMAS if item["function"]["name"] == "get_weather_forecast")
        self.assertEqual(frost["function"]["parameters"]["required"], ["location"])
        self.assertEqual(zone["function"]["parameters"]["required"], ["location"])
        self.assertIn("historical", frost["function"]["description"].lower())
        self.assertIn("not a frost date", zone["function"]["description"].lower())
        self.assertIn("do not use it for historical", weather["function"]["description"].lower())

        for name in ("get_frost_dates", "get_hardiness_zone"):
            decision = check_tool(name)
            self.assertEqual(decision.status, "allowed")
            self.assertIn("Read-only", decision.reason)
        self.assertEqual(check_tool("get_zone").status, "denied")

        text = SYSTEM_PROMPT.lower()
        self.assertIn("historical average last spring and first fall frost dates", text)
        self.assertIn("usda plant hardiness zone", text)
        self.assertIn("upcoming forecast", text)
        self.assertIn("a hardiness zone does not supply frost dates", text)
        self.assertIn("call the tools the question actually needs", text)

    def test_poughkeepsie_frost_dates_use_the_labeled_normals_only(self):
        seen = []

        def fake_fetch(url, timeout):
            seen.append(url)
            return _frost_record()

        result = get_frost_dates("  Poughkeepsie, N.Y.  ", fetch=fake_fetch, clock=_fixed_clock)
        self.assertNotIn("error", result)
        self.assertEqual(seen, [
            "https://blissgarden.com/api/v1/states/new-york/places/poughkeepsie?include=frost",
        ])
        self.assertEqual(result["resolved_location"]["name"], "Poughkeepsie")
        self.assertEqual(result["resolved_location"]["admin1"], "New York")
        self.assertEqual(result["resolved_location"]["county"], "Dutchess County")
        self.assertEqual(result["resolved_location"]["zip"], "12601")
        self.assertEqual(result["resolved_location"]["country_code"], "US")
        self.assertEqual(result["last_spring_frost"], {"month_day": "04-21", "day_of_year": 111})
        self.assertEqual(result["first_fall_frost"], {"month_day": "10-21", "day_of_year": 294})
        self.assertEqual(result["growing_season_days"], 183)
        self.assertEqual(result["threshold_f"], 32)
        self.assertEqual(result["probability_percent"], 50)
        self.assertEqual(result["station"]["id"], "USC00306820")
        self.assertEqual(result["data_kind"], "historical_frost_normals")
        self.assertEqual(result["normals_period"], "1991-2020")
        self.assertEqual(result["source"]["dataset"], "NOAA NCEI U.S. Climate Normals 1991-2020")
        self.assertIn("blissgarden.com", result["source_urls"]["frost"])
        self.assertEqual(result["retrieved_at"], _fixed_clock().isoformat())
        self.assertEqual(result["missing_fields"], [])
        encoded = json.dumps(result)
        self.assertNotIn(DECOY_ZONE, encoded)
        self.assertNotIn(DECOY_DATE, encoded)
        self.assertNotIn("phzmapi.org", encoded)

    def test_zip_frost_lookup_and_registry_dispatch(self):
        def fake_fetch(url, timeout):
            self.assertIn("/zips/12601?include=frost", url)
            return _zip_frost_record()

        with mock.patch("tools.frost.fetch_json", fake_fetch):
            result = execute_tool("get_frost_dates", {"location": "12601-1234"})
        self.assertEqual(result["resolved_location"]["matched_by"], "zip")
        self.assertEqual(result["resolved_location"]["zip"], "12601")
        self.assertEqual(result["last_spring_frost"]["month_day"], "04-21")
        self.assertNotIn(DECOY_ZONE, json.dumps(result))

    def test_missing_season_length_is_not_calculated_from_the_dates(self):
        payload = _frost_record(season=None)
        payload["data"]["frost"]["thresholds"][0]["growingSeasonDays"] = {"p10": 10}
        result = get_frost_dates("Poughkeepsie, NY", fetch=lambda url, timeout: payload)
        self.assertIsNone(result["growing_season_days"])
        self.assertIn("growing_season_days", result["missing_fields"])
        self.assertEqual(result["last_spring_frost"]["month_day"], "04-21")
        self.assertNotEqual(result["growing_season_days"], 183)

    def test_frost_free_place_keeps_dates_null(self):
        payload = _frost_record(status="frost_free", zone=DECOY_ZONE)
        payload["data"]["frost"]["thresholds"] = []
        result = get_frost_dates("Key West, FL", fetch=lambda url, timeout: payload, clock=_fixed_clock)
        self.assertNotIn("error", result)
        self.assertEqual(result["frost_status"], "frost_free")
        self.assertIsNone(result["last_spring_frost"])
        self.assertIsNone(result["first_fall_frost"])
        self.assertIsNone(result["growing_season_days"])
        self.assertNotIn(DECOY_ZONE, json.dumps(result))
        self.assertNotIn(DECOY_DATE, json.dumps(result))

    def test_unlabeled_summary_dates_are_not_used(self):
        payload = _frost_record()
        payload["data"]["frost"]["thresholds"] = []
        result = get_frost_dates("Poughkeepsie, NY", fetch=lambda url, timeout: payload)
        self.assertEqual(result["error"], "incomplete_source")
        self.assertNotIn("last_spring_frost", result)
        encoded = json.dumps(result)
        self.assertNotIn(DECOY_DATE, encoded)
        self.assertNotIn(DECOY_ZONE, encoded)

    def test_hardiness_zone_comes_from_the_zip_listing_not_the_place_index(self):
        seen = []

        def fake_fetch(url, timeout):
            seen.append(url)
            if "blissgarden.com" in url:
                self.assertNotIn("include=frost", url)
                return _place_index()
            self.assertEqual(url, "https://phzmapi.org/12601.json")
            return _zone_record()

        result = get_hardiness_zone("St. Louis, MO", fetch=fake_fetch, clock=_fixed_clock)
        self.assertNotIn("error", result)
        self.assertEqual(seen[0], "https://blissgarden.com/api/v1/states/missouri/places/st-louis")
        self.assertEqual(result["zone"], "6b")
        self.assertEqual(result["temperature_range_f"], "-5 to 0")
        self.assertEqual(result["resolved_location"]["name"], "Poughkeepsie")
        self.assertEqual(result["resolved_location"]["zip"], "12601")
        self.assertAlmostEqual(result["resolved_location"]["latitude"], 41.701443)
        self.assertNotEqual(result["resolved_location"]["latitude"], 1.0)
        self.assertEqual(result["data_kind"], "hardiness_zone")
        self.assertEqual(result["map_year"], 2023)
        self.assertEqual(result["source"]["provider"], "phzmapi.org")
        self.assertIn("phzmapi.org", result["source_urls"]["zone"])
        self.assertIn("blissgarden.com", result["source_urls"]["place"])
        self.assertEqual(result["retrieved_at"], _fixed_clock().isoformat())
        encoded = json.dumps(result)
        self.assertNotIn(DECOY_ZONE, encoded)
        self.assertNotIn(DECOY_DATE, encoded)
        self.assertNotIn("last_spring_frost", encoded)

    def test_zip_zone_lookup_does_not_call_the_place_index(self):
        def fake_fetch(url, timeout):
            self.assertEqual(url, "https://phzmapi.org/12601.json")
            return _zone_record()

        with mock.patch("tools.hardiness.fetch_json", fake_fetch):
            result = execute_tool("get_hardiness_zone", {"location": "12601"})
        self.assertEqual(result["zone"], "6b")
        self.assertIsNone(result["resolved_location"]["name"])
        self.assertIsNone(result["source"]["place_index"])
        self.assertNotIn("place", result["source_urls"])

    def test_invalid_and_unsupported_locations_do_not_call_the_network(self):
        def fail_fetch(url, timeout):
            raise AssertionError(url)

        invalid = ["", "   ", "Springfield", "Poughkeepsie", "1234", "http://example.com", None, 12601, "Poughkeepsie, USA"]
        for location in invalid:
            frost = get_frost_dates(location, fetch=fail_fetch)
            zone = get_hardiness_zone(location, fetch=fail_fetch)
            self.assertEqual(frost["error"], "invalid_input", location)
            self.assertEqual(zone["error"], "invalid_input", location)
            self.assertNotIn("last_spring_frost", frost)
            self.assertNotIn("zone", zone)

        for location in ("Paris, France", "London, UK"):
            frost = get_frost_dates(location, fetch=fail_fetch)
            zone = get_hardiness_zone(location, fetch=fail_fetch)
            self.assertEqual(frost["error"], "unsupported_location", location)
            self.assertEqual(zone["error"], "unsupported_location", location)
            self.assertNotIn("source_urls", frost)
            self.assertNotIn("zone", zone)

    def test_unpublished_place_is_not_found(self):
        def missing(url, timeout):
            raise SourceServiceError("not_found", "Climate data source has no record for this request.")

        frost = get_frost_dates("NotARealPlaceXYZ, NY", fetch=missing, clock=_fixed_clock)
        self.assertEqual(frost["error"], "location_not_found")
        self.assertNotIn("last_spring_frost", frost)
        self.assertIn("blissgarden.com", frost["source_urls"]["frost"])

        zone = get_hardiness_zone("NotARealPlaceXYZ, NY", fetch=missing, clock=_fixed_clock)
        self.assertEqual(zone["error"], "location_not_found")
        self.assertNotIn("zone", zone)
        self.assertNotIn("phzmapi.org", json.dumps(zone["source_urls"]))

    def test_zone_listing_miss_does_not_copy_the_place_index_zone(self):
        def fake_fetch(url, timeout):
            if "blissgarden.com" in url:
                return _place_index(zone=DECOY_ZONE)
            raise SourceServiceError("not_found", "missing zip")

        result = get_hardiness_zone("Poughkeepsie, NY", fetch=fake_fetch)
        self.assertEqual(result["error"], "location_not_found")
        self.assertIn("12601", result["message"])
        self.assertIn("place", result["source_urls"])
        self.assertIn("zone", result["source_urls"])
        self.assertNotIn(DECOY_ZONE, json.dumps(result))
        self.assertNotIn("6b", json.dumps(result))

    def test_place_index_without_a_zip_does_not_invent_a_zone(self):
        calls = []

        def fake_fetch(url, timeout):
            calls.append(url)
            payload = _place_index(zone=DECOY_ZONE, zip_code="")
            payload["data"]["representativeZip"] = None
            return payload

        result = get_hardiness_zone("Poughkeepsie, NY", fetch=fake_fetch)
        self.assertEqual(result["error"], "incomplete_source")
        self.assertEqual(len(calls), 1)
        self.assertNotIn("phzmapi.org", calls[0])
        self.assertNotIn("zone", result)
        self.assertNotIn(DECOY_ZONE, json.dumps(result))

    def test_source_failures_do_not_invent_frost_dates_or_zones(self):
        cases = [
            SourceServiceError("timeout", "Climate data source request timed out."),
            SourceServiceError("http_error", "Climate data source returned HTTP 503."),
            SourceServiceError("network_error", "Climate data source could not be reached."),
            SourceServiceError("invalid_response", "Climate data source returned data that was not valid JSON."),
        ]
        for exc in cases:
            frost = get_frost_dates("Poughkeepsie, NY", fetch=self._raise(exc))
            zone = get_hardiness_zone("12601", fetch=self._raise(exc))
            self.assertEqual(frost["error"], exc.code)
            self.assertEqual(zone["error"], exc.code)
            self.assertNotIn("last_spring_frost", frost)
            self.assertNotIn("zone", zone)
            self.assertNotIn("04-21", json.dumps(frost))
            self.assertNotIn("6b", json.dumps(zone))

    def test_zone_request_error_after_place_resolution_keeps_both_urls(self):
        def fake_fetch(url, timeout):
            if "blissgarden.com" in url:
                return _place_index()
            raise SourceServiceError("http_error", "Climate data source returned HTTP 500.")

        result = get_hardiness_zone("Poughkeepsie, NY", fetch=fake_fetch)
        self.assertEqual(result["error"], "http_error")
        self.assertIn("place", result["source_urls"])
        self.assertIn("zone", result["source_urls"])
        self.assertNotIn(DECOY_ZONE, json.dumps(result))

    def test_fetch_json_maps_http_timeout_and_invalid_json(self):
        with mock.patch("tools.http_json.urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(SourceServiceError) as caught:
                fetch_json("https://phzmapi.org/12601.json", 1)
            self.assertEqual(caught.exception.code, "timeout")

        http_error = urllib.error.HTTPError("https://phzmapi.org/00000.json", 404, "missing", hdrs=None, fp=None)
        with mock.patch("tools.http_json.urllib.request.urlopen", side_effect=http_error):
            with self.assertRaises(SourceServiceError) as caught:
                fetch_json("https://phzmapi.org/00000.json", 1)
            self.assertEqual(caught.exception.code, "not_found")

        unavailable = urllib.error.HTTPError("https://phzmapi.org/12601.json", 503, "unavailable", hdrs=None, fp=None)
        with mock.patch("tools.http_json.urllib.request.urlopen", side_effect=unavailable):
            with self.assertRaises(SourceServiceError) as caught:
                fetch_json("https://phzmapi.org/12601.json", 1)
            self.assertEqual(caught.exception.code, "http_error")
            self.assertIn("503", caught.exception.message)

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self):
                return b"not-json"

        with mock.patch("tools.http_json.urllib.request.urlopen", return_value=FakeResponse()):
            with self.assertRaises(SourceServiceError) as caught:
                fetch_json("https://blissgarden.com/api/v1/zips/12601", 1)
            self.assertEqual(caught.exception.code, "invalid_response")

    def test_fetch_json_identifies_the_app(self):
        captured = {}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self):
                return b'{"zone": "6b"}'

        def fake_urlopen(request, timeout):
            captured["agent"] = request.get_header("User-agent")
            captured["timeout"] = timeout
            return FakeResponse()

        with mock.patch("tools.http_json.urllib.request.urlopen", side_effect=fake_urlopen):
            payload = fetch_json("https://phzmapi.org/12601.json", 7)
        self.assertEqual(payload["zone"], "6b")
        self.assertEqual(captured["agent"], "GardeningChatbot/0.1 (student project)")
        self.assertEqual(captured["timeout"], 7)

    def test_invalid_tool_arguments_are_not_executed(self):
        def fail_fetch(url, timeout):
            raise AssertionError(url)

        class BadArgsModel:
            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    return {"content": "The tool arguments were invalid.", "tool_calls": []}
                return {"content": None, "tool_calls": [{
                    "id": "bad-json",
                    "type": "function",
                    "function": {"name": "get_frost_dates", "arguments": "{bad"},
                }]}

        with mock.patch("tools.frost.fetch_json", fail_fetch):
            with tempfile.TemporaryDirectory() as tmp:
                result = run_agent("Check frost dates", model=BadArgsModel(), trace_dir=tmp)
        self.assertEqual(result["trace"][0]["permission"], "allowed")
        self.assertIn("error", result["trace"][0]["result"])
        self.assertNotIn("last_spring_frost", result["trace"][0]["result"])

    def _raise(self, exc):
        def fetch(url, timeout):
            raise exc
        return fetch


class SequentialToolTests(unittest.TestCase):
    def test_model_selects_frost_dates_then_the_forecast_from_the_first_observation(self):
        def fake_weather(url, timeout):
            if "geocoding-api.open-meteo.com" in url:
                return {"results": [{
                    "name": "Poughkeepsie",
                    "latitude": 41.70037,
                    "longitude": -73.92097,
                    "feature_code": "PPLA2",
                    "country_code": "US",
                    "timezone": "America/New_York",
                    "country": "United States",
                    "admin1": "New York",
                    "population": 30371,
                }]}
            if "api.open-meteo.com" in url:
                return _forecast()
            raise AssertionError(url)

        def fake_frost(url, timeout):
            self.assertIn("poughkeepsie", url)
            return _frost_record()

        def fail_zone(url, timeout):
            raise AssertionError(url)

        class SelectingModel:
            def complete(self, messages, tools):
                names = [item["function"]["name"] for item in tools]
                for required in ("get_frost_dates", "get_hardiness_zone", "get_weather_forecast"):
                    if required not in names:
                        raise AssertionError(required)
                observed = [message for message in messages if message["role"] == "tool"]
                called = [message["name"] for message in observed]
                if "get_frost_dates" not in called:
                    return {"content": None, "tool_calls": [{
                        "id": "call_frost",
                        "type": "function",
                        "function": {
                            "name": "get_frost_dates",
                            "arguments": json.dumps({"location": "Poughkeepsie, NY"}),
                        },
                    }]}
                frost = json.loads(next(
                    message["content"] for message in observed if message["name"] == "get_frost_dates"
                ))
                if frost["last_spring_frost"]["month_day"] != "04-21":
                    raise AssertionError("second selection did not see the frost observation")
                if "get_weather_forecast" not in called:
                    return {"content": None, "tool_calls": [{
                        "id": "call_weather",
                        "type": "function",
                        "function": {
                            "name": "get_weather_forecast",
                            "arguments": json.dumps({"location": "Poughkeepsie, NY", "days": 7}),
                        },
                    }]}
                weather = json.loads(next(
                    message["content"] for message in observed if message["name"] == "get_weather_forecast"
                ))
                low = weather["daily"][0]["temperature_min_f"]
                return {
                    "content": f"Historical last spring frost is 04-21. Forecast low is {low} F.",
                    "tool_calls": [],
                }

        with mock.patch("tools.weather.fetch_json", fake_weather), \
                mock.patch("tools.frost.fetch_json", fake_frost), \
                mock.patch("tools.hardiness.fetch_json", fail_zone):
            with tempfile.TemporaryDirectory() as tmp:
                result = run_agent(PROMPT, model=SelectingModel(), trace_dir=tmp)
                saved = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))

        self.assertEqual([event["tool"] for event in saved["events"] if event["event"] == "llm_tool_selection"], [
            "get_frost_dates",
            "get_weather_forecast",
        ])
        self.assertEqual([record["permission"] for record in saved["trace"]], ["allowed", "allowed"])
        self.assertEqual(saved["trace"][0]["result"]["last_spring_frost"]["month_day"], "04-21")
        self.assertEqual(saved["trace"][1]["result"]["daily"][0]["temperature_min_f"], 31.0)
        self.assertEqual(saved["status"], "completed")
        self.assertIn("04-21", saved["answer"])
        self.assertIn("31.0", saved["answer"])
        self.assertNotIn(DECOY_ZONE, json.dumps(saved))

    def test_only_the_tool_the_model_selects_is_called(self):
        def fake_zone(url, timeout):
            self.assertEqual(url, "https://phzmapi.org/12601.json")
            return _zone_record()

        def fail_other(url, timeout):
            raise AssertionError(url)

        class ZoneOnlyModel:
            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    observation = json.loads(next(
                        message["content"] for message in messages if message["role"] == "tool"
                    ))
                    return {"content": f"The zone is {observation['zone']}.", "tool_calls": []}
                return {"content": None, "tool_calls": [{
                    "id": "call_zone",
                    "type": "function",
                    "function": {
                        "name": "get_hardiness_zone",
                        "arguments": json.dumps({"location": "12601"}),
                    },
                }]}

        with mock.patch("tools.hardiness.fetch_json", fake_zone), \
                mock.patch("tools.frost.fetch_json", fail_other), \
                mock.patch("tools.weather.fetch_json", fail_other):
            with tempfile.TemporaryDirectory() as tmp:
                result = run_agent("What zone is 12601?", model=ZoneOnlyModel(), trace_dir=tmp)

        self.assertEqual([record["tool"] for record in result["trace"]], ["get_hardiness_zone"])
        self.assertEqual(result["trace"][0]["result"]["zone"], "6b")
        self.assertIn("6b", result["answer"])


if __name__ == "__main__":
    unittest.main()
