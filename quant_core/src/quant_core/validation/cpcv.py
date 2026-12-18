"""True Combinatorial Purged Cross-Validation (CPCV) with Purge and Embargo.

Fixes the bug in Econofisica's ``cpcv_alt.py`` where ``train_ranges`` were never
used for parameter selection. Here, every combinatorial path selects the best
config strictly on the purged+embargoed training blocks and scores it on the
unseen OOS test blocks.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CPCVConfig:
    n_splits: int = 8
    n_test_splits: int = 2     # C(8, 2) = 28 combinatorial paths
    purge_bars: int = 12
    embargo_bars: int = 6
    min_positive_paths_ratio: float = 0.65
    max_paths: int = 60
    seed: int = 42


@dataclass(frozen=True)
class CPCVResult:
    n_paths: int
    mean_oos_sharpe: float
    p10_oos_sharpe: float
    median_oos_sharpe: float
    positive_paths_ratio: float
    mean_oos_return_pct: float
    passes: bool
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_paths": self.n_paths,
            "mean_oos_sharpe": round(self.mean_oos_sharpe, 4),
            "p10_oos_sharpe": round(self.p10_oos_sharpe, 4),
            "median_oos_sharpe": round(self.median_oos_sharpe, 4),
            "positive_paths_ratio": round(self.positive_paths_ratio, 4),
            "mean_oos_return_pct": round(self.mean_oos_return_pct, 4),
            "passes": self.passes,
            "error": self.error,
        }


def run_cpcv(
    returns_df: pd.DataFrame,
    bars_per_year: float,
    *,
    config: CPCVConfig = CPCVConfig(),
) -> CPCVResult:
    """Execute true CPCV over a causal (T x N) candidate returns matrix."""
    if returns_df is None or returns_df.empty:
        return CPCVResult(0, 0.0, 0.0, 0.0, 0.0, 0.0, False, error="empty returns matrix")

    T, N = returns_df.shape
    k = max(4, min(int(config.n_splits), T // 40))
    p = max(1, min(int(config.n_test_splits), k - 2))
    if T < k * 25:
        return CPCVResult(0, 0.0, 0.0, 0.0, 0.0, 0.0, False, error=f"T={T} too short for CPCV(k={k})")

    M = returns_df.to_numpy(dtype=np.float64)
    ann = math.sqrt(max(bars_per_year, 1e-9))

    bounds = np.linspace(0, T, k + 1).astype(int)
    block_ranges = [(int(bounds[i]), int(bounds[i + 1])) for i in range(k)]

    combos = list(itertools.combinations(range(k), p))
    if len(combos) > config.max_paths:
        rng = np.random.default_rng(config.seed)
        chosen = sorted(rng.choice(len(combos), size=config.max_paths, replace=False))
        combos = [combos[i] for i in chosen]

    oos_sharpes: list[float] = []
    oos_rets: list[float] = []

    for test_blocks in combos:
        train_mask = np.ones(T, dtype=bool)
        oos_mask = np.zeros(T, dtype=bool)
        for tb in test_blocks:
            s, e = block_ranges[tb]
            oos_mask[s:e] = True
            # Purge before test block and embargo after test block
            p_start = max(0, s - config.purge_bars)
            e_end = min(T, e + config.embargo_bars)
            train_mask[p_start:e_end] = False

        if np.sum(train_mask) < 40 or np.sum(oos_mask) < 20:
            continue

        tr = M[train_mask, :]
        oo = M[oos_mask, :]
        tr_sd = np.std(tr, axis=0, ddof=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            tr_sr = np.where(tr_sd > 1e-15, np.mean(tr, axis=0) / tr_sd, -1e9)
        tr_sr = np.nan_to_num(tr_sr, nan=-1e9, posinf=-1e9, neginf=-1e9)
        best_j = int(np.argmax(tr_sr))

        r_oos = oo[:, best_j]
        sd_o = float(np.std(r_oos, ddof=1))
        sr_o = float((np.mean(r_oos) / sd_o) * ann) if sd_o > 1e-15 else 0.0
        eq_o = np.cumprod(1.0 + np.clip(r_oos, -0.999, 10.0))
        ret_o = float((eq_o[-1] - 1.0) * 100.0)

        oos_sharpes.append(sr_o)
        oos_rets.append(ret_o)

    if not oos_sharpes:
        return CPCVResult(0, 0.0, 0.0, 0.0, 0.0, 0.0, False, error="no valid CPCV paths")

    arr_sr = np.asarray(oos_sharpes, dtype=np.float64)
    arr_ret = np.asarray(oos_rets, dtype=np.float64)
    pos_ratio = float(np.mean(arr_ret > 0.0))
    p10 = float(np.percentile(arr_sr, 10))
    mean_sr = float(np.mean(arr_sr))
    passes = bool(pos_ratio >= config.min_positive_paths_ratio and mean_sr > 0.0)

    return CPCVResult(
        n_paths=len(oos_sharpes),
        mean_oos_sharpe=mean_sr,
        p10_oos_sharpe=p10,
        median_oos_sharpe=float(np.median(arr_sr)),
        positive_paths_ratio=pos_ratio,
        mean_oos_return_pct=float(np.mean(arr_ret)),
        passes=passes,
    )
