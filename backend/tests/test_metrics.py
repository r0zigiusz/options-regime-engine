import math

import numpy as np
import pandas as pd

from app.metrics import hv, iv_at_abs_delta, iv_percentile, iv_rank, sma, trend


def test_hv_constant_growth_is_zero():
    closes = pd.Series(100 * np.exp(0.001 * np.arange(100)))
    assert abs(hv(closes, 20)) < 1e-12


def test_hv_needs_enough_history():
    assert hv(pd.Series([1.0, 2.0, 3.0]), 20) is None


def test_hv_annualization():
    rng = np.random.default_rng(0)
    r = rng.normal(0, 0.01, 5000)
    closes = pd.Series(100 * np.exp(np.cumsum(r)))
    assert math.isclose(hv(closes, 4000), 0.01 * math.sqrt(252), rel_tol=0.05)


def test_iv_rank_and_percentile():
    iv = pd.Series(np.linspace(0.10, 0.30, 100))
    assert math.isclose(iv_rank(iv, 0.20), 50.0)
    assert math.isclose(iv_rank(iv, 0.40), 100.0)         # current value extends the range
    assert 49 <= iv_percentile(iv, 0.20) <= 51
    assert iv_rank(iv.iloc[:30], 0.20) is None  # < 60 observations


def test_trend_classification():
    assert trend(110, 105, 100, 0.01) == "BULL"
    assert trend(90, 95, 100, -0.01) == "BEAR"
    assert trend(100, 105, 100, 0.01) == "NEUTRAL"
    assert trend(None, 1, 1, 0) == "UNKNOWN"
    assert sma(pd.Series([1.0, 2.0, 3.0]), 3) == 2.0


def test_iv_interpolation_no_extrapolation():
    pts = [(0.10, 0.30), (0.20, 0.26), (0.40, 0.22)]
    assert math.isclose(iv_at_abs_delta(pts, 0.25), 0.25)
    assert iv_at_abs_delta(pts, 0.05) is None
    assert iv_at_abs_delta([(0.2, 0.3)], 0.25) is None
