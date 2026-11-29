from datetime import date, timedelta
from math import exp, log

import numpy as np
import pytest

from openbb_cftc.utils import (
    fx_valuation as fv,
    fx_vol,
)
from openbb_cftc.utils.constants import FX_PAIRS
from openbb_cftc.utils.fx import extract_fx_observations

DAY = date(2026, 7, 24)
YEARS = (0.003, 0.01, 0.03, 0.08, 0.2, 0.5, 1.0, 2.0)
CENTERS = {
    "EURUSD": 1.10,
    "USDJPY": 158.0,
    "EURCHF": 0.92,
    "USDKRW": 1450.0,
    "NZDUSD": 0.58,
}


@pytest.fixture(autouse=True)
def _flat_discounts(monkeypatch):
    monkeypatch.setattr(
        "openbb_cftc.utils.fx_vol.rate_discount_factor",
        lambda *a, **k: lambda years: 0.98**years,
    )


def _iso(days):
    return (DAY + timedelta(days=days)).isoformat()


def _print(
    key,
    rate,
    days,
    size=2_000_000.0,
    effective=0,
    ident="",
    stated=None,
    **overrides,
):
    spec = FX_PAIRS[key]
    base, quote = spec["base"], spec["quote"]
    n_base = size
    n_quote = n_base / rate if spec["invert"] else n_base * rate
    record = {
        "UPI FISN": spec["forward_fisn"],
        "UPI Underlier Name": f"{base} {quote}",
        "Notional currency-Leg 1": base,
        "Notional amount-Leg 1": f"{n_base:.2f}",
        "Notional currency-Leg 2": quote,
        "Notional amount-Leg 2": f"{n_quote:.2f}",
        "Exchange rate": "" if stated is None else f"{stated:.8f}",
        "Exchange rate basis": f"{key[:3]}/{key[3:]}",
        "Effective Date": _iso(effective),
        "Expiration Date": _iso(days),
        "Action type": "NEWT",
        "Event type": "TRAD",
        "Package indicator": "FALSE",
        "Non-standardized term indicator": "FALSE",
        "Dissemination Identifier": ident,
        "Asset Class": "FX",
        "Cleared": "N",
    }
    record.update(overrides)

    return record


def _leg(base, quote, rate, effective=0, n_base=1_000_000.0):
    return {
        "UPI FISN": f"NA/Fwd {base} {quote}",
        "UPI Underlier Name": f"{base} {quote}",
        "Notional currency-Leg 1": base,
        "Notional amount-Leg 1": f"{n_base:.2f}",
        "Notional currency-Leg 2": quote,
        "Notional amount-Leg 2": f"{n_base * rate:.2f}",
        "Effective Date": _iso(effective),
        "Expiration Date": _iso(5),
        "Action type": "NEWT",
        "Event type": "TRAD",
        "Package indicator": "FALSE",
        "Non-standardized term indicator": "FALSE",
        "Dissemination Identifier": "",
        "Asset Class": "FX",
    }


def _same_market(actual, expected):
    if expected is None:
        assert actual is None
        return

    assert actual is not None
    assert actual["spot"] == expected["spot"]

    for years in YEARS:
        for name in ("forward", "df_base", "df_quote"):
            assert actual[name](years) == expected[name](years)


def _market(records, record, memo=None):
    trade = fv.extract_fx_trade(record, DAY)

    return fv.fx_market(records, [], trade, DAY, memo=memo, record=record)


def _market_of_the_others(records, record):
    rest = [r for r in records if r is not record]
    trade = fv.extract_fx_trade(record, DAY)

    return fv.fx_market(rest, [], trade, DAY)


def _random_day(rng, key):
    center = CENTERS[key]
    records = []

    for index in range(int(rng.integers(1, 16))):
        days = int(rng.choice((1, 2, 3, 3, 4, 5, 7, 9, 9, 10, 14, 30, 30, 61)))
        bound = 0.03 + 0.25 * days / 365.0
        rate = center * exp(float(rng.uniform(-1.15, 1.15)) * bound)
        stated = (None, rate, 1.0 / rate, rate * 1.0001)[int(rng.integers(0, 4))]
        records.append(
            _print(
                key,
                rate,
                days,
                size=float(rng.choice((500.0, 5_000.0, 2_000_000.0))),
                effective=int(rng.choice((-1, 0, 1, 2, 3))),
                ident=str(rng.choice(("", "dup", f"id{index}"))),
                stated=stated,
            )
        )

    if rng.random() < 0.4:
        records.append(dict(records[int(rng.integers(0, len(records)))]))

    if rng.random() < 0.3:
        records.append(
            _print(key, center, 30, **{"Action type": "TERM", "Event type": "ETRM"})
        )

    if rng.random() < 0.3:
        records.append(_print(key, center, 30, **{"Package indicator": "TRUE"}))

    if rng.random() < 0.3:
        records.append(
            _print(key, center, 14, **{"UPI FISN": FX_PAIRS[key]["swap_fisn"]})
        )

    if key == "EURCHF":
        for _ in range(int(rng.integers(0, 3))):
            records.append(
                _print(
                    key,
                    center * exp(float(rng.normal(0, 0.003))),
                    int(rng.choice((9, 30))),
                    size=float(rng.choice((950.0, 1_000.0, 1_050.0))),
                )
            )

        for _ in range(int(rng.integers(0, 4))):
            records.append(_leg("EUR", "USD", 1.10 * exp(float(rng.normal(0, 0.003)))))
            records.append(_leg("CHF", "USD", 1.20 * exp(float(rng.normal(0, 0.003)))))

    return records


def test_every_print_is_valued_against_the_pairs_other_prints():
    rng = np.random.default_rng(20261128)
    compared = shifted = 0

    for _ in range(300):
        key = str(rng.choice(list(CENTERS)))
        records = _random_day(rng, key)
        memo: dict = {}

        for record in records:
            if fv.extract_fx_trade(record, DAY) is None:
                continue

            _same_market(
                _market(records, record, memo), _market_of_the_others(records, record)
            )
            compared += 1

        shifted += sum(
            curve is not value._base
            for name, value in memo.items()
            if name.startswith("fx-curve")
            for curve in value._shifted.values()
        )

    assert compared > 2_000
    assert shifted > 50


def test_a_print_that_moves_the_anchor_changes_who_else_is_an_observation():
    low = _print("USDKRW", 1300.0, 3)
    records = [
        low,
        _print("USDKRW", 1410.0, 3),
        _print("USDKRW", 1500.0, 3),
        _print("USDKRW", 1520.0, 3),
    ]
    whole = fx_vol.pair_curve(records, "USDKRW", DAY)
    left = whole.without(low)

    assert whole.near_rates() == pytest.approx([1410.0, 1500.0])
    assert left.candidate
    assert left.near_rates() == pytest.approx([1500.0, 1520.0])
    assert _market(records, low)["spot"] == pytest.approx(1510.0)
    _same_market(_market(records, low), _market_of_the_others(records, low))


def test_a_lone_print_has_no_curve_of_other_prints():
    only = _print("EURUSD", 1.10, 5)
    left = fx_vol.pair_curve([only], "EURUSD", DAY).without(only)

    assert left.candidate
    assert left.curve() == (None, None, 0)
    assert left.near_rates() == []
    assert _market([only], only) is None
    assert fv.fx_market([only], [], fv.extract_fx_trade(only, DAY), DAY) is not None


def test_a_record_that_is_not_a_candidate_leaves_the_curve_whole():
    records = [_print("USDKRW", 1450.0, 30), _print("USDKRW", 1452.0, 60)]
    curve = fx_vol.pair_curve(records, "USDKRW", DAY)
    small = _print("USDKRW", 1451.0, 30, size=500.0)
    terminated = _print("USDKRW", 1450.0, 30, **{"Action type": "TERM"})
    stranger = _print("USDKRW", 1449.0, 30)

    for record in (small, terminated, stranger):
        left = curve.without(record)

        assert not left.candidate
        assert left.curve() == curve.curve()
        assert left.near_rates() == curve.near_rates()


def test_a_pair_without_a_spec_has_no_candidates():
    record = _print("USDKRW", 1450.0, 30)
    curve = fx_vol.pair_curve([record], "EURGBP", DAY)

    assert curve.curve() == (None, None, 0)
    assert not curve.without(record).candidate


def test_a_print_is_left_out_by_its_terms_when_its_identifier_is_shared():
    own = _print("USDKRW", 1470.0, 38, ident="same")
    records = [
        _print("USDKRW", 1455.0, 14, ident="a"),
        own,
        _print("USDKRW", 1466.0, 61, ident="same"),
        _print("USDKRW", 1472.0, 90, ident="d"),
    ]

    _same_market(_market(records, own), _market_of_the_others(records, own))
    assert _market(records, own)["forward"](38 / 365.0) != pytest.approx(1470.0)


def test_a_print_without_an_identifier_is_left_out_like_any_other():
    own = _print("USDKRW", 1470.0, 38, ident="")
    records = [
        _print("USDKRW", 1455.0, 14, ident=""),
        own,
        _print("USDKRW", 1466.0, 61, ident=""),
    ]

    _same_market(_market(records, own), _market_of_the_others(records, own))
    assert _market(records, own)["forward"](38 / 365.0) != pytest.approx(1470.0)


def test_one_of_two_equal_prints_leaves_the_other_in_the_curve():
    own = _print("USDKRW", 1470.0, 38)
    records = [
        _print("USDKRW", 1455.0, 14),
        own,
        dict(own),
        _print("USDKRW", 1472.0, 90),
    ]

    _same_market(_market(records, own), _market_of_the_others(records, own))
    assert _market(records, own)["forward"](38 / 365.0) == pytest.approx(1470.0)


def test_a_print_alone_in_its_pair_is_valued_against_the_usd_cross():
    own = _print("EURCHF", 0.912728, 26)
    records = [own, _leg("EUR", "USD", 1.115451), _leg("CHF", "USD", 1.223317)]
    market = _market(records, own)

    assert market["spot"] == pytest.approx(1.115451 / 1.223317)
    _same_market(market, _market_of_the_others(records, own))


def test_a_print_alone_in_its_pair_has_no_spot_without_a_cross():
    own = _print("EURCHF", 0.912728, 26)

    assert _market([own], own) is None
    assert _market([own, _leg("EUR", "USD", 1.1)], own) is None
    assert _market([own, _leg("CHF", "USD", 1.2)], own) is None


def test_a_print_outside_the_curve_and_the_spot_pool_shares_the_market():
    own = _print("EURCHF", 0.912728, 26)
    small = _print("EURCHF", 0.9127, 26, size=500.0)
    records = [own, small, _leg("EUR", "USD", 1.115451), _leg("CHF", "USD", 1.223317)]
    memo: dict = {}
    market = _market(records, small, memo)

    assert market is _market(records, small, memo)
    assert market["spot"] == pytest.approx(0.912728)
    assert memo[market["key"]] is market
    _same_market(market, _market_of_the_others(records, small))


def test_a_print_in_the_spot_pool_is_valued_against_the_pool_of_its_peers():
    own = _print("EURUSD", 1.10, 30)
    records = [own, _print("EURUSD", 1.11, 30, effective=1), _print("EURUSD", 1.12, 30)]

    assert _market(records, own)["spot"] == pytest.approx(1.115)
    _same_market(_market(records, own), _market_of_the_others(records, own))


def test_the_spot_pool_leaves_one_print_out():
    pool = fx_vol.SpotPool(
        [_leg("EUR", "USD", 1.10), _leg("EUR", "USD", 1.20), _leg("EUR", "USD", 1.40)],
        "EUR",
        "USD",
        DAY,
    )

    assert pool.spot() == pytest.approx(1.20)
    assert pool.spot(_leg("EUR", "USD", 1.10)) == pytest.approx(1.30)
    assert pool.spot(_leg("EUR", "USD", 9.99)) == pytest.approx(1.20)
    assert pool.spot(_leg("GBP", "USD", 1.30)) == pytest.approx(1.20)
    assert pool.spot(_leg("EUR", "USD", 1.40, effective=9)) == pytest.approx(1.20)


def test_the_spot_pool_of_a_usd_pair_has_no_cross():
    pool = fx_vol.SpotPool([_leg("EUR", "USD", 1.10)], "EUR", "USD", DAY)

    assert pool.spot(_leg("EUR", "USD", 1.10)) is None
    assert fx_vol.fx_spot([_leg("EUR", "USD", 1.10)], "EUR", "USD", DAY) == 1.10


def test_the_spot_pool_leaves_a_print_below_the_notional_floor_in_place():
    big = _leg("EUR", "USD", 1.10)
    small = _leg("EUR", "USD", 1.10, n_base=500.0)
    pool = fx_vol.SpotPool([big, small], "EUR", "USD", DAY, 1_000.0)

    assert pool.spot() == pytest.approx(1.10)
    assert pool.spot(small) == pytest.approx(1.10)
    assert pool.spot(big) is None


def _priced(days, strike, vol):
    return {"tenor_days": days, "strike": strike, "implied_vol": vol}


def _surface(priced):
    return fx_vol.OptionSurface(priced, 1.10, 10_000.0)


def test_an_option_surface_reads_its_cell_without_its_own_print():
    own = _priced(38, 1.1000, 0.20)
    priced = [
        _priced(38, 1.1000, 0.10),
        own,
        _priced(38, 1.1000, 0.12),
        _priced(38, 1.1500, 0.14),
        _priced(60, 1.1000, 0.30),
    ]
    surface = _surface(priced)

    assert surface.vol(38, 1.1000) == pytest.approx(0.12)
    assert surface.vol(38, 1.1000, own) == pytest.approx(0.11)
    assert surface.vol(38, 1.1000, own) == _surface(
        [p for p in priced if p is not own]
    ).vol(38, 1.1000)


def test_an_option_surface_trims_around_the_median_of_the_other_options():
    own = _priced(38, 1.1000, 0.40)
    priced = [
        _priced(38, 1.1000, 0.10),
        _priced(38, 1.1000, 0.12),
        _priced(38, 1.1000, 0.30),
        own,
    ]
    surface = _surface(priced)

    assert surface.vol(38, 1.1000) == pytest.approx(0.30)
    assert surface.vol(38, 1.1000, own) == pytest.approx(0.11)


def test_an_option_surface_falls_back_to_the_nearest_expiry_without_its_own_print():
    own = _priced(38, 1.1000, 0.10)
    surface = _surface([own, _priced(60, 1.1000, 0.20), _priced(60, 1.1000, 0.30)])

    assert surface.vol(38, 1.1000) == pytest.approx(0.10)
    assert surface.vol(38, 1.1000, own) == pytest.approx(0.25)


def test_an_option_alone_has_no_vol_from_its_peers():
    own = _priced(38, 1.1000, 0.10)

    assert _surface([own]).vol(38, 1.1000) == pytest.approx(0.10)
    assert _surface([own]).vol(38, 1.1000, own) is None
    assert _surface([]).vol(38, 1.1000) is None


def test_an_option_outside_the_surface_grid_leaves_the_grid_whole():
    far = _priced(38, 2.0000, 0.50)
    long = _priced(5_000, 1.1000, 0.40)
    priced = [far, long, _priced(38, 1.1000, 0.10), _priced(38, 1.1000, 0.12)]
    surface = _surface(priced)

    assert surface.vol(38, 1.1000, far) == pytest.approx(0.11)
    assert surface.vol(38, 1.1000, long) == pytest.approx(0.11)
    assert surface.vol(38, 1.1000, _priced(38, 1.1000, 0.99)) == pytest.approx(0.11)


def test_an_option_surface_leaves_one_option_out_like_rebuilding_without_it():
    rng = np.random.default_rng(5)

    for _ in range(300):
        priced = [
            _priced(
                int(rng.choice((3, 9, 20, 38, 38, 60, 120))),
                float(rng.choice((1.05, 1.0975, 1.10, 1.1025, 1.15))),
                round(float(rng.uniform(0.05, 0.4)), 3),
            )
            for _ in range(int(rng.integers(1, 10)))
        ]
        surface = _surface(priced)

        for index, own in enumerate(priced):
            rest = priced[:index] + priced[index + 1 :]

            for days in (3, 38, 60, 400):
                assert surface.vol(days, 1.10, own) == _surface(rest).vol(days, 1.10)


def _option_record(marker, strike=1.1425, **overrides):
    record = {
        "Dissemination Identifier": f"opt{marker}",
        "Action type": "NEWT",
        "Event type": "TRAD",
        "Asset Class": "FX",
        "UPI FISN": "NA/O Van Put EUR USD",
        "UPI Underlier Name": "EUR USD",
        "Notional currency-Leg 1": "EUR",
        "Notional currency-Leg 2": "USD",
        "Notional amount-Leg 1": "1,000,000",
        "Notional amount-Leg 2": "1,140,000",
        "Strike Price": f"{strike}",
        "Strike price currency/currency pair": "EUR/USD",
        "Option Premium Amount": f"{marker}",
        "Option Premium Currency": "USD",
        "Call currency": "",
        "Put currency": "EUR",
        "Exchange rate": f"{strike}",
        "Exchange rate basis": "EUR/USD",
        "Effective Date": _iso(0),
        "Expiration Date": _iso(38),
        "Package indicator": "FALSE",
        "Non-standardized term indicator": "FALSE",
        "Cleared": "N",
    }
    record.update(overrides)

    return record


@pytest.fixture
def _vols_from_premiums(monkeypatch):
    def _extract(records, *args, **kwargs):
        return [
            {
                "tenor_days": 38,
                "strike": float(r["Strike Price"]),
                "implied_vol": float(r["Option Premium Amount"]) / 100.0,
            }
            for r in records
            if r["UPI FISN"].startswith("NA/O")
        ]

    monkeypatch.setattr("openbb_cftc.utils.fx_vol.extract_vanilla_options", _extract)
    monkeypatch.setattr(
        "openbb_cftc.utils.fx_vol.price_options", lambda options, *a, **k: options
    )


def _market_stub(spot=1.14):
    return {
        "spot": spot,
        "forward": lambda years: spot,
        "df_base": lambda years: 0.98**years,
        "df_quote": lambda years: 0.97**years,
        "key": "fx-market:EURUSD:2026-07-24:1",
    }


def test_option_vol_leaves_the_valued_option_out_of_its_cell(_vols_from_premiums):
    own = _option_record(20)
    records = [_option_record(10), own, _option_record(12)]
    trade = fv.extract_fx_trade(own, DAY)
    market = _market_stub()

    assert fv.option_vol(records, trade, market, DAY) == pytest.approx(0.12)
    assert fv.option_vol(records, trade, market, DAY, record=own) == pytest.approx(0.11)
    assert fv.option_vol(
        records, trade, market, DAY, record=_option_record(20, strike=1.9)
    ) == pytest.approx(0.12)


def test_option_vol_of_an_option_alone_is_none(_vols_from_premiums):
    own = _option_record(50)
    trade = fv.extract_fx_trade(own, DAY)

    assert fv.option_vol([own], trade, _market_stub(), DAY) == pytest.approx(0.50)
    assert fv.option_vol([own], trade, _market_stub(), DAY, record=own) is None


def test_value_fx_trade_values_an_option_against_its_peers(
    _vols_from_premiums, monkeypatch
):
    monkeypatch.setattr(
        "openbb_cftc.utils.fx_vol.build_market", lambda *a, **k: _market_stub()
    )
    own = _option_record(20)
    records = [_option_record(10), own, _option_record(12)]

    assert fv.value_fx_trade(own, records, [], DAY)["implied_vol"] == pytest.approx(
        0.11
    )
    assert fv.value_fx_trade(own, [own], [], DAY) is None


def test_a_print_that_is_not_on_the_tape_is_valued_against_the_whole_tape():
    twin = _print("USDKRW", 1470.0, 38, ident="theirs")
    records = [
        _print("USDKRW", 1455.0, 14, ident="a"),
        twin,
        _print("USDKRW", 1472.0, 90, ident="d"),
    ]
    outsider = _print("USDKRW", 1470.0, 38, ident="mine")
    trade = fv.extract_fx_trade(outsider, DAY)

    _same_market(
        fv.fx_market(records, [], trade, DAY, record=outsider),
        fv.fx_market(records, [], trade, DAY),
    )
    assert fv.fx_market(records, [], trade, DAY, record=twin)["forward"](
        38 / 365.0
    ) != pytest.approx(1470.0)


def test_option_vol_of_an_option_that_is_not_on_the_tape_keeps_its_twin(
    _vols_from_premiums,
):
    records = [_option_record(10), _option_record(20), _option_record(12)]
    outsider = _option_record(20, **{"Dissemination Identifier": "elsewhere"})
    trade = fv.extract_fx_trade(outsider, DAY)
    market = _market_stub()
    whole = fv.option_vol(records, trade, market, DAY)

    assert fv.option_vol(records, trade, market, DAY, record=outsider) == whole
    assert fv.option_vol(records, trade, market, DAY, record=records[1]) != whole


def test_value_fx_trade_values_a_print_against_the_tape_without_it():
    rng = np.random.default_rng(11)
    compared = priced = 0

    for _ in range(120):
        records = _random_day(rng, str(rng.choice(["EURUSD", "USDKRW", "USDJPY"])))

        for index, record in enumerate(records):
            record["Dissemination Identifier"] = f"id{index}"

        memo: dict = {}

        for record in records:
            rest = [r for r in records if r is not record]
            valued = fv.value_fx_trade(record, records, [], DAY, memo=memo)

            assert valued == fv.value_fx_trade(record, rest, [], DAY)
            compared += 1
            priced += valued is not None

    assert compared > 800
    assert priced > 300


def test_the_spot_pool_keeps_a_print_whose_rate_it_does_not_hold():
    pool = fx_vol.SpotPool(
        [_leg("EUR", "USD", 1.10), _leg("EUR", "USD", 1.20), _leg("EUR", "USD", 1.40)],
        "EUR",
        "USD",
        DAY,
    )

    assert pool.spot(_leg("EUR", "USD", 1.15)) == pytest.approx(1.20)
    assert pool.spot(_leg("EUR", "USD", 0.50)) == pytest.approx(1.20)


def test_a_print_below_the_floor_with_the_rate_of_a_held_print_leaves_it_alone():
    held = _print("USDKRW", 1450.0, 30)
    records = [held, _print("USDKRW", 1452.0, 60), _print("USDKRW", 1451.0, 38)]
    small = _print("USDKRW", 1450.0, 30, size=500.0)
    trade = fv.extract_fx_trade(small, DAY)

    assert not fx_vol.pair_curve(records, "USDKRW", DAY).without(small).candidate
    _same_market(
        fv.fx_market([*records, small], [], trade, DAY, record=small),
        fv.fx_market(records, [], trade, DAY),
    )
    assert (
        fv.fx_market([*records, small], [], trade, DAY, record=small)["forward"](
            30 / 365.0
        )
        == 1450.0
    )


def test_a_print_in_the_spot_pool_but_not_in_the_curve_is_left_out_of_the_pool():
    records = [
        _print("EURCHF", 0.91, 30),
        _print("EURCHF", 0.92, 30),
        _print("EURCHF", 0.93, 30),
    ]
    own = _print("EURCHF", 0.912728, 30, size=950.0)
    trade = fv.extract_fx_trade(own, DAY)
    tape = [*records, own]

    assert not fx_vol.pair_curve(tape, "EURCHF", DAY).without(own).candidate
    assert fv.fx_market(tape, [], trade, DAY, record=own)["spot"] == pytest.approx(0.92)
    _same_market(
        fv.fx_market(tape, [], trade, DAY, record=own),
        fv.fx_market(records, [], trade, DAY),
    )


def test_the_spot_pool_and_the_shifted_curves_are_built_once_per_pair_and_day(
    monkeypatch,
):
    import openbb_cftc.utils.fx as fx_module

    pool_calls: list = []
    anchor_calls: list = []
    subset_calls: list = []
    real_pool_rate = fx_vol._pool_rate
    real_anchored = fx_module.anchored_observation
    real_subset = fv.pair_records

    def _pool_rate(*args, **kwargs):
        pool_calls.append(1)

        return real_pool_rate(*args, **kwargs)

    def _anchored(*args, **kwargs):
        anchor_calls.append(1)

        return real_anchored(*args, **kwargs)

    def _subset(*args, **kwargs):
        subset_calls.append(1)

        return real_subset(*args, **kwargs)

    monkeypatch.setattr(fx_vol, "_pool_rate", _pool_rate)
    monkeypatch.setattr(fx_module, "anchored_observation", _anchored)
    monkeypatch.setattr(fv, "pair_records", _subset)
    rng = np.random.default_rng(2)
    records = [
        _print("EURUSD", 1.10 * exp(float(rng.normal(0, 0.01))), 30, ident=f"id{i}")
        for i in range(60)
    ]
    memo: dict = {}

    for record in records:
        assert _market(records, record, memo) is not None

    assert len(pool_calls) < 5 * len(records)
    assert len(anchor_calls) < 10 * len(records)
    assert len(subset_calls) == 1


def _vanilla(ident, strike, days, vol, call=True, notional=1_000_000.0):
    from openbb_cftc.utils.fx_theory import garman_kohlhagen

    rate = -log(0.98)
    per_unit = garman_kohlhagen(1.10, strike, days / 365.0, rate, rate, vol, call)

    return {
        "Dissemination Identifier": ident,
        "UPI FISN": f"NA/O Van {'Call' if call else 'Put'} EUR USD",
        "UPI Underlier Name": "EUR USD",
        "Asset Class": "FX",
        "Action type": "NEWT",
        "Event type": "TRAD",
        "Execution Timestamp": f"{DAY.isoformat()}T10:00:00Z",
        "Effective Date": _iso(0),
        "Expiration Date": _iso(days),
        "Notional currency-Leg 1": "EUR",
        "Notional amount-Leg 1": f"{notional:.0f}",
        "Notional currency-Leg 2": "USD",
        "Notional amount-Leg 2": f"{notional * strike:.0f}",
        "Strike Price": f"{strike}",
        "Strike price currency/currency pair": "EUR/USD",
        "Call currency": "EUR" if call else "USD",
        "Call amount": f"{notional if call else notional * strike:.0f}",
        "Put currency": "USD" if call else "EUR",
        "Put amount": f"{notional * strike if call else notional:.0f}",
        "Option Premium Amount": f"{per_unit * notional:.2f}",
        "Option Premium Currency": "USD",
        "Package indicator": "FALSE",
        "Non-standardized term indicator": "FALSE",
        "Cleared": "N",
    }


def _ndo(ident, strike, days, vol, call=True, notional=5_000_000.0):
    from openbb_cftc.utils.fx_theory import garman_kohlhagen

    rate = -log(0.98)
    per_unit = garman_kohlhagen(96.0, strike, days / 365.0, rate, rate, vol, call)
    usd, inr = f"{notional:.0f}", f"{notional * strike:.0f}"

    return {
        "Dissemination Identifier": ident,
        "UPI FISN": f"NA/O NDO {'Call' if call else 'Put'} INR USD",
        "UPI Underlier Name": "INR USD",
        "Asset Class": "FX",
        "Action type": "NEWT",
        "Event type": "TRAD",
        "Execution Timestamp": f"{DAY.isoformat()}T10:00:00Z",
        "Effective Date": _iso(0),
        "Expiration Date": _iso(days),
        "Strike Price": f"{strike}",
        "Strike price currency/currency pair": "USD/INR",
        "Option Premium Amount": f"{per_unit * notional / 96.0:.4f}",
        "Option Premium Currency": "USD",
        "Notional currency-Leg 1": "USD",
        "Notional amount-Leg 1": usd,
        "Notional currency-Leg 2": "INR",
        "Notional amount-Leg 2": inr,
        "Call currency": "USD" if call else "INR",
        "Call amount": usd if call else inr,
        "Put currency": "INR" if call else "USD",
        "Put amount": inr if call else usd,
        "Package indicator": "FALSE",
        "Non-standardized term indicator": "FALSE",
        "Cleared": "N",
    }


def _option_day(rng, make, strikes, forwards):
    options = [
        make(
            f"o{index}",
            float(rng.choice(strikes)),
            int(rng.choice((7, 14, 30, 38, 60, 90))),
            float(rng.choice((0.07, 0.09, 0.11))),
            bool(rng.integers(0, 2)),
        )
        for index in range(int(rng.integers(2, 14)))
    ]

    return [*forwards, *options]


@pytest.mark.parametrize(
    ("make", "key", "center", "strikes"),
    [
        (_vanilla, "EURUSD", 1.10, (1.05, 1.08, 1.10, 1.12, 1.15)),
        (_ndo, "USDINR", 96.0, (92.0, 94.0, 96.0, 98.0, 100.0)),
    ],
)
def test_an_option_is_valued_against_the_pairs_other_options(
    make, key, center, strikes
):
    rng = np.random.default_rng(31)
    compared = priced = 0

    for _ in range(40):
        forwards = [_print(key, center, days) for days in (5, 30, 60)]
        records = _option_day(rng, make, strikes, forwards)

        for record in records[3:]:
            rest = [r for r in records if r is not record]
            valued = fv.value_fx_trade(record, records, [], DAY)

            assert valued == fv.value_fx_trade(record, rest, [], DAY)
            compared += 1
            priced += valued is not None

    assert compared > 150
    assert priced > 100


def test_twin_option_points_are_left_out_one_at_a_time():
    own = _priced(38, 1.1000, 0.10)
    twin = _priced(38, 1.1000, 0.10)
    surface = _surface([own, twin, _priced(38, 1.1000, 0.30)])

    assert surface.vol(38, 1.1000) == pytest.approx(0.10)
    assert surface.vol(38, 1.1000, own) == pytest.approx(0.20)


def test_the_surface_reads_the_expiry_bucket_before_the_nearest_expiry():
    surface = _surface([_priced(25, 1.0800, 0.10), _priced(44, 1.1200, 0.30)])

    assert surface.vol(38, 1.1000) == pytest.approx(0.20)


def test_an_option_priced_alone_in_its_bucket_reads_the_nearest_expiry():
    own = _priced(38, 1.1000, 0.10)
    surface = _surface([own, _priced(200, 1.1000, 0.30)])

    assert surface.vol(38, 1.1000, own) == pytest.approx(0.30)


def test_the_observation_anchor_is_the_median_of_the_candidates():
    records = [
        _print("USDKRW", rate, 3) for rate in (1450.0, 1451.0, 1452.0, 1453.0, 3000.0)
    ]
    observations = extract_fx_observations(records, "USDKRW", DAY, 1_000.0)

    assert sorted(o["rate"] for o in observations) == pytest.approx(
        [1450.0, 1451.0, 1452.0, 1453.0]
    )
