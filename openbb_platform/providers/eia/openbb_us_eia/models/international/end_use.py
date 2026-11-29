"""EIA International end-use energy consumption model."""

from datetime import date as dateType
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbb_us_eia.utils.international import IesQueryParams, extract_ies


class EiaInternationalEndUseQueryParams(IesQueryParams):
    """International energy consumption by end-use sector, subsector, and fuel, in trillion Btu.

    Source: https://www.eia.gov/international/data/ (enduse_annual.csv)
    """

    __json_schema_extra__ = {
        **IesQueryParams.__json_schema_extra__,
        "region": {
            "multiple_items_allowed": True,
            "choices": [
                "afn",
                "afs",
                "anz",
                "brz",
                "can",
                "chi",
                "csa",
                "eur",
                "ind",
                "jpn",
                "mid",
                "mxc",
                "oas",
                "rus",
                "sko",
                "ura",
                "usa",
            ],
        },
        "product_group": {
            "multiple_items_allowed": True,
            "choices": [
                "electricity",
                "met_coal_and_derivatives",
                "natural_gas",
                "other_energy_for_power_and_or_heat",
                "petroleum",
                "steam_coal",
            ],
        },
        "fuel": {
            "multiple_items_allowed": True,
            "choices": [
                "biomass",
                "brown",
                "coaltar",
                "cokcoal",
                "crude_oil_and_ngls",
                "distillate",
                "electricity",
                "hard",
                "jet_fuel",
                "kerosene",
                "lpg",
                "mangas",
                "motor_gasoline",
                "natural_gas",
                "ovencoke",
                "petroleum_coke",
                "petroleum_other",
                "petroleum_sequestered",
                "residual",
                "waste",
            ],
        },
        "flow": {
            "multiple_items_allowed": True,
            "choices": ["direct", "heat_and_power", "non_energy"],
        },
        "sector": {
            "multiple_items_allowed": True,
            "choices": [
                "commercial",
                "heat_consumption",
                "industrial",
                "ononspec",
                "power_plant",
                "residential",
                "transportation",
            ],
        },
        "subsector": {
            "multiple_items_allowed": True,
            "choices": [
                "agriculture",
                "avbunk",
                "chem_feedstock",
                "chemicals",
                "commercial",
                "construction",
                "domesair",
                "domesnav",
                "electricity_chp_consumption",
                "electricity_consumption",
                "food",
                "heat_consumption",
                "industrial_other",
                "industrial_other_feedstock",
                "iron_and_steel",
                "machine",
                "marbunk",
                "mining_fuels",
                "mining_other",
                "mining_quarrying",
                "motor_vehicles",
                "netrans",
                "non_ferrous",
                "non_metallic",
                "ombd",
                "ononspec",
                "paper",
                "pipeline",
                "rail",
                "refinery",
                "residential",
                "road",
                "trnonspe",
                "wood",
            ],
        },
    }

    country: str | None = Field(
        default=None,
        description="Country or area name, e.g. 'Germany'. Accepts a comma-separated list."
        + " Default is all countries.",
    )
    region: str | None = Field(
        default=None,
        description="WEPS+ model region code. Accepts a comma-separated list.",
    )
    product_group: str | None = Field(
        default=None,
        description="Fuel group filter. Accepts a comma-separated list.",
    )
    fuel: str | None = Field(
        default=None,
        description="End-use fuel code filter. Accepts a comma-separated list."
        + " brown: lignite and subbituminous coal; hard: anthracite and bituminous coal.",
    )
    flow: str | None = Field(
        default=None,
        description="Direct use, use for heat and power, or non-energy use."
        + " Accepts a comma-separated list.",
    )
    sector: str | None = Field(
        default=None,
        description="End-use sector filter. Accepts a comma-separated list.",
    )
    subsector: str | None = Field(
        default=None,
        description="End-use subsector filter. Accepts a comma-separated list.",
    )


class EiaInternationalEndUseData(Data):
    """End-use energy consumption value from EIA's International Energy Statistics."""

    date: dateType = Field(description="The year of the value.")
    region: str = Field(description="WEPS+ model region code.")
    country: str = Field(
        description="Country or area name. Small entities are aggregated into 'Other' areas."
    )
    product_group: str = Field(description="Fuel group.")
    fuel: str = Field(description="End-use fuel code.")
    flow: str = Field(description="Direct, Heat and Power, or Non-Energy.")
    sector: str = Field(description="End-use sector code.")
    subsector: str = Field(description="End-use subsector code.")
    subsector_name: str | None = Field(
        default=None, description="End-use subsector name."
    )
    value: float | None = Field(default=None, description="The value.")
    unit: str = Field(description="The unit of the value.")


class EiaInternationalEndUseFetcher(
    Fetcher[EiaInternationalEndUseQueryParams, list[EiaInternationalEndUseData]]
):
    """End-use energy consumption fetcher for EIA's International Energy Statistics."""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EiaInternationalEndUseQueryParams:
        """Transform the query parameters."""
        return EiaInternationalEndUseQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EiaInternationalEndUseQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the file and return the matching rows."""
        return await extract_ies("enduse_annual", query)

    @staticmethod
    def transform_data(
        query: EiaInternationalEndUseQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[EiaInternationalEndUseData]:
        """Transform the data."""
        return [EiaInternationalEndUseData.model_validate(d) for d in data]
