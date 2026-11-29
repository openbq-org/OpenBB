"""Tests for the International Energy Statistics file endpoints."""

from datetime import date

import pytest
from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.utils.errors import EmptyDataError

from openbb_us_eia import eia_provider
from openbb_us_eia.utils import international as intl

HEADER = (
    "FIPSCODE,GEOGRAPHY,PRODUCT,ACTIVITY,UNIT,UNIT_DESCRIPTION,FREQUENCY,DATE,"
    "DATAVALUE_UNROUNDED,SOURCE_NAME,NOTE\n"
)
EIA = '"Energy Information Administration, United States"'


def ies_bytes(*rows: str, bom: bool = True) -> bytes:
    """Build an IES file from data rows."""
    text = HEADER + "".join(f"{row}\n" for row in rows)
    return ("﻿" + text if bom else text).encode("utf-8")


GAS = ies_bytes(
    f"WW,World,dry natural gas,production,BCM,billion cubic meters,A,01-Jan-2024,4000.5,{EIA},Derived",
    'US,United States,dry natural gas,production,BCM,billion cubic meters,A,01-Jan-2024,1000.25,"Energy Institute\r\n",',
    f"US,United States,dry natural gas,consumption,BCF,billion cubic feet,A,01-Jan-2025,30000,{EIA},",
)

END_USE = (
    b"WEPSREGION,EIAGEOENTITY,Root,eia_fuel,Direct or Tranformed,IEOSECTOR,EIASUBSECTOR,year,Trills\n"
    b"EUR,Germany,Other Energy for Power and/or  Heat,BIOMASS,Direct,INDUSTRIAL,FOOD,2022,12.5\n"
    b"EUR,Germany,Petroleum,LPG,Non-Energy,INDUSTRIAL,CHEM_FEEDSTOCK,2023,40\n"
    b"USA,United States,Natural Gas,NATURAL_GAS,Heat and Power,Power Plant,ELECTRICITY_CONSUMPTION,2023,9000\n"
)


class FakeResponse:
    """The slice of ``aiohttp.ClientResponse`` the download callback reads."""

    def __init__(self, body: bytes, status: int = 200):
        self.body = body
        self.status = status
        self.url = "https://www.eia.gov/x.csv"

    async def read(self) -> bytes:
        return self.body


@pytest.fixture(autouse=True)
def clear_cache():
    """Keep every test off the session cache."""
    intl.load_csv.cache_clear()
    yield
    intl.load_csv.cache_clear()


def serve(monkeypatch, files: dict[str, bytes], status: int = 200) -> list[dict]:
    """Serve file bodies by name in place of the EIA site."""
    calls: list[dict] = []

    async def fake_request(url, response_callback, **kwargs):
        calls.append({"url": url, **kwargs})
        name = url.rsplit("/", 1)[1][:-4]
        return await response_callback(FakeResponse(files[name], status), None)

    monkeypatch.setattr(
        "openbb_core.provider.utils.helpers.amake_request", fake_request
    )
    return calls


class TestSlug:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("U.S. imports, by source", "us_imports_by_source"),
            ("stocks, OECD", "stocks_oecd"),
            (
                "Other Energy for Power and/or Heat",
                "other_energy_for_power_and_or_heat",
            ),
            ("CO2 emissions", "co2_emissions"),
            ("MBPD", "mbpd"),
        ],
    )
    def test_labels_become_parameter_values(self, name, expected):
        assert intl.slug(name) == expected


class TestParseIes:
    def test_rows_are_tidy(self):
        df = intl.parse_ies_csv(GAS, "naturalgas_annual")
        assert list(df.columns) == [
            "date",
            "country_code",
            "country",
            "product",
            "activity",
            "unit",
            "unit_description",
            "value",
            "source",
            "note",
        ]
        records = intl.to_records(df)
        assert records[1] == {
            "date": date(2024, 1, 1),
            "country_code": "US",
            "country": "United States",
            "product": "dry natural gas",
            "activity": "production",
            "unit": "BCM",
            "unit_description": "billion cubic meters",
            "value": 1000.25,
            "source": "Energy Institute",
            "note": None,
        }
        assert df.attrs["warning"] == ""

    def test_months_parse_without_the_locale(self):
        raw = ies_bytes(
            f"SA,Saudi Arabia,NGPL,production,MBPD,thousand barrels per day,M,01-Dec-2025,1.5,{EIA},",
            f"SA,Saudi Arabia,NGPL,production,MBPD,thousand barrels per day,M,01-Jul-2026,2,{EIA},",
            bom=False,
        )
        df = intl.parse_ies_csv(raw, "petroleum_monthly")
        assert df["date"].tolist() == [date(2025, 12, 1), date(2026, 7, 1)]

    def test_nul_padding_and_the_cut_row_are_dropped(self):
        raw = ies_bytes(
            f"AG,Algeria,jet fuel,consumption,MBPD,thousand barrels per day,A,01-Jan-2024,20,{EIA},Derived"
        )
        raw += b"BM,Burma,Liquefied Petroleum " + b"\x00" * 64
        df = intl.parse_ies_csv(raw, "petroleum_annual")
        assert len(df) == 1
        assert df.attrs["warning"] == (
            "EIA's published petroleum_annual.csv is truncated at the source"
            " (64 NUL bytes, last line incomplete). Rows after the cut are missing."
            " The last complete row is for Algeria."
        )

    def test_a_file_with_no_complete_row_names_none(self):
        raw = HEADER.encode() + b"BM,Burma,Liquefied" + b"\x00"
        df = intl.parse_ies_csv(raw, "petroleum_annual")
        assert df.empty
        assert df.attrs["warning"].endswith("The last complete row is for .")

    def test_a_missing_final_newline_counts_as_truncated(self):
        raw = ies_bytes(
            f"WW,World,coal,reserves,MMST,million short tons,A,01-Jan-2024,1,{EIA},"
        ).rstrip(b"\n")
        df = intl.parse_ies_csv(raw, "coal-trade_annual")
        assert len(df) == 1
        assert "0 NUL bytes" in df.attrs["warning"]


class TestParseEndUse:
    def test_rows_are_tidy_and_named(self):
        records = intl.to_records(intl.parse_end_use_csv(END_USE))
        assert records[0] == {
            "date": date(2022, 1, 1),
            "region": "EUR",
            "country": "Germany",
            "product_group": "Other Energy for Power and/or Heat",
            "fuel": "BIOMASS",
            "flow": "Direct",
            "sector": "INDUSTRIAL",
            "subsector": "FOOD",
            "subsector_name": "Food and tobacco",
            "value": 12.5,
            "unit": "trillion Btu",
        }
        assert records[2]["subsector_name"] == "Electricity-Consumption"


class TestLoadCsv:
    @pytest.mark.asyncio
    async def test_downloads_parses_and_caches(self, monkeypatch):
        calls = serve(monkeypatch, {"naturalgas_annual": GAS})
        first = await intl.load_csv("naturalgas_annual")
        second = await intl.load_csv("naturalgas_annual")
        assert first is second
        assert len(calls) == 1
        assert calls[0]["url"] == f"{intl.CSV_BASE}/naturalgas_annual.csv"
        assert calls[0]["headers"] == {"Accept": "text/csv, */*"}
        assert calls[0]["timeout"] == 60

    @pytest.mark.asyncio
    async def test_use_cache_false_downloads_again(self, monkeypatch):
        calls = serve(monkeypatch, {"naturalgas_annual": GAS})
        await intl.load_csv("naturalgas_annual")
        await intl.load_csv("naturalgas_annual", False)
        assert len(calls) == 2

    @pytest.mark.asyncio
    async def test_end_use_has_its_own_parser(self, monkeypatch):
        serve(monkeypatch, {"enduse_annual": END_USE})
        df = await intl.load_csv("enduse_annual")
        assert "subsector_name" in df

    @pytest.mark.asyncio
    async def test_an_error_page_is_not_parsed(self, monkeypatch):
        serve(monkeypatch, {"naturalgas_annual": b"<html>"}, status=406)
        with pytest.raises(OpenBBError, match="HTTP 406"):
            await intl.load_csv("naturalgas_annual")


class TestQueryValidation:
    def test_choices_are_enforced(self):
        query_cls = type(
            eia_provider.fetcher_dict["EiaInternationalNaturalGas"].transform_query({})
        )
        with pytest.raises(ValueError, match="Invalid unit: barrels"):
            query_cls(unit="bcm,barrels")

    def test_values_are_trimmed(self):
        query_cls = type(
            eia_provider.fetcher_dict["EiaInternationalNaturalGas"].transform_query({})
        )
        assert query_cls(unit="bcm, bcf").unit == "bcm,bcf"


def gas_query(**params):
    """Build a validated natural gas query."""
    fetcher = eia_provider.fetcher_dict["EiaInternationalNaturalGas"]
    return fetcher.transform_query(params)


class TestFilterRows:
    def setup_method(self):
        self.df = intl.parse_ies_csv(GAS, "naturalgas_annual")

    def test_country_matches_code_or_name(self):
        out = intl.filter_rows(self.df, gas_query(country="ww,United states"))
        assert len(out) == 3

    def test_unknown_country_warns(self):
        with pytest.warns(UserWarning, match="No data for country: atlantis"):
            out = intl.filter_rows(self.df, gas_query(country="US,Atlantis"))
        assert len(out) == 2

    def test_choice_filters_match_published_labels(self):
        out = intl.filter_rows(self.df, gas_query(activity="production", unit="bcm"))
        assert out["country_code"].tolist() == ["WW", "US"]

    def test_date_range(self):
        out = intl.filter_rows(
            self.df,
            gas_query(start_date=date(2025, 1, 1), end_date=date(2025, 12, 31)),
        )
        assert out["activity"].tolist() == ["consumption"]

    def test_nothing_matching_is_an_empty_result(self):
        with pytest.raises(EmptyDataError):
            intl.filter_rows(self.df, gas_query(activity="exports"))

    def test_end_use_filters_by_name_and_code(self):
        df = intl.parse_end_use_csv(END_USE)
        query = eia_provider.fetcher_dict["EiaInternationalEndUse"].transform_query(
            {"country": "germany", "flow": "non_energy"}
        )
        out = intl.filter_rows(df, query)
        assert out["fuel"].tolist() == ["LPG"]


def row(code, name, product, activity, unit, when="01-Jan-2024"):
    """One IES row."""
    return f'{code},{name},"{product}",{activity},{unit},desc,A,{when},1.5,{EIA},'


FETCHER_CASES = [
    (
        "EiaInternationalPetroleum",
        "petroleum_quarterly",
        row("US", "United States", "U.S. imports, by source", "imports", "MBPD"),
        {"frequency": "quarterly", "product": "us_imports_by_source"},
    ),
    (
        "EiaInternationalNaturalGas",
        "naturalgas_annual",
        row("US", "United States", "dry natural gas", "exports", "BCF"),
        {"activity": "exports", "unit": "bcf"},
    ),
    (
        "EiaInternationalCoalProduction",
        "coal-prod_annual",
        row("CH", "China", "metallurgical coke", "production", "MST"),
        {"product": "metallurgical_coke", "country": "CH"},
    ),
    (
        "EiaInternationalCoalTrade",
        "coal-trade_annual",
        row("WW", "World", "coal", "reserves", "MMST"),
        {"activity": "reserves", "unit": "mmst"},
    ),
    (
        "EiaInternationalElectricity",
        "electricity_annual",
        row("WW", "World", "solar, tide, wave, fuel cell", "capacity", "MMKW"),
        {"product": "solar_tide_wave_fuel_cell", "activity": "capacity"},
    ),
    (
        "EiaInternationalBiofuels",
        "biofuels_annual",
        row("BR", "Brazil", "biomass-based diesel", "production", "MT"),
        {"product": "biomass_based_diesel"},
    ),
    (
        "EiaInternationalPrimaryEnergy",
        "primaryenergy_annual",
        row("WW", "World", "nuclear, renewables, and other", "consumption", "QBTU"),
        {"product": "nuclear_renewables_and_other"},
    ),
    (
        "EiaInternationalEmissions",
        "emissions_annual",
        row("WW", "World", "CO2 emissions", "emissions", "MMTCD"),
        {"product": "co2_emissions"},
    ),
]


class TestFetchers:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("model", "file", "data_row", "params"), FETCHER_CASES)
    async def test_each_file_endpoint_reads_its_file(
        self, monkeypatch, model, file, data_row, params
    ):
        calls = serve(monkeypatch, {file: ies_bytes(data_row)})
        rows = await eia_provider.fetcher_dict[model].fetch_data(params, {})
        assert calls[0]["url"].endswith(f"/{file}.csv")
        assert len(rows) == 1
        assert rows[0].value == 1.5
        assert type(rows[0]).__name__ == f"{model}Data"

    @pytest.mark.asyncio
    async def test_end_use_endpoint(self, monkeypatch):
        serve(monkeypatch, {"enduse_annual": END_USE})
        fetcher = eia_provider.fetcher_dict["EiaInternationalEndUse"]
        rows = await fetcher.fetch_data({"sector": "power_plant"}, {})
        assert [(r.country, r.value) for r in rows] == [("United States", 9000.0)]

    @pytest.mark.asyncio
    async def test_a_truncated_file_warns_on_every_request(self, monkeypatch):
        raw = ies_bytes(
            f"AG,Algeria,jet fuel,consumption,MBPD,thousand barrels per day,A,01-Jan-2024,20,{EIA},"
        )
        serve(monkeypatch, {"petroleum_annual": raw + b"\x00"})
        fetcher = eia_provider.fetcher_dict["EiaInternationalPetroleum"]
        for _ in range(2):
            with pytest.warns(UserWarning, match="truncated at the source"):
                rows = await fetcher.fetch_data({"frequency": "annual"}, {})
            assert rows[0].country == "Algeria"
