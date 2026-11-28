"""EIA International coal and coke production and consumption model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesData, IesQueryParams, extract_ies


class EiaInternationalCoalProductionQueryParams(IesQueryParams):
    """International coal and coke production and consumption, by coal rank.

    Source: https://www.eia.gov/international/data/ (coal-prod_annual.csv)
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
                "consumption",
                "production",
            ],
        },
        "unit": {
            "multiple_items_allowed": True,
            "choices": [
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
        description="Unit filter. Accepts a comma-separated list. Units: mmtoe (million metric tons of oil equivalent); mst (thousand short tons); mt (1000 metric tons); qbtu (quadrillion Btu); tj (terajoules).",
    )


class EiaInternationalCoalProductionData(IesData):
    """Coal and coke production and consumption value from EIA's International Energy Statistics."""


class EiaInternationalCoalProductionFetcher(
    Fetcher[
        EiaInternationalCoalProductionQueryParams,
        list[EiaInternationalCoalProductionData],
    ]
):
    """Coal and coke production and consumption fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(
        params: dict[str, Any],
    ) -> EiaInternationalCoalProductionQueryParams:
        """Transform the query parameters."""
        return EiaInternationalCoalProductionQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalCoalProductionQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies("coal-prod_annual", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalCoalProductionQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalCoalProductionData]:
        """Transform the data."""
        return [EiaInternationalCoalProductionData.model_validate(d) for d in data]
