"""Tests for openbb_technical.indicators.oscillators."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from openbb_core.app.utils import df_to_basemodel
from openbb_core.provider.abstract.data import Data

from openbb_technical.indicators.oscillators import (
    AwesomeOscillatorData,
    AwesomeOscillatorQueryParams,
    CciData,
    CciQueryParams,
    CgData,
    CgQueryParams,
    FisherData,
    FisherQueryParams,
    MfiData,
    MfiQueryParams,
    RsiData,
    RsiQueryParams,
    StochData,
    StochQueryParams,
    TrixData,
    TrixQueryParams,
    UltimateOscillatorData,
    UltimateOscillatorQueryParams,
    WilliamsRData,
    WilliamsRQueryParams,
    awesome_oscillator,
    cci,
    cg,
    fisher,
    mfi,
    rsi,
    stoch,
    trix,
    ultimate_oscillator,
    williams_r,
)


@pytest.fixture(scope="module")
def long_records(ohlcv_df):
    """Convert the standard OHLCV fixture into ``list[Data]``."""
    return df_to_basemodel(ohlcv_df.reset_index())


class TestRsi:
    def test_default(self, long_records):
        result = rsi(RsiQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, RsiData) for r in result.results)
        assert result.results[0].rsi is not None

    def test_custom_length(self, long_records):
        result = rsi(RsiQueryParams(data=long_records, length=20))
        assert result.results

    def test_custom_target(self, long_records):
        result = rsi(RsiQueryParams(data=long_records, target="high"))
        assert result.results

    def test_custom_scalar(self, long_records):
        result = rsi(RsiQueryParams(data=long_records, scalar=50.0))
        assert result.results

    def test_custom_drift(self, long_records):
        result = rsi(RsiQueryParams(data=long_records, drift=2))
        assert result.results


class TestStoch:
    def test_default(self, long_records):
        result = stoch(StochQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, StochData) for r in result.results)
        first = result.results[0]
        assert first.k is not None
        assert first.d is not None

    def test_custom_fast_k(self, long_records):
        result = stoch(StochQueryParams(data=long_records, fast_k_period=10))
        assert result.results

    def test_custom_slow_d(self, long_records):
        result = stoch(StochQueryParams(data=long_records, slow_d_period=5))
        assert result.results

    def test_custom_slow_k(self, long_records):
        result = stoch(StochQueryParams(data=long_records, slow_k_period=4))
        assert result.results


class TestCci:
    def test_default(self, long_records):
        result = cci(CciQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, CciData) for r in result.results)
        assert result.results[0].cci is not None

    def test_custom_length(self, long_records):
        result = cci(CciQueryParams(data=long_records, length=20))
        assert result.results

    def test_custom_scalar(self, long_records):
        result = cci(CciQueryParams(data=long_records, scalar=0.02))
        assert result.results


class TestFisher:
    def test_default(self, long_records):
        result = fisher(FisherQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, FisherData) for r in result.results)
        assert result.results[0].fisher is not None

    def test_custom_length(self, long_records):
        result = fisher(FisherQueryParams(data=long_records, length=20))
        assert result.results

    def test_custom_signal(self, long_records):
        result = fisher(FisherQueryParams(data=long_records, signal=3))
        assert result.results

    @staticmethod
    def _run_fisher(
        dates: pd.DatetimeIndex,
        high_vals: np.ndarray,
        low_vals: np.ndarray,
        length: int,
        signal: int = 1,
    ) -> tuple[np.ndarray, np.ndarray]:
        records = [
            Data(date=d.date(), high=float(hi), low=float(lo))
            for d, hi, lo in zip(dates, high_vals, low_vals, strict=True)
        ]
        res = fisher(FisherQueryParams(data=records, length=length, signal=signal))
        return (
            np.array([r.fisher for r in res.results], dtype=float),
            np.array([r.signal for r in res.results], dtype=float),
        )

    def test_sub_0001_range_matches_ehlers_formula(self):
        # Strictly increasing hl2 = [1e-5, 2e-5, 3e-5, 4e-5], so every 2-bar
        # window has range 1e-5 (< 0.001) and normalized position +0.5.
        dates = pd.date_range("2021-01-01", periods=4, freq="D")
        base = np.array([1e-5, 2e-5, 3e-5, 4e-5])
        fisher_vals, signal_vals = self._run_fisher(
            dates, base + 1e-6, base - 1e-6, length=2, signal=1
        )
        assert len(fisher_vals) == 2

        v1 = 0.33
        fish1 = 0.5 * math.log((1.0 + v1) / (1.0 - v1))
        v2 = 0.33 + 0.67 * v1
        fish2 = 0.5 * math.log((1.0 + v2) / (1.0 - v2)) + 0.5 * fish1

        assert fisher_vals[0] == pytest.approx(fish1, rel=1e-12)
        assert signal_vals[0] == pytest.approx(0.0, abs=1e-12)
        assert fisher_vals[1] == pytest.approx(fish2, rel=1e-12)
        assert signal_vals[1] == pytest.approx(fish1, rel=1e-12)

    def test_scale_invariance_and_narrow_range_near_one(self):
        rng = np.random.default_rng(42)
        n, length = 300, 9
        close = 100.0 + np.cumsum(rng.normal(0.0, 1.0, n))
        high_vals = close + rng.uniform(0.2, 1.5, n)
        low_vals = close - rng.uniform(0.2, 1.5, n)
        dates = pd.date_range("2021-01-01", periods=n, freq="D")

        base_fisher, base_signal = self._run_fisher(dates, high_vals, low_vals, length)
        assert base_fisher[-1] == pytest.approx(-2.379427, abs=1e-6)

        for scale in (1e-4, 1e-6):
            scaled_fisher, scaled_signal = self._run_fisher(
                dates, high_vals * scale, low_vals * scale, length
            )
            np.testing.assert_allclose(
                scaled_fisher, base_fisher, rtol=1e-12, atol=1e-12
            )
            np.testing.assert_allclose(
                scaled_signal, base_signal, rtol=1e-12, atol=1e-12
            )

        # Quotes near 1.0 whose rolling hl2 range stays below 0.001.
        near_one_high = 1.0 + (high_vals - 100.0) * 1e-5
        near_one_low = 1.0 + (low_vals - 100.0) * 1e-5
        near_fisher, near_signal = self._run_fisher(
            dates, near_one_high, near_one_low, length
        )
        np.testing.assert_allclose(near_fisher, base_fisher, rtol=1e-9, atol=1e-9)
        np.testing.assert_allclose(near_signal, base_signal, rtol=1e-9, atol=1e-9)

    def test_clamping_falling_and_flat_windows(self):
        dates = pd.date_range("2021-01-01", periods=40, freq="D")

        # Monotone falling series exercises the lower clamp (v < -0.99 -> -0.999).
        falling = np.linspace(100.0, 61.0, 40)
        fall_vals, _ = self._run_fisher(dates, falling + 0.5, falling - 0.5, length=5)
        fall_small_vals, _ = self._run_fisher(
            dates, (falling + 0.5) * 1e-6, (falling - 0.5) * 1e-6, length=5
        )
        assert np.all(np.isfinite(fall_vals))
        assert fall_vals[-1] < -5.0
        np.testing.assert_allclose(fall_small_vals, fall_vals, rtol=1e-12, atol=1e-12)

        # Flat stretch (hlr == 0) followed by upward movement remains finite
        # and scale-invariant.
        flat_then_up = np.concatenate([np.full(20, 100.0), 100.0 + np.arange(1, 21)])
        flat_vals, _ = self._run_fisher(
            dates, flat_then_up + 0.5, flat_then_up - 0.5, length=5
        )
        flat_small_vals, _ = self._run_fisher(
            dates, (flat_then_up + 0.5) * 1e-6, (flat_then_up - 0.5) * 1e-6, length=5
        )
        assert np.all(np.isfinite(flat_vals))
        np.testing.assert_allclose(flat_small_vals, flat_vals, rtol=1e-12, atol=1e-12)


class TestCg:
    def test_default(self, long_records):
        result = cg(CgQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, CgData) for r in result.results)
        assert result.results[0].cg is not None

    def test_custom_length(self, long_records):
        result = cg(CgQueryParams(data=long_records, length=20))
        assert result.results


class TestWilliamsR:
    def test_default(self, long_records):
        result = williams_r(WilliamsRQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, WilliamsRData) for r in result.results)
        assert result.results[0].williams_r is not None

    def test_custom_length(self, long_records):
        result = williams_r(WilliamsRQueryParams(data=long_records, length=20))
        assert result.results


class TestMfi:
    def test_default(self, long_records):
        result = mfi(MfiQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, MfiData) for r in result.results)
        assert result.results[0].mfi is not None

    def test_custom_length(self, long_records):
        result = mfi(MfiQueryParams(data=long_records, length=20))
        assert result.results


class TestTrix:
    def test_default(self, long_records):
        result = trix(TrixQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, TrixData) for r in result.results)
        first = result.results[0]
        assert first.trix is not None
        assert first.signal is not None

    def test_custom_length(self, long_records):
        result = trix(TrixQueryParams(data=long_records, length=15))
        assert result.results

    def test_custom_signal(self, long_records):
        result = trix(TrixQueryParams(data=long_records, signal=5))
        assert result.results

    def test_custom_target(self, long_records):
        result = trix(TrixQueryParams(data=long_records, target="high"))
        assert result.results


class TestUltimateOscillator:
    def test_default(self, long_records):
        result = ultimate_oscillator(UltimateOscillatorQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, UltimateOscillatorData) for r in result.results)
        assert result.results[0].ultimate_oscillator is not None

    def test_custom_fast(self, long_records):
        result = ultimate_oscillator(
            UltimateOscillatorQueryParams(data=long_records, fast=5)
        )
        assert result.results

    def test_custom_medium(self, long_records):
        result = ultimate_oscillator(
            UltimateOscillatorQueryParams(data=long_records, medium=10)
        )
        assert result.results

    def test_custom_slow(self, long_records):
        result = ultimate_oscillator(
            UltimateOscillatorQueryParams(data=long_records, slow=20)
        )
        assert result.results

    def test_custom_fast_weight(self, long_records):
        result = ultimate_oscillator(
            UltimateOscillatorQueryParams(data=long_records, fast_weight=5.0)
        )
        assert result.results

    def test_custom_medium_weight(self, long_records):
        result = ultimate_oscillator(
            UltimateOscillatorQueryParams(data=long_records, medium_weight=3.0)
        )
        assert result.results

    def test_custom_slow_weight(self, long_records):
        result = ultimate_oscillator(
            UltimateOscillatorQueryParams(data=long_records, slow_weight=2.0)
        )
        assert result.results


class TestAwesomeOscillator:
    def test_default(self, long_records):
        result = awesome_oscillator(AwesomeOscillatorQueryParams(data=long_records))
        assert result.results
        assert all(isinstance(r, AwesomeOscillatorData) for r in result.results)
        assert result.results[0].awesome_oscillator is not None

    def test_custom_fast(self, long_records):
        result = awesome_oscillator(
            AwesomeOscillatorQueryParams(data=long_records, fast=3)
        )
        assert result.results

    def test_custom_slow(self, long_records):
        result = awesome_oscillator(
            AwesomeOscillatorQueryParams(data=long_records, slow=20)
        )
        assert result.results


class TestQueryParamModels:
    """Field-level coverage of the QueryParams classes."""

    def test_rsi_defaults(self, long_records):
        params = RsiQueryParams(data=long_records)
        assert params.length == 14
        assert params.scalar == 100.0
        assert params.drift == 1
        assert params.target == "close"

    def test_stoch_defaults(self, long_records):
        params = StochQueryParams(data=long_records)
        assert params.fast_k_period == 14
        assert params.slow_d_period == 3
        assert params.slow_k_period == 3

    def test_cci_defaults(self, long_records):
        params = CciQueryParams(data=long_records)
        assert params.length == 14
        assert params.scalar == 0.015

    def test_fisher_defaults(self, long_records):
        params = FisherQueryParams(data=long_records)
        assert params.length == 14
        assert params.signal == 1

    def test_cg_defaults(self, long_records):
        params = CgQueryParams(data=long_records)
        assert params.length == 14

    def test_williams_r_defaults(self, long_records):
        params = WilliamsRQueryParams(data=long_records)
        assert params.length == 14

    def test_mfi_defaults(self, long_records):
        params = MfiQueryParams(data=long_records)
        assert params.length == 14

    def test_trix_defaults(self, long_records):
        params = TrixQueryParams(data=long_records)
        assert params.length == 30
        assert params.signal == 9
        assert params.target == "close"

    def test_ultimate_oscillator_defaults(self, long_records):
        params = UltimateOscillatorQueryParams(data=long_records)
        assert params.fast == 7
        assert params.medium == 14
        assert params.slow == 28
        assert params.fast_weight == 4.0
        assert params.medium_weight == 2.0
        assert params.slow_weight == 1.0

    def test_awesome_oscillator_defaults(self, long_records):
        params = AwesomeOscillatorQueryParams(data=long_records)
        assert params.fast == 5
        assert params.slow == 34
