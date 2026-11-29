"""Small JSON GET helper for keyless climate sources.

Failures raise SourceServiceError. This module does not fill in a response body.
"""
import json
import urllib.error
import urllib.request

USER_AGENT = "GardeningChatbot/0.1 (student project)"


class SourceServiceError(Exception):
    """A source request failed. The message is safe to show and contains no substituted data."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def fetch_json(url: str, timeout: float) -> dict:
    """GET a JSON object. HTTP 404 is not_found. Other failures do not invent a body."""
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except TimeoutError as exc:
        raise SourceServiceError("timeout", "Climate data source request timed out.") from exc
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise SourceServiceError("not_found", "Climate data source has no record for this request.") from exc
        raise SourceServiceError("http_error", f"Climate data source returned HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        if _is_timeout(exc.reason):
            raise SourceServiceError("timeout", "Climate data source request timed out.") from exc
        raise SourceServiceError("network_error", "Climate data source could not be reached.") from exc

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceServiceError(
            "invalid_response",
            "Climate data source returned data that was not valid JSON.",
        ) from exc
    if not isinstance(payload, dict):
        raise SourceServiceError("invalid_response", "Climate data source returned an unexpected payload.")
    return payload


def _is_timeout(reason: object) -> bool:
    if isinstance(reason, TimeoutError):
        return True
    return "timed out" in str(reason).lower()
