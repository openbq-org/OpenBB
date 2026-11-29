"""EIA International electricity model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesData, IesQueryParams, extract_ies


class EiaInternationalElectricityQueryParams(IesQueryParams):
    """International electricity generation and capacity by source, and electricity consumption, trade, and distribution losses.

    Source: https://www.eia.gov/international/data/ (electricity_annual.csv)
    """

    __json_schema_extra__ = {
        **IesQueryParams.__json_schema_extra__,
        "product": {
            "multiple_items_allowed": True,
            "choices": [
                "biomass_and_waste",
                "coal",
                "electricity",
                "fossil_fuels",
                "geothermal",
                "hydroelectric_pumped_storage",
                "hydroelectricity",
                "natural_gas",
                "non_hydroelectric_renewables",
                "nuclear",
                "oil",
                "other_gases",
                "renewables",
                "solar",
                "solar_tide_wave_fuel_cell",
                "tide_and_wave",
                "wind",
            ],
        },
        "activity": {
            "multiple_items_allowed": True,
            "choices": [
                "capacity",
                "consumption",
                "distribution_losses",
                "exports",
                "generation",
                "imports",
            ],
        },
        "unit": {
            "multiple_items_allowed": True,
            "choices": [
                "bkwh",
                "mmkw",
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
        description="Unit filter. Accepts a comma-separated list. Units: bkwh (billion kilowatthours); mmkw (million kilowatts); mmtoe (million metric tons of oil equivalent); qbtu (quadrillion Btu); tj (terajoules).",
    )


class EiaInternationalElectricityData(IesData):
    """Electricity value from EIA's International Energy Statistics."""


class EiaInternationalElectricityFetcher(
    Fetcher[
        EiaInternationalElectricityQueryParams, list[EiaInternationalElectricityData]
    ]
):
    """Electricity fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(
        params: dict[str, Any],
    ) -> EiaInternationalElectricityQueryParams:
        """Transform the query parameters."""
        return EiaInternationalElectricityQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalElectricityQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies("electricity_annual", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalElectricityQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalElectricityData]:
        """Transform the data."""
        return [EiaInternationalElectricityData.model_validate(d) for d in data]
