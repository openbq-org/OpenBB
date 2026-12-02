"""EIA International dry natural gas model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesData, IesQueryParams, extract_ies


class EiaInternationalNaturalGasQueryParams(IesQueryParams):
    """International dry natural gas production, consumption, imports, and exports.

    Source: https://www.eia.gov/international/data/ (naturalgas_annual.csv)
    """

    __json_schema_extra__ = {
        **IesQueryParams.__json_schema_extra__,
        "activity": {
            "multiple_items_allowed": True,
            "choices": [
                "consumption",
                "exports",
                "imports",
                "production",
            ],
        },
        "unit": {
            "multiple_items_allowed": True,
            "choices": [
                "bcf",
                "bcm",
                "mmtoe",
                "qbtu",
                "tj",
            ],
        },
    }

    activity: str | None = Field(
        default=None,
        description="Activity filter. Accepts a comma-separated list.",
    )
    unit: str | None = Field(
        default=None,
        description="Unit filter. Accepts a comma-separated list. Units: bcf (billion cubic feet); bcm (billion cubic meters); mmtoe (million metric tons of oil equivalent); qbtu (quadrillion Btu); tj (terajoules).",
    )


class EiaInternationalNaturalGasData(IesData):
    """Dry natural gas value from EIA's International Energy Statistics."""


class EiaInternationalNaturalGasFetcher(
    Fetcher[EiaInternationalNaturalGasQueryParams, list[EiaInternationalNaturalGasData]]
):
    """Dry natural gas fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(
        params: dict[str, Any],
    ) -> EiaInternationalNaturalGasQueryParams:
        """Transform the query parameters."""
        return EiaInternationalNaturalGasQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalNaturalGasQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies("naturalgas_annual", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalNaturalGasQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalNaturalGasData]:
        """Transform the data."""
        return [EiaInternationalNaturalGasData.model_validate(d) for d in data]
