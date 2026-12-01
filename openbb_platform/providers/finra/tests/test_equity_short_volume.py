"""Tests for the equity short volume model."""

import asyncio
from datetime import date

import pytest
from openbb_core.provider.utils.errors import EmptyDataError

from openbb_finra.models.equity_short_volume import (
    FinraShortVolumeData,
    FinraShortVolumeFetcher,
)


def _fetch(params):
    """Run the fetcher."""
    return asyncio.run(FinraShortVolumeFetcher.fetch_data(params, {}))


class TestShortVolume:
    """Daily short sale volume is read for every symbol in one request."""

    def test_history(self, fake_session, response):
        """Every facility row is returned in symbol, date and market order."""
        fake_session("short_volume")
        result = _fetch({"symbol": "AAPL,BRK.B"})

        assert all(isinstance(row, FinraShortVolumeData) for row in result)
        assert {row.symbol for row in result} == {"AAPL", "BRKB"}
        assert [row.date for row in result] == [
            date(2026, 1, 5),
            date(2026, 1, 6),
            date(2026, 1, 6),
            date(2026, 1, 5),
            date(2026, 1, 6),
        ]
        assert [row.market for row in result] == ["N", "B", "Q", "Q", "N"]
        assert result[0].short_volume == 85255
        assert result[0].short_exempt_volume == 0
        assert result[0].total_volume == 429021

    def test_request_shape(self, fake_session, response):
        """Class shares are sent in the dataset's punctuation-free form."""
        session = fake_session("short_volume")
        _fetch({"symbol": "AAPL,BRK.B"})

        assert session.calls[0]["json"]["domainFilters"] == [
            {
                "fieldName": "securitiesInformationProcessorSymbolIdentifier",
                "values": ["AAPL", "BRKB"],
            }
        ]

    def test_empty(self, fake_session, response):
        """An unknown symbol is empty."""
        fake_session(responder=lambda call: response(204))

        with pytest.raises(EmptyDataError, match="no short volume for ZZZZ"):
            _fetch({"symbol": "ZZZZ"})
