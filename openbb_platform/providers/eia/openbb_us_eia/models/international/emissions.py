"""EIA International carbon dioxide emissions model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesData, IesQueryParams, extract_ies


class EiaInternationalEmissionsQueryParams(IesQueryParams):
    """International energy-related carbon dioxide emissions, total and by fuel.

    Source: https://www.eia.gov/international/data/ (emissions_annual.csv)
    """

    __json_schema_extra__ = {
        **IesQueryParams.__json_schema_extra__,
        "product": {
            "multiple_items_allowed": True,
            "choices": [
                "co2_emissions",
                "coal_and_coke",
                "consumed_natural_gas",
                "petroleum_and_other_liquids",
            ],
        },
    }

    product: str | None = Field(
        default=None,
        description="Product filter. Accepts a comma-separated list.",
    )


class EiaInternationalEmissionsData(IesData):
    """Carbon dioxide emissions value from EIA's International Energy Statistics."""


class EiaInternationalEmissionsFetcher(
    Fetcher[EiaInternationalEmissionsQueryParams, list[EiaInternationalEmissionsData]]
):
    """Carbon dioxide emissions fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EiaInternationalEmissionsQueryParams:
        """Transform the query parameters."""
        return EiaInternationalEmissionsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalEmissionsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies("emissions_annual", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalEmissionsQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalEmissionsData]:
        """Transform the data."""
        return [EiaInternationalEmissionsData.model_validate(d) for d in data]
