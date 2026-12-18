"""Strictly causal market regime classifier (Bull / Bear / Sideways) and breakdown."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from ..domain.market_data import Timeframe

REGIME_LABELS: tuple[str, ...] = ("bull", "bear", "sideways")


@dataclass(frozen=True)
class RegimeMetrics:
    regime: str
    n_bars: int
    fraction_of_time: float
    total_return_pct: float
    sharpe: float
    max_drawdown_pct: float
    win_rate_bars: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "regime": self.regime,
            "n_bars": self.n_bars,
            "fraction_of_time": round(self.fraction_of_time, 4),
            "total_return_pct": round(self.total_return_pct, 4),
            "sharpe": round(self.sharpe, 4),
            "max_drawdown_pct": round(self.max_drawdown_pct, 4),
            "win_rate_bars": round(self.win_rate_bars, 4),
        }


def classify_regimes(
    close: pd.Series,
    timeframe: Timeframe | str = "4h",
    *,
    trend_days: float = 30.0,
    z_threshold: float = 0.75,
) -> pd.Series:
    """Classify each bar causally into ``bull``, ``bear``, or ``sideways``.

    Definition (strictly causal, shifted by 1 bar so bar ``t`` uses data <= ``t-1``):
      * Compute rolling ``trend_days`` return ``R_t = close[t]/close[t-W] - 1``
        and rolling realized volatility ``vol_t = std(ret, W) * sqrt(W)``.
      * Compute volatility-normalized trend t-statistic ``trend_z = R_t / vol_t``.
      * ``bull``     if ``trend_z > +z_threshold`` and ``close > ema(W)``
      * ``bear``     if ``trend_z < -z_threshold`` and ``close < ema(W)``
      * ``sideways`` otherwise.
    """
    tf = Timeframe.parse(timeframe)
    bars_per_day = max(1.0, 86_400.0 / max(tf.seconds, 60))
    w = max(10, int(round(trend_days * bars_per_day)))

    c = close.astype(np.float64)
    ret = c.pct_change().fillna(0.0)
    roll_ret = c.pct_change(w)
    roll_vol = ret.rolling(w, min_periods=w).std(ddof=1) * np.sqrt(float(w))
    trend_z = roll_ret / roll_vol.replace(0.0, np.nan)
    ema_slow = c.ewm(span=w, adjust=False, min_periods=w).mean()

    raw = pd.Series("sideways", index=c.index, dtype="object")
    bull_mask = (trend_z > z_threshold) & (c > ema_slow)
    bear_mask = (trend_z < -z_threshold) & (c < ema_slow)
    raw = raw.mask(bull_mask, "bull")
    raw = raw.mask(bear_mask, "bear")

    # Shift by 1 bar so regime label at bar t is 100% known before bar t opens
    causal = raw.shift(1).fillna("sideways")
    causal.name = "regime"
    return causal


def compute_regime_breakdown(
    bar_returns: pd.Series,
    regimes: pd.Series,
    bars_per_year: float,
) -> dict[str, RegimeMetrics]:
    """Compute return, Sharpe, and max drawdown segmented by Bull / Bear / Sideways."""
    aligned_r, aligned_reg = bar_returns.align(regimes, join="inner")
    total_bars = max(1, len(aligned_r))
    out: dict[str, RegimeMetrics] = {}

    for label in REGIME_LABELS:
        sub = aligned_r[aligned_reg == label].to_numpy(dtype=np.float64)
        n = int(sub.size)
        if n < 2:
            out[label] = RegimeMetrics(
                regime=label,
                n_bars=n,
                fraction_of_time=n / total_bars,
                total_return_pct=0.0,
                sharpe=0.0,
                max_drawdown_pct=0.0,
                win_rate_bars=0.0,
            )
            continue

        eq = np.cumprod(1.0 + np.clip(sub, -0.999, 10.0))
        tot_ret = float((eq[-1] - 1.0) * 100.0)
        sd = float(np.std(sub, ddof=1))
        mean = float(np.mean(sub))
        sharpe = (mean / sd * np.sqrt(bars_per_year)) if sd > 1e-15 else 0.0
        peak = np.maximum.accumulate(eq)
        dd = float(np.max((peak - eq) / np.maximum(peak, 1e-12)) * 100.0)
        active = sub[sub != 0.0]
        wr = float(np.mean(active > 0.0)) if active.size > 0 else 0.0

        out[label] = RegimeMetrics(
            regime=label,
            n_bars=n,
            fraction_of_time=n / total_bars,
            total_return_pct=tot_ret,
            sharpe=float(sharpe),
            max_drawdown_pct=dd,
            win_rate_bars=wr,
        )
    return out
