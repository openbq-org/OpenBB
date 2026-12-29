"""SerpApi Equity Search model."""

from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.equity_search import (
    EquitySearchData,
    EquitySearchQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_serpapi._client import search


class SerpApiEquitySearchData(EquitySearchData):
    """Google Finance quote match."""

    exchange: str | None = Field(default=None, description="Exchange code.")
    price: float | None = Field(default=None, description="Latest reported price.")
    currency: str | None = Field(default=None, description="Quote currency or symbol.")
    url: str | None = Field(default=None, description="Google Finance quote URL.")


class SerpApiEquitySearchFetcher(
    Fetcher[EquitySearchQueryParams, list[SerpApiEquitySearchData]]
):
    """Look up Google Finance instruments through SerpApi."""

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EquitySearchQueryParams:
        """Validate the standard equity search parameters."""
        return EquitySearchQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EquitySearchQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Fetch the Google Finance payload for the search term."""
        term = query.query.strip()
        if not term:
            return {}
        return await search(
            "google_finance",
            {"q": term.upper() if query.is_symbol else term},
            credentials,
            **kwargs,
        )

    @staticmethod
    def transform_data(
        query: EquitySearchQueryParams, data: dict[str, Any], **kwargs: Any
    ) -> list[SerpApiEquitySearchData]:
        """Normalize quote matches, giving the primary quote precedence."""
        term = query.query.strip().casefold()
        results: list[SerpApiEquitySearchData] = []
        seen: set[tuple[str, str | None]] = set()
        for section in ("summary", "markets", "futures_chain", "discover_more"):
            for item in _quotes(data.get(section)):
                symbol, _, suffix = item["stock"].strip().upper().partition(":")
                if not symbol:
                    continue
                exchange = (
                    suffix or (item.get("exchange") or "").strip().upper() or None
                )
                identity = (symbol, exchange)
                if identity in seen:
                    continue
                qualified = f"{symbol}:{exchange}" if exchange else symbol
                name = item.get("name") or item.get("title")
                if not _matches(term, query.is_symbol, symbol, qualified, name):
                    continue
                results.append(
                    SerpApiEquitySearchData(
                        symbol=symbol,
                        name=name,
                        exchange=exchange,
                        price=_price(item),
                        currency=item.get("currency"),
                        url=item.get("link")
                        or f"https://www.google.com/finance/quote/{quote(qualified, safe=':')}",
                    )
                )
                seen.add(identity)
        if not results:
            raise EmptyDataError()
        return results


def _quotes(section: Any) -> Iterator[dict[str, Any]]:
    if isinstance(section, list):
        for item in section:
            yield from _quotes(item)
    elif isinstance(section, dict):
        if isinstance(section.get("stock"), str):
            yield section
        else:
            for item in section.values():
                yield from _quotes(item)


def _matches(
    term: str, is_symbol: bool, symbol: str, qualified: str, name: str | None
) -> bool:
    if is_symbol or ":" in term:
        return term == (qualified if ":" in term else symbol).casefold()
    return term in symbol.casefold() or bool(name and term in name.casefold())


def _price(item: dict[str, Any]) -> float | None:
    value = item.get("extracted_price")
    if value is None:
        value = item.get("price")
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        try:
            return float(value)
        except ValueError:
            pass
    return None
