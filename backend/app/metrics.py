"""Pure math, no I/O: HV, IVR, IVP, MA, trend, skew interpolation."""
import math

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def hv(closes: pd.Series, window: int) -> float | None:
    """Annualized close-to-close realized volatility from log returns."""
    if len(closes) < window + 1:
        return None
    r = np.log(closes / closes.shift(1)).dropna().iloc[-window:]
    return float(r.std(ddof=1) * math.sqrt(TRADING_DAYS))


def iv_rank(iv: pd.Series, current: float, lookback: int = TRADING_DAYS) -> float | None:
    s = iv.iloc[-lookback:]
    if len(s) < 60 or current is None:
        return None
    lo, hi = float(s.min()), float(s.max())
    lo, hi = min(lo, current), max(hi, current)
    if hi - lo < 1e-9:
        return 50.0
    return float((current - lo) / (hi - lo) * 100)


def iv_percentile(iv: pd.Series, current: float, lookback: int = TRADING_DAYS) -> float | None:
    s = iv.iloc[-lookback:]
    if len(s) < 60 or current is None:
        return None
    return float((s < current).mean() * 100)


def sma(closes: pd.Series, n: int) -> float | None:
    if len(closes) < n:
        return None
    return float(closes.iloc[-n:].mean())


def ma_slope(closes: pd.Series, n: int = 50, lag: int = 10) -> float | None:
    """Relative change of MA(n) over `lag` sessions."""
    if len(closes) < n + lag:
        return None
    ma = closes.rolling(n).mean()
    prev = ma.iloc[-1 - lag]
    return float(ma.iloc[-1] / prev - 1)


def trend(spot: float | None, ma50: float | None, ma200: float | None, slope50: float | None) -> str:
    if None in (spot, ma50, ma200):
        return "UNKNOWN"
    if spot > ma50 > ma200 and (slope50 or 0) > 0:
        return "BULL"
    if spot < ma50 < ma200 and (slope50 or 0) < 0:
        return "BEAR"
    return "NEUTRAL"


def iv_at_abs_delta(points: list[tuple[float, float]], target: float = 0.25) -> float | None:
    """points: [(abs_delta, iv)]. Linear interpolation of IV at a given |delta|.
    No extrapolation: returns None when the target is outside the sampled range."""
    pts = sorted((d, v) for d, v in points if d is not None and v is not None and 0 < d < 1)
    if len(pts) < 2:
        return None
    ds = np.array([p[0] for p in pts])
    vs = np.array([p[1] for p in pts])
    if target < ds.min() or target > ds.max():
        return None
    return float(np.interp(target, ds, vs))
