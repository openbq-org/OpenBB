"""FINRA Equity Short Volume Model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.short_volume import (
    ShortVolumeData,
    ShortVolumeQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError

FIELDS = [
    "tradeReportDate",
    "securitiesInformationProcessorSymbolIdentifier",
    "marketCode",
    "shortParQuantity",
    "shortExemptParQuantity",
    "totalParQuantity",
]


class FinraShortVolumeQueryParams(ShortVolumeQueryParams):
    """FINRA Equity Short Volume Query."""

    __json_schema_extra__ = {"symbol": {"multiple_items_allowed": True}}


class FinraShortVolumeData(ShortVolumeData):
    """FINRA Equity Short Volume Data."""

    __alias_dict__ = {
        "symbol": "securitiesInformationProcessorSymbolIdentifier",
        "date": "tradeReportDate",
        "market": "marketCode",
        "short_volume": "shortParQuantity",
        "short_exempt_volume": "shortExemptParQuantity",
        "total_volume": "totalParQuantity",
    }


class FinraShortVolumeFetcher(
    Fetcher[FinraShortVolumeQueryParams, list[FinraShortVolumeData]]
):
    """Transform the query, extract and transform the data from the FINRA Query API."""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> FinraShortVolumeQueryParams:
        """Transform the query."""
        return FinraShortVolumeQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: FinraShortVolumeQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return the daily short sale volume rows from the FINRA Query API.

        Raises
        ------
        EmptyDataError
            If FINRA holds no short volume for the symbols.
        """
        from openbb_finra.utils.client import query_api_session
        from openbb_finra.utils.helpers import split_symbols

        symbols = [
            "".join(character for character in symbol if character.isalnum())
            for symbol in split_symbols(query.symbol)
        ]

        async with query_api_session() as api:
            rows = await api.query(
                "otcMarket",
                "regShoDaily",
                {
                    "fields": FIELDS,
                    "domainFilters": [
                        {
                            "fieldName": "securitiesInformationProcessorSymbolIdentifier",
                            "values": symbols,
                        }
                    ],
                },
            )

        if not rows:
            raise EmptyDataError(f"FINRA holds no short volume for {query.symbol}.")

        return rows

    @staticmethod
    def transform_data(
        query: FinraShortVolumeQueryParams, data: list[dict], **kwargs: Any
    ) -> list[FinraShortVolumeData]:
        """Transform the data to the model."""
        return [
            FinraShortVolumeData.model_validate(row)
            for row in sorted(
                data,
                key=lambda row: (
                    str(row.get("securitiesInformationProcessorSymbolIdentifier")),
                    str(row.get("tradeReportDate")),
                    str(row.get("marketCode")),
                ),
            )
        ]
