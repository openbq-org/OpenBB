import asyncio
import traceback
from datetime import UTC, datetime, timedelta, timezone

import pytest
from aiohttp import ClientConnectionError, web
from aiohttp.test_utils import TestServer
from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.query_executor import QueryExecutor
from openbb_core.provider.standard_models import world_news as world_news_model
from openbb_core.provider.utils import helpers
from openbb_core.provider.utils.errors import EmptyDataError, UnauthorizedError
from pydantic import SecretStr

from openbb_serpapi import _client
from openbb_serpapi.models import world_news
from openbb_serpapi.models.equity_search import SerpApiEquitySearchData
from openbb_serpapi.models.world_news import SerpApiWorldNewsData

SENTINEL = "SENTINEL_SERP_KEY_99"
CREDS = {"serpapi_api_key": SecretStr(SENTINEL)}


@pytest.fixture
def execute(monkeypatch):
    def run(model, params, payload=None, status=200, *, requests=None):
        if requests is None:
            requests = []

        async def fetch():
            async def respond(request):
                requests.append(dict(request.query))
                if status == 302:
                    raise web.HTTPFound(
                        request.url.with_path("/redirected", keep_query=True)
                    )
                body = payload
                if status in (401, 403):
                    body = {"error": f"Rejected {request.url}"}
                return web.json_response(body, status=status)

            app = web.Application()
            app.router.add_get("/search.json", respond)
            async with TestServer(app) as server:
                monkeypatch.setattr(
                    _client, "SEARCH_URL", str(server.make_url("/search.json"))
                )
                results = await QueryExecutor().execute("serpapi", model, params, CREDS)
            return results, requests

        return asyncio.run(fetch())

    return run


def test_world_news_flattens_and_filters_before_limiting(execute):
    highlighted = {
        "title": "Regional climate summit opens",
        "link": "https://example.com/summit",
        "source": {"name": "Example Wire"},
        "snippet": "Delegates arrived this morning.",
        "iso_date": "2026-12-28T13:30:00Z",
    }
    payload = {
        "news_results": [
            {
                "title": "Earlier story",
                "link": "https://example.com/earlier",
                "iso_date": "2026-12-27T23:59:59Z",
            },
            {
                "highlight": highlighted,
                "stories": [
                    highlighted,
                    {
                        "title": "Without publication date",
                        "link": "https://example.com/undated",
                    },
                    {
                        "title": "Negotiations continue",
                        "link": "https://example.com/talks",
                        "source": "Example Post",
                        "date": "12/29/2026, 8:30 AM, +0700 +07",
                    },
                ],
            },
            {
                "title": "Later story",
                "link": "https://example.com/later",
                "iso_date": "2026-12-30T00:00:00Z",
            },
        ]
    }
    params = {"start_date": "2026-12-28", "end_date": "2026-12-29", "source": "test"}
    results, requests = execute("WorldNews", {**params, "limit": 2}, payload)
    assert len(requests) == 1
    request = requests[0]
    assert request["engine"] == "google_news"
    assert request["topic_token"] and request["api_key"] == SENTINEL
    assert {"source", "start_date", "end_date", "limit"}.isdisjoint(request)
    assert all(isinstance(result, SerpApiWorldNewsData) for result in results)
    assert [
        (row.title, row.date, row.source, row.url, row.excerpt) for row in results
    ] == [
        (
            highlighted["title"],
            datetime(2026, 12, 28, 13, 30, tzinfo=UTC),
            "Example Wire",
            highlighted["link"],
            "Delegates arrived this morning.",
        ),
        (
            "Negotiations continue",
            datetime(2026, 12, 29, 1, 30, tzinfo=UTC),
            "Example Post",
            "https://example.com/talks",
            None,
        ),
    ]
    limited, _ = execute("WorldNews", {**params, "limit": 1}, payload)
    date_filtered, _ = execute("WorldNews", params, payload)
    assert limited == results[:1]
    assert date_filtered == results


def test_world_news_default_window_spans_pst_to_utc_midnight(execute, monkeypatch):
    pst = timezone(timedelta(hours=-8))
    now = datetime(2026, 12, 28, 17, 30, tzinfo=pst)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

    monkeypatch.setattr(world_news_model, "datetime", FixedDateTime)
    monkeypatch.setattr(world_news, "datetime", FixedDateTime)
    results, _ = execute(
        "WorldNews",
        {},
        {
            "news_results": [
                {
                    "title": "Fresh headline",
                    "link": "https://example.com/fresh",
                    "date": "12/28/2026, 5:00 PM, -0800 PST",
                }
            ]
        },
    )
    assert [(row.title, row.date) for row in results] == [
        ("Fresh headline", datetime(2026, 12, 29, 1, tzinfo=UTC))
    ]


def test_equity_search_decodes_grouped_quotes_and_preserves_exchanges(execute):
    payload = {
        "summary": {
            "stock": "EXM",
            "exchange": "NYSE",
            "title": "Example Inc",
            "extracted_price": 8.5,
            "currency": "USD",
        },
        "markets": {
            "us": [{"stock": "EXM:NYSE", "price": 9.0}],
            "asia": [{"stock": "EXM:ASX", "price": 6.75, "currency": "AUD"}],
        },
        "futures_chain": [
            {"stock": "EXM:CME", "name": "Example Futures", "price": 7.5}
        ],
        "discover_more": [
            {
                "items": [
                    {"stock": "EXM:LON", "extracted_price": 6.5, "currency": "GBP"},
                    {"stock": "EXMA:NYSE", "price": 4.5},
                ]
            }
        ],
    }
    results, requests = execute(
        "EquitySearch", {"query": " exm ", "is_symbol": True, "source": "test"}, payload
    )
    assert requests == [{"engine": "google_finance", "q": "EXM", "api_key": SENTINEL}]
    assert all(isinstance(result, SerpApiEquitySearchData) for result in results)
    assert [
        (row.symbol, row.exchange, row.name, row.price, row.currency) for row in results
    ] == [
        ("EXM", "NYSE", "Example Inc", 8.5, "USD"),
        ("EXM", "ASX", None, 6.75, "AUD"),
        ("EXM", "CME", "Example Futures", 7.5, None),
        ("EXM", "LON", None, 6.5, "GBP"),
    ]
    assert results[0].url == "https://www.google.com/finance/quote/EXM:NYSE"
    qualified, requests = execute(
        "EquitySearch", {"query": "Exm:lon", "is_symbol": True}, payload
    )
    assert qualified == results[-1:]
    assert requests[0]["q"] == "EXM:LON"
    named, requests = execute("EquitySearch", {"query": "Example"}, payload)
    assert [row.exchange for row in named] == ["NYSE", "CME"]
    assert requests[0]["q"] == "Example"


@pytest.mark.parametrize(
    "model,params",
    [("WorldNews", {"limit": 2}), ("EquitySearch", {"query": "EXM"})],
)
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "search_metadata": {"status": "Success"},
            "error": "Google hasn't returned any results for this query.",
        },
        {
            "search_metadata": {"status": "Success"},
            "search_information": {"organic_results_state": "Fully empty"},
            "error": "No matches.",
        },
    ],
)
def test_http_200_empty_results(execute, model, params, payload):
    with pytest.raises(EmptyDataError):
        execute(model, params, payload)


def test_corrected_spelling_results_are_not_discarded(execute):
    results, _ = execute(
        "EquitySearch",
        {"query": "EXM", "is_symbol": True},
        {
            "search_metadata": {"status": "Success"},
            "search_information": {
                "organic_results_state": "Empty showing fixed spelling results"
            },
            "error": "Google hasn't returned any results for this query.",
            "summary": {"stock": "EXM:NYSE"},
        },
    )
    assert [(row.symbol, row.exchange) for row in results] == [("EXM", "NYSE")]


def test_equity_search_with_no_matching_quotes_is_empty(execute):
    with pytest.raises(EmptyDataError):
        execute(
            "EquitySearch",
            {"query": "EXM", "is_symbol": True},
            {"summary": {"stock": "EXMA:NYSE"}},
        )


@pytest.mark.parametrize(
    "model,params", [("WorldNews", {"limit": 0}), ("EquitySearch", {"query": "  "})]
)
def test_empty_requests_do_not_call_upstream(execute, model, params):
    requests = []
    with pytest.raises(EmptyDataError):
        execute(model, params, requests=requests)
    assert not requests


def assert_redacted(exc, caplog):
    assert exc.value.__cause__ is None
    assert exc.value.__context__ is None
    assert SENTINEL not in "".join(traceback.format_exception(exc.value))
    assert SENTINEL not in caplog.text


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_http_credentials_drop_request_details(execute, caplog, status):
    with pytest.raises(
        UnauthorizedError, match=rf"^SerpApi returned HTTP {status}\.$"
    ) as exc:
        execute("WorldNews", {"limit": 2}, status=status)
    assert_redacted(exc, caplog)


def test_redirects_do_not_forward_the_key(execute, caplog):
    with pytest.raises(OpenBBError, match=r"^SerpApi returned HTTP 302\.$") as exc:
        execute("WorldNews", {"limit": 2}, status=302)
    assert_redacted(exc, caplog)


@pytest.mark.parametrize(
    "error_type,error",
    [
        (UnauthorizedError, "Invalid API key"),
        (OpenBBError, "Search quota exceeded"),
    ],
)
def test_http_200_search_error_is_redacted(execute, caplog, error_type, error):
    with pytest.raises(
        error_type, match=rf"^SerpApi search failed: {error}: \[redacted\]$"
    ) as exc:
        execute(
            "EquitySearch",
            {"query": "EXM"},
            {"search_metadata": {"status": "Error"}, "error": f"{error}: {SENTINEL}"},
        )
    assert type(exc.value) is error_type
    assert_redacted(exc, caplog)


def test_network_error_drops_underlying_exception(monkeypatch, caplog):
    async def fail(_session, _method, url, *, params, **_kwargs):
        assert params["api_key"] == SENTINEL
        raise ClientConnectionError(f"Could not reach {url}: {SENTINEL}")

    monkeypatch.setattr(helpers.ClientSession, "request", fail)
    with pytest.raises(OpenBBError, match=r"^SerpApi request failed\.$") as exc:
        asyncio.run(
            QueryExecutor().execute("serpapi", "EquitySearch", {"query": "EXM"}, CREDS)
        )
    assert_redacted(exc, caplog)
