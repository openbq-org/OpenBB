"""EIA International coal and coke trade and reserves model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesData, IesQueryParams, extract_ies


class EiaInternationalCoalTradeQueryParams(IesQueryParams):
    """International coal and coke imports and exports by coal rank, and recoverable coal reserves.

    Source: https://www.eia.gov/international/data/ (coal-trade_annual.csv)
    """

    __json_schema_extra__ = {
        **IesQueryParams.__json_schema_extra__,
        "product": {
            "multiple_items_allowed": True,
            "choices": [
                "anthracite",
                "bituminous",
                "coal",
                "lignite",
                "metallurgical_coal",
                "metallurgical_coke",
                "subbituminous",
            ],
        },
        "activity": {
            "multiple_items_allowed": True,
            "choices": [
                "exports",
                "imports",
                "reserves",
            ],
        },
        "unit": {
            "multiple_items_allowed": True,
            "choices": [
                "mmst",
                "mmtoe",
                "mst",
                "mt",
                "qbtu",
                "tj",
            ],
        },
    }

    product: str | None = Field(
        default=None,
        description="Product filter. Accepts a comma-separated list.",
    )
    activity: str | None = Field(
        default=None,
        description="Activity filter. Accepts a comma-separated list.",
    )
    unit: str | None = Field(
        default=None,
        description="Unit filter. Accepts a comma-separated list. Units: mmst (million short tons); mmtoe (million metric tons of oil equivalent); mst (thousand short tons); mt (1000 metric tons); qbtu (quadrillion Btu); tj (terajoules).",
    )


class EiaInternationalCoalTradeData(IesData):
    """Coal and coke trade and reserves value from EIA's International Energy Statistics."""


class EiaInternationalCoalTradeFetcher(
    Fetcher[EiaInternationalCoalTradeQueryParams, list[EiaInternationalCoalTradeData]]
):
    """Coal and coke trade and reserves fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EiaInternationalCoalTradeQueryParams:
        """Transform the query parameters."""
        return EiaInternationalCoalTradeQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalCoalTradeQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies("coal-trade_annual", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalCoalTradeQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalCoalTradeData]:
        """Transform the data."""
        return [EiaInternationalCoalTradeData.model_validate(d) for d in data]
