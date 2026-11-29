"""EIA International biofuels model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesData, IesQueryParams, extract_ies


class EiaInternationalBiofuelsQueryParams(IesQueryParams):
    """International biofuels, fuel ethanol, and biomass-based diesel production and consumption.

    Source: https://www.eia.gov/international/data/ (biofuels_annual.csv)
    """

    __json_schema_extra__ = {
        **IesQueryParams.__json_schema_extra__,
        "product": {
            "multiple_items_allowed": True,
            "choices": [
                "biofuels",
                "biomass_based_diesel",
                "fuel_ethanol",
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
                "mbpd",
                "mmtoe",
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
        description="Unit filter. Accepts a comma-separated list. Units: mbpd (thousand barrels per day); mmtoe (million metric tons of oil equivalent); mt (1000 metric tons); qbtu (quadrillion Btu); tj (terajoules).",
    )


class EiaInternationalBiofuelsData(IesData):
    """Biofuels value from EIA's International Energy Statistics."""


class EiaInternationalBiofuelsFetcher(
    Fetcher[EiaInternationalBiofuelsQueryParams, list[EiaInternationalBiofuelsData]]
):
    """Biofuels fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EiaInternationalBiofuelsQueryParams:
        """Transform the query parameters."""
        return EiaInternationalBiofuelsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalBiofuelsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies("biofuels_annual", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalBiofuelsQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalBiofuelsData]:
        """Transform the data."""
        return [EiaInternationalBiofuelsData.model_validate(d) for d in data]
