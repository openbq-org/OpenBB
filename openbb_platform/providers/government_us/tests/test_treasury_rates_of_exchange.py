"""Tests for the Treasury Reporting Rates of Exchange model.

These run fully offline: the FiscalData client is patched, so no network
access or API key is required.
"""

import asyncio
from datetime import date, timedelta

from openbb_government_us.treasury.models import rates_of_exchange

Fetcher = rates_of_exchange.RatesOfExchangeFetcher
Data = rates_of_exchange.RatesOfExchangeData


def _capture_fetch(monkeypatch, rows):
    """Patch get_fiscal_data to record its arguments and return canned rows."""
    captured: dict = {}

    async def _fake(endpoint, filters=None, sort=None, **kwargs):
        captured["endpoint"] = endpoint
        captured["filters"] = filters
        captured["sort"] = sort
        return rows

    monkeypatch.setattr(
        "openbb_government_us.treasury.utils.fiscal_data.get_fiscal_data", _fake
    )
    return captured


class TestRatesOfExchange:
    """Tests for the RatesOfExchange fetcher."""

    def test_transform_query_defaults(self):
        """Default query has no bounds or filters."""
        query = Fetcher.transform_query({})
        assert query.start_date is None
        assert query.end_date is None
        assert query.country is None
        assert query.currency is None

    def test_transform_query_coerces_dates_and_keeps_filters(self):
        """ISO date strings coerce to dates; country/currency pass through."""
        query = Fetcher.transform_query(
            {
                "start_date": "2020-01-01",
                "end_date": "2024-12-31",
                "country": "Canada",
                "currency": "Dollar",
            }
        )
        assert query.start_date == date(2020, 1, 1)
        assert query.end_date == date(2024, 12, 31)
        assert query.country == "Canada"
        assert query.currency == "Dollar"

    def test_extract_data_builds_all_filters(self, monkeypatch):
        """Date bounds and country/currency become eq/gte/lte filters."""
        captured = _capture_fetch(monkeypatch, [{"record_date": "2024-12-31"}])
        query = Fetcher.transform_query(
            {
                "start_date": "2020-01-01",
                "end_date": "2024-12-31",
                "country": "Canada",
                "currency": "Dollar",
            }
        )
        rows = asyncio.run(Fetcher.aextract_data(query, None))
        assert rows == [{"record_date": "2024-12-31"}]
        assert captured["endpoint"] == "v1/accounting/od/rates_of_exchange"
        assert captured["filters"] == (
            "record_date:gte:2020-01-01,record_date:lte:2024-12-31,"
            "country:eq:Canada,currency:eq:Dollar"
        )
        assert captured["sort"] == "record_date"

    def test_extract_data_omits_absent_filters(self, monkeypatch):
        """Unset country/currency drop out of the filter string."""
        captured = _capture_fetch(monkeypatch, [{"record_date": "2024-12-31"}])
        query = Fetcher.transform_query(
            {"start_date": "2020-01-01", "end_date": "2024-12-31"}
        )
        asyncio.run(Fetcher.aextract_data(query, None))
        assert captured["filters"] == (
            "record_date:gte:2020-01-01,record_date:lte:2024-12-31"
        )

    def test_extract_data_defaults_to_trailing_window(self, monkeypatch):
        """No start date defaults to a bounded trailing-365-day record filter."""
        captured = _capture_fetch(monkeypatch, [{"record_date": "2024-12-31"}])
        query = Fetcher.transform_query({})
        asyncio.run(Fetcher.aextract_data(query, None))
        expected = date.today() - timedelta(days=365)
        assert captured["filters"] == f"record_date:gte:{expected}"

    def test_transform_data_whitelists_and_parses(self):
        """Only model fields survive; the string rate parses to a float."""
        rows = [
            {
                "record_date": "2024-12-31",
                "country": "Canada",
                "currency": "Dollar",
                "country_currency_desc": "Canada-Dollar",
                "exchange_rate": "1.437",
                "effective_date": "2024-12-31",
                "src_line_nbr": "33",
                "record_fiscal_year": "2025",
                "record_calendar_quarter": "4",
            }
        ]
        query = Fetcher.transform_query({})
        result = Fetcher.transform_data(query, rows)
        assert result[0].date == date(2024, 12, 31)
        assert result[0].country == "Canada"
        assert result[0].currency == "Dollar"
        assert result[0].country_currency == "Canada-Dollar"
        assert result[0].exchange_rate == 1.437
        assert result[0].effective_date == date(2024, 12, 31)
        dumped = result[0].model_dump()
        assert "src_line_nbr" not in dumped
        assert "record_fiscal_year" not in dumped
        assert "record_calendar_quarter" not in dumped

    def test_transform_data_sorts_newest_date_then_country(self):
        """Newest reporting quarter leads; countries sort ascending within it."""
        rows = [
            {
                "record_date": "2023-12-31",
                "country": "Brazil",
                "currency": "Real",
                "country_currency_desc": "Brazil-Real",
                "exchange_rate": "4.841",
                "effective_date": "2023-12-31",
            },
            {
                "record_date": "2024-12-31",
                "country": "Mexico",
                "currency": "Peso",
                "country_currency_desc": "Mexico-Peso",
                "exchange_rate": "20.82",
                "effective_date": "2024-12-31",
            },
            {
                "record_date": "2024-12-31",
                "country": "Canada",
                "currency": "Dollar",
                "country_currency_desc": "Canada-Dollar",
                "exchange_rate": "1.437",
                "effective_date": "2024-12-31",
            },
        ]
        query = Fetcher.transform_query({})
        result = Fetcher.transform_data(query, rows)
        assert [(str(r.date), r.country) for r in result] == [
            ("2024-12-31", "Canada"),
            ("2024-12-31", "Mexico"),
            ("2023-12-31", "Brazil"),
        ]

    def test_date_leads_the_columns(self):
        """The reporting date is the first, pinned column."""
        fields = list(Data.model_fields)
        assert fields[0] == "date"
        assert Data.model_fields["date"].json_schema_extra == {
            "x-widget_config": {"pinned": "left"}
        }
