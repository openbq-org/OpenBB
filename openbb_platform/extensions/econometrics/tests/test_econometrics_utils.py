"""Test the econometrics utils module."""

import numpy as np
import pandas as pd
import pytest
from statsmodels.tsa.stattools import coint

from openbb_econometrics.utils import (
    get_engle_granger_two_step_cointegration_test,
    mock_multi_index_data,
)


def test_get_engle_granger_two_step_cointegration_test():
    """Compare the residual statistic and p-value with the two-series test."""
    walks = np.random.default_rng(7).standard_normal((120, 2)).cumsum(axis=0)
    x, y = pd.Series(walks[:, 0]), pd.Series(walks[:, 1])

    *_, statistic, p_value = get_engle_granger_two_step_cointegration_test(x, y)

    expected = coint(x, y, trend="c", maxlag=1, autolag=None)
    assert statistic == pytest.approx(expected.coint_t)
    assert p_value == pytest.approx(expected.pvalue)


def test_mock_multi_index_data():
    """Test the mock_multi_index_data function."""
    mi_data = mock_multi_index_data()
    assert isinstance(mi_data, pd.DataFrame)
    assert mi_data.index.nlevels == 2
