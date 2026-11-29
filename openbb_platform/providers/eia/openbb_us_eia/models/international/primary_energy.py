"""EIA International primary energy model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesData, IesQueryParams, extract_ies


class EiaInternationalPrimaryEnergyQueryParams(IesQueryParams):
    """International primary energy production and consumption, total and by source.

    Source: https://www.eia.gov/international/data/ (primaryenergy_annual.csv)
    """

    __json_schema_extra__ = {
        **IesQueryParams.__json_schema_extra__,
        "product": {
            "multiple_items_allowed": True,
            "choices": [
                "coal",
                "natural_gas",
                "nuclear",
                "nuclear_renewables_and_other",
                "petroleum_and_other_liquids",
                "primary_energy",
                "renewables_and_other",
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
        description="Unit filter. Accepts a comma-separated list. Units: mmtoe (million metric tons of oil equivalent); qbtu (quadrillion Btu); tj (terajoules).",
    )


class EiaInternationalPrimaryEnergyData(IesData):
    """Primary energy value from EIA's International Energy Statistics."""


class EiaInternationalPrimaryEnergyFetcher(
    Fetcher[
        EiaInternationalPrimaryEnergyQueryParams,
        list[EiaInternationalPrimaryEnergyData],
    ]
):
    """Primary energy fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(
        params: dict[str, Any],
    ) -> EiaInternationalPrimaryEnergyQueryParams:
        """Transform the query parameters."""
        return EiaInternationalPrimaryEnergyQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalPrimaryEnergyQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies("primaryenergy_annual", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalPrimaryEnergyQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalPrimaryEnergyData]:
        """Transform the data."""
        return [EiaInternationalPrimaryEnergyData.model_validate(d) for d in data]
