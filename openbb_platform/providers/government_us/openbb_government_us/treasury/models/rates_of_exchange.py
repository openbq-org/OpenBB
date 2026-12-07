"""Treasury Reporting Rates of Exchange Model."""

from datetime import date as dateType
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.utils.descriptions import (
    DATA_DESCRIPTIONS,
    QUERY_DESCRIPTIONS,
)
from pydantic import Field

ENDPOINT = "v1/accounting/od/rates_of_exchange"

FIELD_MAP = {
    "record_date": "date",
    "country": "country",
    "currency": "currency",
    "country_currency_desc": "country_currency",
    "exchange_rate": "exchange_rate",
    "effective_date": "effective_date",
}


class RatesOfExchangeQueryParams(QueryParams):
    """Treasury Reporting Rates of Exchange Query Parameters.

    Source: https://fiscaldata.treasury.gov/datasets/treasury-reporting-rates-exchange/treasury-reporting-rates-of-exchange
    """

    start_date: dateType | None = Field(
        default=None,
        description=QUERY_DESCRIPTIONS.get("start_date", "")
        + " The series begins 2001-03-31. Rates are published quarterly, so a"
        + " range narrower than a quarter may return no rows. When None,"
        + " defaults to the trailing 365 days rather than the full history; set"
        + " it explicitly to reach further back.",
    )
    end_date: dateType | None = Field(
        default=None,
        description=QUERY_DESCRIPTIONS.get("end_date", ""),
    )
    country: str | None = Field(
        default=None,
        description="Filter by country, matching the Treasury spelling exactly,"
        + " e.g. 'Canada' or 'United Kingdom'. Case-sensitive.",
    )
    currency: str | None = Field(
        default=None,
        description="Filter by currency, matching the Treasury spelling exactly,"
        + " e.g. 'Dollar' or 'Euro Zone-Euro'. Case-sensitive.",
    )


class RatesOfExchangeData(Data):
    """Treasury Reporting Rates of Exchange Data.

    The U.S. Treasury's official foreign-currency-to-USD exchange rates, which
    federal agencies are required to use when converting foreign-currency
    balances into dollars for reporting. One row per country-currency per
    reporting quarter. The rate is expressed as units of the foreign currency
    per one U.S. dollar.
    """

    date: dateType = Field(
        description=DATA_DESCRIPTIONS.get("date", "")
        + " The end date of the reporting quarter.",
        json_schema_extra={"x-widget_config": {"pinned": "left"}},
    )
    country: str = Field(
        description="Country the currency belongs to.",
    )
    currency: str = Field(
        description="Name of the foreign currency.",
    )
    country_currency: str = Field(
        description="Combined country-currency label, as published,"
        + " e.g. 'Canada-Dollar'.",
    )
    exchange_rate: float = Field(
        description="Units of the foreign currency per one U.S. dollar.",
    )
    effective_date: dateType = Field(
        description="Date the exchange rate takes effect. Usually the reporting"
        + " quarter-end, but differs when a rate is amended mid-quarter.",
    )


class RatesOfExchangeFetcher(
    Fetcher[
        RatesOfExchangeQueryParams,
        list[RatesOfExchangeData],
    ]
):
    """Fetch the Treasury Reporting Rates of Exchange from the FiscalData API."""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> RatesOfExchangeQueryParams:
        """Transform the query params."""
        return RatesOfExchangeQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: RatesOfExchangeQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Extract the data from the FiscalData API."""
        from openbb_government_us.treasury.utils.fiscal_data import (
            build_filters,
            default_start_date,
            get_fiscal_data,
        )

        start_date = default_start_date(query.start_date, query.end_date, 365)
        filters = build_filters(
            [
                ("record_date", "gte", start_date),
                ("record_date", "lte", query.end_date),
                ("country", "eq", query.country),
                ("currency", "eq", query.currency),
            ]
        )

        return await get_fiscal_data(ENDPOINT, filters=filters, sort="record_date")

    @staticmethod
    def transform_data(
        query: RatesOfExchangeQueryParams, data: list[dict], **kwargs: Any
    ) -> list[RatesOfExchangeData]:
        """Transform the data, newest reporting quarter first.

        Within a quarter the rows are ordered by country so the series reads
        predictably when many currencies share a record date.
        """
        rows = [
            RatesOfExchangeData.model_validate(
                {
                    target: row[source]
                    for source, target in FIELD_MAP.items()
                    if source in row
                }
            )
            for row in data
        ]
        rows.sort(key=lambda row: row.country)
        rows.sort(key=lambda row: row.date, reverse=True)
        return rows
