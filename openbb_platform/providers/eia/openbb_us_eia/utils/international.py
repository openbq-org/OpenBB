"""EIA International Energy Statistics bulk CSV files."""

import re
from datetime import date as dateType
from typing import TYPE_CHECKING, Any

from async_lru import alru_cache
from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field, model_validator

if TYPE_CHECKING:
    from pandas import DataFrame

CSV_BASE = "https://www.eia.gov/international/data/csv"
SOURCE_PAGE = "https://www.eia.gov/international/data/"

MONTHS = {
    "Jan": "01",
    "Feb": "02",
    "Mar": "03",
    "Apr": "04",
    "May": "05",
    "Jun": "06",
    "Jul": "07",
    "Aug": "08",
    "Sep": "09",
    "Oct": "10",
    "Nov": "11",
    "Dec": "12",
}

IES_COLUMNS = {
    "FIPSCODE": "country_code",
    "GEOGRAPHY": "country",
    "PRODUCT": "product",
    "ACTIVITY": "activity",
    "UNIT": "unit",
    "UNIT_DESCRIPTION": "unit_description",
    "DATAVALUE_UNROUNDED": "value",
    "SOURCE_NAME": "source",
    "NOTE": "note",
}

END_USE_COLUMNS = {
    "WEPSREGION": "region",
    "EIAGEOENTITY": "country",
    "Root": "product_group",
    "eia_fuel": "fuel",
    "Direct or Tranformed": "flow",
    "IEOSECTOR": "sector",
    "EIASUBSECTOR": "subsector",
    "Trills": "value",
}

END_USE_SUBSECTORS = {
    "AGRICULTURE": "Agriculture/forestry",
    "AVBUNK": "World aviation bunkers",
    "CHEMICALS": "Chemical",
    "CHEM_FEEDSTOCK": "Memo: Non-energy use in chemical/petrochemical",
    "COMMERCIAL": "Commercial and public services",
    "CONSTRUCTION": "Construction",
    "DOMESAIR": "Domestic aviation",
    "DOMESNAV": "Domestic navigation",
    "ELECTRICITY_CHP_CONSUMPTION": "CHP-Consumption",
    "ELECTRICITY_CONSUMPTION": "Electricity-Consumption",
    "FOOD": "Food and tobacco",
    "HEAT_CONSUMPTION": "Heat-Consumption",
    "INDUSTRIAL_OTHER": "Industry not elsewhere specified",
    "INDUSTRIAL_OTHER_FEEDSTOCK": "Memo: Non-energy use not in chemical/petrochemical",
    "IRON_AND_STEEL": "Iron and steel",
    "MACHINE": "Machinery",
    "MARBUNK": "World marine bunkers",
    "MINING_FUELS": "Mining and quarrying",
    "MINING_OTHER": "Other mining",
    "MINING_QUARRYING": "Quarrying",
    "MOTOR_VEHICLES": "Transport equipment",
    "NETRANS": "Non-energy use in transport",
    "NON_FERROUS": "Non-ferrous metals",
    "NON_METALLIC": "Non-metallic minerals",
    "OMBD": "Other Manufacturing",
    "ONONSPEC": "Final consumption not elsewhere specified",
    "PAPER": "Paper, pulp and printing",
    "PIPELINE": "Pipeline transport",
    "RAIL": "Rail",
    "REFINERY": "Refinery & petrochemical",
    "RESIDENTIAL": "Residential",
    "ROAD": "Road",
    "TRNONSPE": "Transport not elsewhere specified",
    "WOOD": "Wood and wood products",
}


def slug(name: str) -> str:
    """Return the parameter value for a label published in an IES file.

    Parameters
    ----------
    name : str
        The label, e.g. ``U.S. imports, by source``.

    Returns
    -------
    str
        The lower snake_case value, e.g. ``us_imports_by_source``.
    """
    return re.sub(r"[^a-z0-9]+", "_", name.lower().replace(".", "")).strip("_")


def _year_month_day(dates: Any) -> Any:
    """Parse ``01-Jan-1980`` strings without depending on the locale."""
    from pandas import to_datetime

    return to_datetime(
        dates.str[7:] + "-" + dates.str[3:6].map(MONTHS) + "-" + dates.str[:2],
        format="%Y-%m-%d",
    ).dt.date


def _decode(raw: bytes, file: str) -> tuple[str, str]:
    """Decode a file, stripping the NUL padding EIA sometimes publishes.

    Returns
    -------
    tuple[str, str]
        The text, and a warning when the file is truncated at the source.
    """
    nuls = raw.count(b"\x00")
    text = raw.replace(b"\x00", b"").decode("utf-8-sig")
    truncated = nuls > 0 or not text.endswith("\n")
    note = (
        f"EIA's published {file}.csv is truncated at the source"
        f" ({nuls} NUL bytes, last line incomplete). Rows after the cut are missing."
        if truncated
        else ""
    )
    return text, note


def parse_ies_csv(raw: bytes, file: str) -> "DataFrame":
    """Parse one International Energy Statistics CSV into tidy columns.

    Parameters
    ----------
    raw : bytes
        The downloaded file.
    file : str
        The file name without extension, for messages.

    Returns
    -------
    DataFrame
        One row per published value. ``attrs["warning"]`` is set when the
        file is truncated at the source.
    """
    from io import StringIO

    from pandas import read_csv, to_numeric

    text, note = _decode(raw, file)
    df = read_csv(StringIO(text), dtype=str, keep_default_na=False)
    df = df[df["DATE"].str.len() == 11]
    if note:
        last = df["GEOGRAPHY"].iloc[-1] if len(df) else ""
        note += f" The last complete row is for {last}."
    out = df[list(IES_COLUMNS)].rename(columns=IES_COLUMNS)
    for column in out.columns:
        out[column] = out[column].str.strip()
    for column in ("source", "note"):
        out[column] = out[column].where(out[column] != "", None)
    out["value"] = to_numeric(out["value"], errors="coerce")
    out.insert(0, "date", _year_month_day(df["DATE"]))
    out = out.reset_index(drop=True)
    out.attrs["warning"] = note
    return out


def parse_end_use_csv(raw: bytes) -> "DataFrame":
    """Parse the end-use consumption CSV into tidy columns.

    Parameters
    ----------
    raw : bytes
        The downloaded file.

    Returns
    -------
    DataFrame
        One row per published value, in trillion Btu.
    """
    from io import StringIO

    from pandas import read_csv, to_datetime, to_numeric

    text, note = _decode(raw, "enduse_annual")
    df = read_csv(StringIO(text), dtype=str, keep_default_na=False)
    df = df[df["year"].str.len() == 4]
    out = df[list(END_USE_COLUMNS)].rename(columns=END_USE_COLUMNS)
    for column in out.columns:
        out[column] = out[column].str.split().str.join(" ")
    out["value"] = to_numeric(out["value"], errors="coerce")
    out.insert(0, "date", to_datetime(df["year"], format="%Y").dt.date)
    out.insert(
        out.columns.get_loc("subsector") + 1,
        "subsector_name",
        out["subsector"].map(END_USE_SUBSECTORS),
    )
    out["unit"] = "trillion Btu"
    out = out.reset_index(drop=True)
    out.attrs["warning"] = note
    return out


@alru_cache(maxsize=11)
async def load_csv(file: str, use_cache: bool = True) -> "DataFrame":
    """Download and parse one International CSV file, cached for the session.

    Parameters
    ----------
    file : str
        The file name without extension, e.g. ``naturalgas_annual``.
    use_cache : bool
        Set False to download the file again.

    Returns
    -------
    DataFrame
        The parsed file.
    """
    from openbb_core.provider.utils.helpers import amake_request

    async def callback(response, _) -> bytes:
        if response.status != 200:
            raise OpenBBError(f"HTTP {response.status} for {response.url}")
        return await response.read()

    if use_cache is False:
        load_csv.cache_invalidate(file, True)
        load_csv.cache_invalidate(file, False)

    try:
        raw = await amake_request(
            f"{CSV_BASE}/{file}.csv",
            response_callback=callback,  # ty: ignore[invalid-argument-type]
            timeout=60,
            headers={"Accept": "text/csv, */*"},
        )
    except Exception as e:
        raise OpenBBError(
            f"Error downloading {file}.csv from the EIA site -> {e}"
        ) from e
    if file == "enduse_annual":
        return parse_end_use_csv(raw)  # ty: ignore[invalid-argument-type]
    return parse_ies_csv(raw, file)  # ty: ignore[invalid-argument-type]


def _matching(values: Any, wanted: set[str], key: Any) -> set:
    """Return the distinct values whose key is in the wanted set."""
    return {value for value in values.unique() if key(value) in wanted}


def filter_rows(df: "DataFrame", query: QueryParams) -> "DataFrame":
    """Apply a query's filters to a parsed International file.

    Parameters
    ----------
    df : DataFrame
        The parsed file.
    query : QueryParams
        The validated query.

    Returns
    -------
    DataFrame
        The matching rows.

    Raises
    ------
    EmptyDataError
        When nothing matches.
    """
    from warnings import warn

    params = query.model_dump()
    country = params.get("country")
    if country:
        wanted = {item.strip().lower() for item in country.split(",")}
        codes = (
            {str(code).lower() for code in df["country_code"].unique()}
            if "country_code" in df
            else set()
        )
        names = {str(name).lower() for name in df["country"].unique()}
        unknown = sorted(wanted - codes - names)
        if unknown:
            warn(f"No data for country: {', '.join(unknown)}")
        mask = df["country"].str.lower().isin(wanted)
        if "country_code" in df:
            mask |= df["country_code"].str.lower().isin(wanted)
        df = df[mask]
    for field, extra in type(query).__json_schema_extra__.items():
        value = params.get(field)
        if not value or "choices" not in extra or field not in df:
            continue
        wanted = set(value.split(","))
        df = df[df[field].isin(_matching(df[field], wanted, slug))]
    if params.get("start_date"):
        df = df[df["date"] >= params["start_date"]]
    if params.get("end_date"):
        df = df[df["date"] <= params["end_date"]]
    if df.empty:
        raise EmptyDataError("No data found for the given filters.")
    return df


def to_records(df: "DataFrame") -> list[dict]:
    """Return rows as records, with missing values as None."""
    from numpy import nan

    return df.replace({nan: None}).to_dict(orient="records")


class IesQueryParams(QueryParams):
    """Filters shared by the International Energy Statistics files."""

    __json_schema_extra__: dict[str, dict] = {
        "country": {"multiple_items_allowed": True},
    }

    country: str | None = Field(
        default=None,
        description="EIA country code (FIPS) or country name, e.g. 'US', 'WW' or 'World'."
        + " Accepts a comma-separated list. Default is all countries.",
    )
    start_date: dateType | None = Field(
        default=None, description="Start date of the data, in YYYY-MM-DD format."
    )
    end_date: dateType | None = Field(
        default=None, description="End date of the data, in YYYY-MM-DD format."
    )
    use_cache: bool = Field(
        default=True,
        description="Subsequent requests for the same source file are cached for the session.",
    )

    @model_validator(mode="after")
    def _validate_choices(self):
        """Reject values outside each filter's published choices."""
        for field, extra in type(self).__json_schema_extra__.items():
            value = getattr(self, field, None)
            choices = extra.get("choices")
            if not value or not choices:
                continue
            values = [item.strip() for item in str(value).split(",")]
            invalid = [item for item in values if item not in choices]
            if invalid:
                raise ValueError(
                    f"Invalid {field}: {', '.join(invalid)}. Choices: {', '.join(choices)}"
                )
            setattr(self, field, ",".join(values))
        return self


class IesData(Data):
    """One value published in an International Energy Statistics file."""

    date: dateType = Field(description="The period of the value.")
    country_code: str = Field(description="EIA country code (FIPS 10-4).")
    country: str = Field(description="Country or area name.")
    product: str = Field(description="Product name.")
    activity: str = Field(description="Activity name.")
    unit: str = Field(description="Unit code.")
    unit_description: str = Field(description="Unit name.")
    value: float | None = Field(default=None, description="The value, unrounded.")
    source: str | None = Field(default=None, description="The source of the value.")
    note: str | None = Field(
        default=None, description="EIA's note on how the value was obtained."
    )


async def extract_ies(file: str, query: QueryParams) -> list[dict]:
    """Return the rows of one International file matching a query.

    Parameters
    ----------
    file : str
        The file name without extension.
    query : QueryParams
        The validated query.

    Returns
    -------
    list[dict]
        The matching records.
    """
    from warnings import warn

    df = await load_csv(file, getattr(query, "use_cache", True))
    if df.attrs.get("warning"):
        warn(df.attrs["warning"])
    return to_records(filter_rows(df, query))
