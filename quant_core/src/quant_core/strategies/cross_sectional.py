"""Family 3: Strictly Dollar-Neutral Cross-Sectional Strategies.

Fixes the failure mode in Econofisica Week 2 where cross-sectional finalists
degenerated into long-only directional beta. Here, BOTH strategies enforce
exact dollar neutrality on every active bar:
    sum(long weights) == +0.5  and  sum(short weights) == -0.5  (gross = 1.0, net = 0.0).
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import shift_and_clip


def _align_close_matrix(panels: Mapping[str, pd.DataFrame]) -> tuple[list[str], pd.DatetimeIndex, np.ndarray]:
    syms = sorted(panels)
    if len(syms) < 4:
        return syms, pd.DatetimeIndex([], tz="UTC"), np.empty((0, 0))
    common = panels[syms[0]].index
    for s in syms[1:]:
        common = common.intersection(panels[s].index)
    common = common.sort_values()
    if len(common) < 60:
        return syms, common, np.empty((0, 0))
    mat = np.column_stack([panels[s].loc[common, "close"].to_numpy(dtype=np.float64) for s in syms])
    return syms, common, mat


def _build_neutral_weights(
    score: np.ndarray,
    vol: np.ndarray,
    k: int,
    rebalance_every: int,
    *,
    invert: bool = False,
) -> np.ndarray:
    """Rank cross-sectionally, long top-k and short bottom-k with inverse-vol leg weights."""
    n_bars, n_sym = score.shape
    k = max(1, min(int(k), n_sym // 2))
    reb = max(1, int(rebalance_every))
    raw = np.zeros((n_bars, n_sym), dtype=np.float64)
    cur = np.zeros(n_sym, dtype=np.float64)

    for i in range(n_bars):
        if i % reb == 0:
            row = score[i]
            vrow = vol[i]
            valid = np.isfinite(row) & np.isfinite(vrow) & (vrow > 1e-12)
            if int(np.sum(valid)) >= 2 * k:
                idx = np.where(valid)[0]
                order = idx[np.argsort(row[idx])]
                if invert:
                    longs, shorts = order[:k], order[-k:]
                else:
                    shorts, longs = order[:k], order[-k:]

                w = np.zeros(n_sym, dtype=np.float64)
                inv_l = 1.0 / vrow[longs]
                inv_s = 1.0 / vrow[shorts]
                w[longs] = 0.5 * (inv_l / np.sum(inv_l))
                w[shorts] = -0.5 * (inv_s / np.sum(inv_s))
                cur = w
        raw[i] = cur
    return raw


class CrossSectionalMomentumStrategy:
    """Dollar-neutral risk-adjusted cross-sectional momentum (long winners / short laggards)."""

    meta = StrategyMeta(
        name="xs_momentum_neutral",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Cross-sectional return dispersion in crypto exhibits medium-horizon persistence "
            "when normalized by realized volatility and hedged dollar-neutrally against market beta."
        ),
        free_params=("lookback", "skip_bars", "k", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "lookback": (30, 60, 120),
            "skip_bars": (0, 6),
            "k": (2, 3),
            "rebalance_every": (6, 18),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["lookback"])
        skip = int(params["skip_bars"])
        k = int(params["k"])
        reb = int(params["rebalance_every"])

        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        ret = c_df.pct_change().fillna(0.0)
        vol = ret.rolling(max(20, lb // 2), min_periods=20).std(ddof=1).to_numpy(dtype=np.float64)
        mom_raw = c_df.shift(skip).pct_change(lb).to_numpy(dtype=np.float64)
        score = mom_raw / np.where(vol > 1e-12, vol * np.sqrt(float(lb)), np.nan)

        raw_w = _build_neutral_weights(score, vol, k=k, rebalance_every=reb, invert=False)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class CrossSectionalReversalStrategy:
    """Dollar-neutral short-horizon cross-sectional mean reversion."""

    meta = StrategyMeta(
        name="xs_reversal_neutral",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Short-term cross-sectional overextensions across liquid altcoins driven by "
            "localized liquidity imbalances tend to revert relative to the basket."
        ),
        free_params=("lookback", "k", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "lookback": (6, 12, 24),
            "k": (2, 3),
            "rebalance_every": (3, 6, 12),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["lookback"])
        k = int(params["k"])
        reb = int(params["rebalance_every"])

        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        ret = c_df.pct_change().fillna(0.0)
        vol = ret.rolling(30, min_periods=20).std(ddof=1).to_numpy(dtype=np.float64)
        mom_raw = c_df.pct_change(lb).to_numpy(dtype=np.float64)
        score = mom_raw / np.where(vol > 1e-12, vol * np.sqrt(float(lb)), np.nan)

        raw_w = _build_neutral_weights(score, vol, k=k, rebalance_every=reb, invert=True)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}
