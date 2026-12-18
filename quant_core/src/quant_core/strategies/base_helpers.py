"""Shared causal helpers for all deterministic strategies."""

from __future__ import annotations

import numpy as np
import pandas as pd


def shift_and_clip(
    raw_position: np.ndarray | pd.Series,
    index: pd.DatetimeIndex,
    *,
    max_abs: float = 1.0,
) -> pd.Series:
    """Apply the single mandatory 1-bar causal execution lag and clip to [-max_abs, +max_abs].

    ``raw_position[i]`` is computed using data up to the close of bar ``i``.
    The returned Series places that decision on bar ``i + 1`` so bar ``i + 1``'s
    return is earned with zero look-ahead bias.
    """
    arr = np.asarray(raw_position, dtype=np.float64)
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    out = np.zeros(len(index), dtype=np.float64)
    m = min(len(index) - 1, arr.size)
    if m > 0:
        out[1 : m + 1] = np.clip(arr[:m], -max_abs, max_abs)
    return pd.Series(out, index=index, dtype=np.float64, name="position")


def infer_bars_per_year(index: pd.DatetimeIndex, trading_days_per_year: float = 365.0) -> float:
    """Causally infer bars/year from median bar spacing (fallback 2190 for 4h)."""
    if len(index) < 3:
        return 2190.0
    diffs_s = np.diff(index.as_unit("ns").asi8[: min(len(index), 200)]) / 1e9
    med_s = float(np.median(diffs_s[diffs_s > 0])) if np.any(diffs_s > 0) else 14_400.0
    return (trading_days_per_year * 86_400.0) / max(med_s, 60.0)


def causal_vol_scale(
    close: pd.Series,
    vol_window: int = 30,
    *,
    target_ann_vol: float = 0.25,
    max_scale: float = 1.0,
    trading_days_per_year: float = 365.0,
) -> np.ndarray:
    """Compute causal inverse-volatility position scale capped in [0, max_scale]."""
    bars_yr = infer_bars_per_year(close.index, trading_days_per_year)
    ret = close.astype(np.float64).pct_change().fillna(0.0)
    roll_sd = ret.rolling(int(vol_window), min_periods=int(vol_window)).std(ddof=1)
    ann_vol = roll_sd.to_numpy(dtype=np.float64) * np.sqrt(bars_yr)
    with np.errstate(divide="ignore", invalid="ignore"):
        scale = float(target_ann_vol) / ann_vol
    return np.clip(np.nan_to_num(scale, nan=0.0, posinf=0.0, neginf=0.0), 0.0, float(max_scale))
