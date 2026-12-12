"""EIA International petroleum and other liquids model."""

from typing import Any, Literal

from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesData, IesQueryParams, extract_ies


class EiaInternationalPetroleumQueryParams(IesQueryParams):
    """International petroleum and other liquids: production, consumption, OECD stocks, and imports by source country.

    Source: https://www.eia.gov/international/data/ (petroleum_monthly.csv, petroleum_quarterly.csv, petroleum_annual.csv)
    """

    __json_schema_extra__ = {
        **IesQueryParams.__json_schema_extra__,
        "product": {
            "multiple_items_allowed": True,
            "choices": [
                "canada_imports_by_source",
                "crude_oil_including_lease_condensate",
                "crude_oil_ngpl_and_other_liquids",
                "distillate_fuel_oil",
                "france_imports_by_source",
                "germany_imports_by_source",
                "italy_imports_by_source",
                "japan_imports_by_source",
                "jet_fuel",
                "kerosene",
                "liquefied_petroleum_gases",
                "motor_gasoline",
                "ngpl",
                "oecd_europe_imports_by_source",
                "oecd_imports",
                "other_liquids",
                "other_petroleum_liquids",
                "petroleum_and_other_liquids",
                "refined_petroleum_products",
                "refinery_processing_gain",
                "residual_fuel_oil",
                "south_korea_imports_by_source",
                "total_petroleum_and_other_liquids",
                "united_kingdom_imports_by_source",
                "us_imports_by_source",
            ],
        },
        "activity": {
            "multiple_items_allowed": True,
            "choices": [
                "consumption",
                "imports",
                "production",
                "stocks_oecd",
            ],
        },
        "unit": {
            "multiple_items_allowed": True,
            "choices": [
                "mbpd",
                "mmbbl",
                "mmtoe",
                "mt",
                "qbtu",
                "tj",
            ],
        },
    }

    frequency: Literal["monthly", "quarterly", "annual"] = Field(
        default="monthly",
        description="The file to read: monthly, quarterly, or annual."
        + " EIA's annual file is currently truncated at the source.",
    )
    product: str | None = Field(
        default=None,
        description="Product filter. Accepts a comma-separated list. Products named '<importer> imports, by source' report the source country in `country`. Refined products by type are published in the annual file only.",
    )
    activity: str | None = Field(
        default=None,
        description="Activity filter. Accepts a comma-separated list.",
    )
    unit: str | None = Field(
        default=None,
        description="Unit filter. Accepts a comma-separated list. Units: mbpd (thousand barrels per day); mmbbl (millions barrels); mmtoe (million metric tons of oil equivalent); mt (1000 metric tons); qbtu (quadrillion Btu); tj (terajoules).",
    )


class EiaInternationalPetroleumData(IesData):
    """Petroleum and other liquids value from EIA's International Energy Statistics."""


class EiaInternationalPetroleumFetcher(
    Fetcher[EiaInternationalPetroleumQueryParams, list[EiaInternationalPetroleumData]]
):
    """Petroleum and other liquids fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EiaInternationalPetroleumQueryParams:
        """Transform the query parameters."""
        return EiaInternationalPetroleumQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalPetroleumQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies(f"petroleum_{query.frequency}", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalPetroleumQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalPetroleumData]:
        """Transform the data."""
        return [EiaInternationalPetroleumData.model_validate(d) for d in data]
