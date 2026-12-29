"""Transport for SerpApi searches."""

import re
from typing import Any
from urllib.parse import quote, quote_plus

from aiohttp import ClientError, ClientResponse, ClientSession, ContentTypeError
from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.utils.errors import UnauthorizedError
from openbb_core.provider.utils.helpers import amake_request

SEARCH_URL = "https://serpapi.com/search.json"
_INVALID_KEY = re.compile(
    r"\b(?:invalid|bad|incorrect|expired|missing|unauthorized)\s+(?:api\s+)?key\b"
    r"|\b(?:api\s+)?key\s+is\s+(?:invalid|incorrect|expired|missing)\b",
    re.IGNORECASE,
)


async def search(
    engine: str,
    params: dict[str, str],
    credentials: dict[str, str] | None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Return the search payload without propagating sensitive transport details."""
    key = (credentials or {}).get("serpapi_api_key")
    if not key:
        raise OpenBBError("Missing credential 'serpapi_api_key'.")

    kwargs.update(
        params={**params, "engine": engine, "api_key": key},
        allow_redirects=False,
        raise_for_status=False,
        response_callback=_read_response,
    )
    try:
        data = await amake_request(SEARCH_URL, **kwargs)
    except (ContentTypeError, ValueError):
        error = "SerpApi returned an invalid JSON response."
    except (ClientError, TimeoutError):
        error = "SerpApi request failed."
    else:
        if isinstance(data, dict):
            return _check_payload(data, key)
        error = "SerpApi returned an invalid JSON response."

    raise OpenBBError(error) from None


async def _read_response(
    response: ClientResponse, _session: ClientSession
) -> dict | list[dict]:
    if not 200 <= response.status < 300:
        message = f"SerpApi returned HTTP {response.status}."
        if response.status in (401, 403):
            raise UnauthorizedError(message) from None
        raise OpenBBError(message) from None
    return await response.json()


def _check_payload(data: dict[str, Any], key: str) -> dict[str, Any]:
    status = (data.get("search_metadata") or {}).get("status")
    state = (data.get("search_information") or {}).get("organic_results_state")
    if error := data.get("error"):
        message = str(error)
        for secret in {key, quote(key, safe=""), quote_plus(key)}:
            message = message.replace(secret, "[redacted]")
        if _INVALID_KEY.search(message):
            raise UnauthorizedError(f"SerpApi search failed: {message}") from None
        if str(state).lower() == "fully empty":
            return {}
        if "hasn't returned any results" in message.lower():
            return data
        raise OpenBBError(f"SerpApi search failed: {message}") from None
    if status == "Error":
        raise OpenBBError("SerpApi search failed.") from None
    return data
