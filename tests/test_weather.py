"""Offline weather and tracing tests. Forecast numbers here are mocked, not live."""
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from agent import run_agent
from llm_client import SYSTEM_PROMPT
from permissions.policy import check_tool
from tools.registry import TOOL_SCHEMAS, execute_tool
from tools.weather import (
    WeatherServiceError,
    choose_location,
    fetch_json,
    get_weather_forecast,
)
from tracing import sanitize

POUGHKEEPSIE = {
    "name": "Poughkeepsie",
    "latitude": 41.70037,
    "longitude": -73.92097,
    "feature_code": "PPLA2",
    "country_code": "US",
    "timezone": "America/New_York",
    "country": "United States",
    "admin1": "New York",
    "population": 30371,
}
HELIPORT = {
    "name": "Poughkeepsie Main Plant Heliport",
    "latitude": 41.65009,
    "longitude": -73.94903,
    "feature_code": "AIRH",
    "country_code": "US",
    "country": "United States",
    "admin1": "New York",
}
SPRINGFIELD = [
    {"name": "Springfield", "latitude": 37.21533, "longitude": -93.29824, "feature_code": "PPLA2",
     "country": "United States", "country_code": "US", "admin1": "Missouri"},
    {"name": "Springfield", "latitude": 39.80172, "longitude": -89.64371, "feature_code": "PPLA",
     "country": "United States", "country_code": "US", "admin1": "Illinois"},
]
FORECAST = {
    "timezone": "America/New_York",
    "daily_units": {
        "time": "iso8601",
        "temperature_2m_max": "°F",
        "temperature_2m_min": "°F",
        "precipitation_sum": "inch",
    },
    "daily": {
        "time": ["2026-11-16", "2026-11-17", "2026-11-18"],
        "temperature_2m_max": [53.0, 56.5, 61.1],
        "temperature_2m_min": [27.1, 29.4, 31.2],
        "precipitation_sum": [0.0, 0.0, 0.0],
    },
}
FROST_PROMPT = (
    "I have a raised garden bed in Poughkeepsie, NY, with lettuce growing in it. "
    "Check the weather for the next three days and tell me whether I should be concerned about frost."
)


def _fixed_clock():
    return datetime(2026, 11, 16, 15, 0, tzinfo=timezone.utc)


class WeatherToolTests(unittest.TestCase):
    def test_schema_is_available_to_the_model(self):
        schema = next(item for item in TOOL_SCHEMAS if item["function"]["name"] == "get_weather_forecast")
        parameters = schema["function"]["parameters"]
        self.assertIn("location", parameters["properties"])
        self.assertEqual(parameters["properties"]["days"]["type"], "integer")
        self.assertEqual(parameters["required"], ["location"])

    def test_system_prompt_separates_live_weather_from_general_advice(self):
        text = SYSTEM_PROMPT.lower()
        self.assertIn("gardening assistant", text)
        self.assertIn("call a supplied tool", text)
        self.assertIn("do not invent weather", text)
        self.assertIn("general gardening advice", text)
        self.assertIn("fahrenheit", text)

    def test_weather_tool_is_read_only_and_unknown_tools_stay_blocked(self):
        decision = check_tool("get_weather_forecast")
        self.assertEqual(decision.status, "allowed")
        self.assertIn("Read-only", decision.reason)
        self.assertEqual(check_tool("get_weather").status, "denied")
        self.assertEqual(check_tool("not_a_real_tool").status, "denied")
        self.assertEqual(check_tool("execute_shell").status, "denied")

    def test_invalid_location_and_days_do_not_call_the_network(self):
        def fail_fetch(url, timeout):
            raise AssertionError(f"network should not be called for {url}")

        cases = [
            ("", 3),
            ("   ", 3),
            ("12345", 3),
            ("Poughkeepsie", 0),
            ("Poughkeepsie", 17),
            ("Poughkeepsie", True),
            ("Poughkeepsie", 3.0),
            ("Poughkeepsie", "3"),
            (None, 3),
            ("http://example.com", 3),
        ]
        for location, days in cases:
            result = get_weather_forecast(location, days, fetch=fail_fetch)
            self.assertEqual(result["error"], "invalid_input", result)
            self.assertNotIn("daily", result)
            self.assertNotIn("temperature_min_f", json.dumps(result))

    def test_location_not_found(self):
        result = get_weather_forecast(
            "NotARealPlaceXYZ",
            fetch=lambda url, timeout: {"generationtime_ms": 0.1},
            clock=_fixed_clock,
        )
        self.assertEqual(result["error"], "location_not_found")
        self.assertNotIn("daily", result)
        self.assertIn("geocoding-api.open-meteo.com", result["source_urls"]["geocoding"])
        self.assertEqual(result["retrieved_at"], _fixed_clock().isoformat())

    def test_ambiguous_location_returns_candidates_without_a_forecast(self):
        result = get_weather_forecast("Springfield", fetch=lambda url, timeout: {"results": SPRINGFIELD})
        self.assertEqual(result["error"], "ambiguous_location")
        self.assertGreaterEqual(len(result["candidates"]), 2)
        self.assertNotIn("daily", result)
        self.assertNotIn("temperature_min_f", json.dumps(result))

    def test_region_hint_selects_one_springfield(self):
        chosen, error = choose_location("Springfield, IL", SPRINGFIELD)
        self.assertIsNone(error)
        self.assertEqual(chosen["admin1"], "Illinois")

    def test_poughkeepsie_prefers_the_city_over_the_heliport(self):
        calls = []

        def fake_fetch(url, timeout):
            calls.append(url)
            if "geocoding-api.open-meteo.com" in url:
                self.assertIn("Poughkeepsie", url)
                return {"results": [POUGHKEEPSIE, HELIPORT]}
            self.assertIn("temperature_unit=fahrenheit", url)
            self.assertIn("precipitation_unit=inch", url)
            self.assertIn("forecast_days=3", url)
            self.assertIn("latitude=41.700370", url)
            self.assertNotIn("41.650090", url)
            return FORECAST

        result = get_weather_forecast(
            "  Poughkeepsie, NY  ",
            fetch=fake_fetch,
            clock=_fixed_clock,
        )
        self.assertNotIn("error", result)
        self.assertEqual(result["resolved_location"]["name"], "Poughkeepsie")
        self.assertEqual(result["resolved_location"]["admin1"], "New York")
        self.assertEqual(result["temperature_unit"], "fahrenheit")
        self.assertEqual(result["precipitation_unit"], "inch")
        self.assertEqual(result["requested_days"], 3)
        self.assertEqual(result["daily"][0]["date"], "2026-11-16")
        self.assertEqual(result["daily"][0]["temperature_min_f"], 27.1)
        self.assertEqual(result["daily"][0]["temperature_max_f"], 53.0)
        self.assertEqual(result["daily"][0]["precipitation"], 0.0)
        self.assertEqual(result["missing_fields"], [])
        self.assertFalse(result["partial"])
        self.assertEqual(result["data_kind"], "forecast")
        self.assertIn("api.open-meteo.com", result["source_urls"]["forecast"])
        self.assertEqual(len(calls), 2)

    def test_days_default_to_three(self):
        seen = []

        def fake_fetch(url, timeout):
            seen.append(url)
            if "geocoding-api" in url:
                return {"results": [POUGHKEEPSIE]}
            return FORECAST

        with mock.patch("tools.weather.fetch_json", fake_fetch):
            result = execute_tool("get_weather_forecast", {"location": "Poughkeepsie, NY"})
        self.assertEqual(result["requested_days"], 3)
        self.assertTrue(any("forecast_days=3" in url for url in seen))

    def test_missing_temperature_stays_null(self):
        payload = {
            "daily_units": {
                "temperature_2m_max": "°F",
                "temperature_2m_min": "°F",
                "precipitation_sum": "inch",
            },
            "daily": {
                "time": ["2026-11-16"],
                "temperature_2m_max": [53.0],
                "temperature_2m_min": [None],
                "precipitation_sum": [0.0],
            },
        }

        def fake_fetch(url, timeout):
            if "geocoding-api" in url:
                return {"results": [POUGHKEEPSIE]}
            return payload

        result = get_weather_forecast("Poughkeepsie, NY", days=1, fetch=fake_fetch)
        self.assertIsNone(result["daily"][0]["temperature_min_f"])
        self.assertIn("daily[0].temperature_min_f", result["missing_fields"])
        self.assertNotIn("32", json.dumps(result["daily"]))

    def test_celsius_payload_is_not_relabeled(self):
        payload = json.loads(json.dumps(FORECAST))
        payload["daily_units"]["temperature_2m_max"] = "°C"
        payload["daily_units"]["temperature_2m_min"] = "°C"

        def fake_fetch(url, timeout):
            if "geocoding-api" in url:
                return {"results": [POUGHKEEPSIE]}
            return payload

        result = get_weather_forecast("Poughkeepsie, NY", fetch=fake_fetch)
        self.assertEqual(result["error"], "incomplete_forecast")
        self.assertNotIn("daily", result)

    def test_shorter_forecast_is_not_padded(self):
        payload = {
            "timezone": "America/New_York",
            "daily_units": FORECAST["daily_units"],
            "daily": {
                "time": ["2026-11-16"],
                "temperature_2m_max": [53.0],
                "temperature_2m_min": [27.1],
                "precipitation_sum": [0.0],
            },
        }

        def fake_fetch(url, timeout):
            if "geocoding-api" in url:
                return {"results": [POUGHKEEPSIE]}
            return payload

        result = get_weather_forecast("Poughkeepsie, NY", days=3, fetch=fake_fetch)
        self.assertEqual(len(result["daily"]), 1)
        self.assertTrue(result["partial"])
        self.assertEqual([day["date"] for day in result["daily"]], ["2026-11-16"])

    def test_service_errors_do_not_invent_weather(self):
        cases = [
            WeatherServiceError("timeout", "Weather service request timed out."),
            WeatherServiceError("http_error", "Weather service returned HTTP 503."),
            WeatherServiceError("network_error", "Weather service could not be reached."),
            WeatherServiceError("invalid_response", "Weather service returned data that was not valid JSON."),
        ]
        for exc in cases:
            result = get_weather_forecast("Poughkeepsie, NY", fetch=self._raise(exc))
            self.assertEqual(result["error"], exc.code)
            self.assertNotIn("daily", result)
            self.assertNotIn("temperature_min_f", json.dumps(result))

    def test_forecast_error_after_geocoding_keeps_both_urls(self):
        def fake_fetch(url, timeout):
            if "geocoding-api" in url:
                return {"results": [POUGHKEEPSIE]}
            raise WeatherServiceError("http_error", "Weather service returned HTTP 500.")

        result = get_weather_forecast("Poughkeepsie, NY", fetch=fake_fetch)
        self.assertEqual(result["error"], "http_error")
        self.assertIn("geocoding", result["source_urls"])
        self.assertIn("forecast", result["source_urls"])
        self.assertNotIn("daily", result)

    def test_fetch_json_maps_http_timeout_and_invalid_json(self):
        with mock.patch("tools.weather.urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(WeatherServiceError) as caught:
                fetch_json("https://api.open-meteo.com/v1/forecast", 1)
            self.assertEqual(caught.exception.code, "timeout")

        http_error = urllib.error.HTTPError(
            "https://api.open-meteo.com/v1/forecast", 503, "unavailable", hdrs=None, fp=None
        )
        with mock.patch("tools.weather.urllib.request.urlopen", side_effect=http_error):
            with self.assertRaises(WeatherServiceError) as caught:
                fetch_json("https://api.open-meteo.com/v1/forecast", 1)
            self.assertEqual(caught.exception.code, "http_error")
            self.assertIn("503", caught.exception.message)

        with mock.patch(
            "tools.weather.urllib.request.urlopen",
            side_effect=urllib.error.URLError(TimeoutError("timed out")),
        ):
            with self.assertRaises(WeatherServiceError) as caught:
                fetch_json("https://api.open-meteo.com/v1/forecast", 1)
            self.assertEqual(caught.exception.code, "timeout")

        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, exc_type, exc, traceback):
                return False
            def read(self):
                return b"not-json"

        with mock.patch("tools.weather.urllib.request.urlopen", return_value=FakeResponse()):
            with self.assertRaises(WeatherServiceError) as caught:
                fetch_json("https://api.open-meteo.com/v1/forecast", 1)
            self.assertEqual(caught.exception.code, "invalid_response")

    def test_fetch_json_identifies_the_app(self):
        captured = {}

        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, exc_type, exc, traceback):
                return False
            def read(self):
                return b'{"results": []}'

        def fake_urlopen(request, timeout):
            captured["agent"] = request.get_header("User-agent")
            captured["timeout"] = timeout
            return FakeResponse()

        with mock.patch("tools.weather.urllib.request.urlopen", side_effect=fake_urlopen):
            payload = fetch_json("https://geocoding-api.open-meteo.com/v1/search?name=Paris", 7)
        self.assertEqual(payload, {"results": []})
        self.assertEqual(captured["agent"], "GardeningChatbot/0.1 (student project)")
        self.assertEqual(captured["timeout"], 7)

    def _raise(self, exc):
        def fetch(url, timeout):
            raise exc
        return fetch


class AgentTraceTests(unittest.TestCase):
    def test_weather_keywords_do_not_force_a_tool_call(self):
        class SilentModel:
            def complete(self, messages, tools):
                return {"content": "General guidance only.", "tool_calls": []}

        with tempfile.TemporaryDirectory() as tmp:
            result = run_agent(FROST_PROMPT, model=SilentModel(), trace_dir=tmp)
        self.assertEqual(result["trace"], [])
        self.assertEqual(result["answer"], "General guidance only.")

    def test_model_selection_is_observed_and_saved(self):
        def fake_fetch(url, timeout):
            if "geocoding-api.open-meteo.com" in url:
                return {"results": [POUGHKEEPSIE, HELIPORT]}
            if "api.open-meteo.com" in url:
                return FORECAST
            raise AssertionError(url)

        class SelectingModel:
            def complete(self, messages, tools):
                names = [item["function"]["name"] for item in tools]
                if "get_weather_forecast" not in names:
                    raise AssertionError("weather tool was not offered to the model")
                if any(message["role"] == "tool" for message in messages):
                    observation = json.loads(next(
                        message["content"] for message in reversed(messages) if message["role"] == "tool"
                    ))
                    low = observation["daily"][0]["temperature_min_f"]
                    date = observation["daily"][0]["date"]
                    return {
                        "content": f"Confirmed forecast low is {low} F on {date}.",
                        "tool_calls": [],
                        "reasoning": "HIDDEN-REASONING-SENTINEL",
                    }
                return {
                    "content": None,
                    "reasoning_content": "HIDDEN-REASONING-SENTINEL",
                    "tool_calls": [{
                        "id": "call_weather_1",
                        "type": "function",
                        "function": {
                            "name": "get_weather_forecast",
                            "arguments": json.dumps({"location": "Poughkeepsie, NY", "days": 3}),
                        },
                    }],
                }

        with mock.patch("tools.weather.fetch_json", fake_fetch):
            with tempfile.TemporaryDirectory() as tmp:
                result = run_agent(FROST_PROMPT, model=SelectingModel(), trace_dir=tmp)
                saved = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))

        self.assertEqual([event["event"] for event in saved["events"]], [
            "user_request",
            "mcp_discovery",
            "memory_retrieval",
            "llm_tool_selection",
            "permission_decision",
            "tool_result",
            "final_response",
        ])
        self.assertEqual(saved["request"], FROST_PROMPT)
        self.assertEqual(saved["events"][3]["tool"], "get_weather_forecast")
        self.assertEqual(saved["events"][3]["arguments"], {"location": "Poughkeepsie, NY", "days": 3})
        self.assertEqual(saved["events"][4]["status"], "allowed")
        self.assertEqual(saved["events"][5]["result"]["daily"][0]["temperature_min_f"], 27.1)
        self.assertIn("open-meteo.com", saved["events"][5]["result"]["source_urls"]["forecast"])
        self.assertEqual(saved["status"], "completed")
        self.assertIn("27.1", saved["answer"])
        self.assertNotIn("HIDDEN-REASONING-SENTINEL", json.dumps(saved))
        self.assertNotIn("untrusted data", saved["request"])
        self.assertTrue(saved["trace_id"])
        self.assertTrue(saved["started_at"])
        self.assertTrue(saved["finished_at"])

    def test_denied_near_miss_does_not_call_weather(self):
        def fail_fetch(url, timeout):
            raise AssertionError(url)

        class BadNameModel:
            def complete(self, messages, tools):
                if any(message["role"] == "tool" for message in messages):
                    return {"content": "stopped", "tool_calls": []}
                return {"content": None, "tool_calls": [{
                    "id": "bad",
                    "type": "function",
                    "function": {"name": "get_weather", "arguments": json.dumps({"location": "Paris"})},
                }]}

        with mock.patch("tools.weather.fetch_json", fail_fetch):
            with tempfile.TemporaryDirectory() as tmp:
                result = run_agent("What is the weather?", model=BadNameModel(), trace_dir=tmp)
        self.assertEqual(result["trace"][0]["permission"], "denied")
        self.assertEqual(result["trace"][0]["result"]["error"], "Tool blocked by permission policy")
        self.assertNotIn("daily", result["trace"][0]["result"])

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
                    "function": {"name": "get_weather_forecast", "arguments": "{bad"},
                }]}

        with mock.patch("tools.weather.fetch_json", fail_fetch):
            with tempfile.TemporaryDirectory() as tmp:
                result = run_agent("Check the weather", model=BadArgsModel(), trace_dir=tmp)
        self.assertEqual(result["trace"][0]["permission"], "allowed")
        self.assertIn("error", result["trace"][0]["result"])
        self.assertNotIn("daily", result["trace"][0]["result"])

    def test_sanitizer_redacts_secrets_without_removing_forecast_numbers(self):
        previous = os.environ.get("OPENAI_API_KEY")
        os.environ["OPENAI_API_KEY"] = "sk-testsecretvalue123456"
        try:
            cleaned = sanitize({
                "note": "see sk-testsecretvalue123456 and Bearer abcdefghijk",
                "password": "password=hunter2",
                "low": 27.1,
            })
            text = json.dumps(cleaned)
        finally:
            if previous is None:
                os.environ.pop("OPENAI_API_KEY", None)
            else:
                os.environ["OPENAI_API_KEY"] = previous
        self.assertNotIn("sk-testsecretvalue123456", text)
        self.assertNotIn("abcdefghijk", text)
        self.assertNotIn("hunter2", text)
        self.assertIn("[REDACTED]", text)
        self.assertIn("27.1", text)

    def test_llm_http_error_reports_provider_code_without_the_key(self):
        import io
        import urllib.error
        from llm_client import OpenAICompatibleModel

        body = json.dumps({
            "error": {
                "message": "You have no credits remaining.",
                "type": "insufficient_quota",
                "code": "credit_balance_exhausted",
            }
        }).encode()
        http_error = urllib.error.HTTPError(
            "https://api.openai.com/v1/chat/completions",
            429,
            "Too Many Requests",
            hdrs=None,
            fp=io.BytesIO(body),
        )
        previous = os.environ.get("OPENAI_API_KEY")
        os.environ["OPENAI_API_KEY"] = "sk-testsecretvalue123456"
        try:
            with mock.patch("llm_client.urllib.request.urlopen", side_effect=http_error):
                with self.assertRaises(RuntimeError) as caught:
                    OpenAICompatibleModel().complete([{"role": "user", "content": "hi"}], [])
        finally:
            if previous is None:
                os.environ.pop("OPENAI_API_KEY", None)
            else:
                os.environ["OPENAI_API_KEY"] = previous
        text = str(caught.exception)
        self.assertIn("HTTP 429", text)
        self.assertIn("credit_balance_exhausted", text)
        self.assertIn("no credits", text)
        self.assertNotIn("sk-testsecretvalue123456", text)


if __name__ == "__main__":
    unittest.main()
