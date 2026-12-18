"""True Walk-Forward Analysis (WFA) with Purge Gap and Pure Stitched OOS Equity.

Unlike Econofisica's legacy WFM (which re-evaluated an already-selected genome
in-sample), this WFA selects the best parameter configuration **strictly inside
each training fold** (respecting a purge gap before the test fold), then
evaluates that chosen configuration on the unseen OOS test fold.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class WalkForwardConfig:
    n_windows: int = 5
    train_ratio: float = 0.60      # initial training fraction (anchored/rolling)
    anchored: bool = True          # anchored expanding window by default
    purge_bars: int = 12           # bars dropped between train end and test start
    min_positive_windows_ratio: float = 0.60
    min_oos_sharpe: float = 0.0
    min_trades_per_window: int = 5


@dataclass(frozen=True)
class WalkForwardFoldResult:
    fold_id: int
    train_start: str
    train_end: str
    test_start: str
    test_end: str
    selected_config_id: str
    is_sharpe: float
    oos_sharpe: float
    oos_return_pct: float
    oos_max_dd_pct: float
    oos_active_bars: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "fold_id": self.fold_id,
            "train_start": self.train_start,
            "train_end": self.train_end,
            "test_start": self.test_start,
            "test_end": self.test_end,
            "selected_config_id": self.selected_config_id,
            "is_sharpe": round(self.is_sharpe, 4),
            "oos_sharpe": round(self.oos_sharpe, 4),
            "oos_return_pct": round(self.oos_return_pct, 4),
            "oos_max_dd_pct": round(self.oos_max_dd_pct, 4),
            "oos_active_bars": self.oos_active_bars,
        }


@dataclass
class WalkForwardResult:
    folds: list[WalkForwardFoldResult] = field(default_factory=list)
    stitched_oos_returns: pd.Series | None = field(default=None, repr=False)
    stitched_oos_sharpe: float = 0.0
    stitched_oos_sharpe_obs: float = 0.0
    stitched_oos_return_pct: float = 0.0
    stitched_oos_max_dd_pct: float = 0.0
    mean_is_sharpe: float = 0.0
    mean_oos_sharpe: float = 0.0
    positive_windows_ratio: float = 0.0
    efficiency_ratio: float = 0.0  # mean_oos_sharpe / max(mean_is_sharpe, eps)
    passes: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_folds": len(self.folds),
            "stitched_oos_sharpe": round(self.stitched_oos_sharpe, 4),
            "stitched_oos_sharpe_obs": round(self.stitched_oos_sharpe_obs, 6),
            "stitched_oos_return_pct": round(self.stitched_oos_return_pct, 4),
            "stitched_oos_max_dd_pct": round(self.stitched_oos_max_dd_pct, 4),
            "mean_is_sharpe": round(self.mean_is_sharpe, 4),
            "mean_oos_sharpe": round(self.mean_oos_sharpe, 4),
            "positive_windows_ratio": round(self.positive_windows_ratio, 4),
            "efficiency_ratio": round(self.efficiency_ratio, 4),
            "passes": self.passes,
            "error": self.error,
            "folds": [f.to_dict() for f in self.folds],
        }


def _slice_sharpe(arr: np.ndarray, ann: float) -> float:
    if arr.size < 5:
        return -1e9
    sd = float(np.std(arr, ddof=1))
    if sd < 1e-15:
        return 0.0
    return float((np.mean(arr) / sd) * ann)


def _slice_dd(arr: np.ndarray) -> float:
    if arr.size < 2:
        return 0.0
    eq = np.cumprod(1.0 + np.clip(arr, -0.999, 10.0))
    peak = np.maximum.accumulate(np.maximum(eq, 1e-12))
    return float(np.max((peak - eq) / peak) * 100.0)


def run_walk_forward(
    returns_df: pd.DataFrame,
    bars_per_year: float,
    *,
    config: WalkForwardConfig = WalkForwardConfig(),
    trade_counts_map: Mapping[str, int] | None = None,
    min_total_trades_for_selection: int = 10,
) -> WalkForwardResult:
    """Run true Walk-Forward Analysis over a causal (T x N) candidate bar-returns matrix.

    Each column of ``returns_df`` is one parameter configuration of a strategy
    whose causality has already been verified. On each fold, selection occurs
    strictly on ``[train_start, train_end - purge_bars)`` and evaluation runs
    strictly on ``[test_start, test_end)``.
    """
    if returns_df is None or returns_df.empty or returns_df.shape[1] < 1:
        return WalkForwardResult(error="empty returns matrix")

    T, N = returns_df.shape
    n_win = max(2, int(config.n_windows))
    init_train = int(T * config.train_ratio)
    remaining = T - init_train
    test_len = remaining // n_win
    if init_train < 60 or test_len < 20:
        return WalkForwardResult(
            error=f"insufficient length T={T} for {n_win} WF windows (init_train={init_train}, test_len={test_len})"
        )

    cols = list(returns_df.columns)
    eligible_mask = np.ones(N, dtype=bool)
    if trade_counts_map:
        for j, col in enumerate(cols):
            if trade_counts_map.get(col, 0) < min_total_trades_for_selection:
                eligible_mask[j] = False
        if not np.any(eligible_mask):
            eligible_mask[:] = True

    M = returns_df.to_numpy(dtype=np.float64)
    idx = returns_df.index
    ann = math.sqrt(max(bars_per_year, 1e-9))

    folds: list[WalkForwardFoldResult] = []
    oos_chunks: list[pd.Series] = []
    rolling_window_len = init_train

    for w in range(n_win):
        test_start = init_train + w * test_len
        test_end = T if w == n_win - 1 else (test_start + test_len)
        train_end = max(30, test_start - config.purge_bars)
        train_start = 0 if config.anchored else max(0, train_end - rolling_window_len)
        if train_end - train_start < 40:
            continue

        train_slice = M[train_start:train_end, :]
        # Select strictly on training slice
        best_j = -1
        best_is_sr = -1e18
        for j in range(N):
            if not eligible_mask[j]:
                continue
            r_tr = train_slice[:, j]
            if np.count_nonzero(r_tr) < 10:
                continue
            sr = _slice_sharpe(r_tr, ann)
            if sr > best_is_sr:
                best_is_sr = sr
                best_j = j

        if best_j < 0:
            best_j = 0
            best_is_sr = _slice_sharpe(train_slice[:, 0], ann)

        oos_arr = M[test_start:test_end, best_j]
        oos_sr = _slice_sharpe(oos_arr, ann)
        oos_eq = np.cumprod(1.0 + np.clip(oos_arr, -0.999, 10.0))
        oos_ret = float((oos_eq[-1] - 1.0) * 100.0) if oos_eq.size else 0.0
        oos_dd = _slice_dd(oos_arr)

        folds.append(
            WalkForwardFoldResult(
                fold_id=w,
                train_start=idx[train_start].strftime("%Y-%m-%dT%H:%MZ"),
                train_end=idx[train_end - 1].strftime("%Y-%m-%dT%H:%MZ"),
                test_start=idx[test_start].strftime("%Y-%m-%dT%H:%MZ"),
                test_end=idx[test_end - 1].strftime("%Y-%m-%dT%H:%MZ"),
                selected_config_id=str(cols[best_j]),
                is_sharpe=float(best_is_sr),
                oos_sharpe=float(oos_sr),
                oos_return_pct=oos_ret,
                oos_max_dd_pct=oos_dd,
                oos_active_bars=int(np.count_nonzero(oos_arr)),
            )
        )
        oos_chunks.append(pd.Series(oos_arr, index=idx[test_start:test_end], name="wfa_oos_return"))

    if not folds:
        return WalkForwardResult(error="no valid walk-forward folds produced")

    stitched = pd.concat(oos_chunks, axis=0)
    st_arr = stitched.to_numpy(dtype=np.float64)
    sd = float(np.std(st_arr, ddof=1)) if st_arr.size > 1 else 0.0
    sr_obs = float(np.mean(st_arr) / sd) if sd > 1e-15 else 0.0
    st_sr = sr_obs * ann
    st_eq = np.cumprod(1.0 + np.clip(st_arr, -0.999, 10.0))
    st_ret = float((st_eq[-1] - 1.0) * 100.0)
    st_dd = _slice_dd(st_arr)

    mean_is = float(np.mean([f.is_sharpe for f in folds]))
    mean_oos = float(np.mean([f.oos_sharpe for f in folds]))
    pos_ratio = float(np.mean([f.oos_return_pct > 0.0 for f in folds]))
    eff = (mean_oos / mean_is) if mean_is > 1e-6 else 0.0

    passes = bool(
        pos_ratio >= config.min_positive_windows_ratio
        and st_sr >= config.min_oos_sharpe
        and st_ret > 0.0
    )

    return WalkForwardResult(
        folds=folds,
        stitched_oos_returns=stitched,
        stitched_oos_sharpe=st_sr,
        stitched_oos_sharpe_obs=sr_obs,
        stitched_oos_return_pct=st_ret,
        stitched_oos_max_dd_pct=st_dd,
        mean_is_sharpe=mean_is,
        mean_oos_sharpe=mean_oos,
        positive_windows_ratio=pos_ratio,
        efficiency_ratio=eff,
        passes=passes,
    )
