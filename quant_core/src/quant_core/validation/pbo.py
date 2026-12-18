"""Probability of Backtest Overfitting (PBO via CSCV) — Timestamp-Aligned.

Bailey, Borwein, López de Prado & Zhu (2014).
Unlike Econofisica's legacy aligner (which truncated by array length),
``align_return_series`` performs a strict UTC timestamp inner-join across all
candidate strategies/configs before running CSCV.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PBOResult:
    pbo: float
    n_combinations: int
    n_configs: int
    n_observations: int
    n_splits: int
    threshold: float
    passes: bool
    mean_is_sharpe_obs: float
    mean_oos_sharpe_obs: float
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "pbo": round(self.pbo, 4),
            "n_combinations": self.n_combinations,
            "n_configs": self.n_configs,
            "n_observations": self.n_observations,
            "n_splits": self.n_splits,
            "threshold": self.threshold,
            "passes": self.passes,
            "mean_is_sharpe_obs": round(self.mean_is_sharpe_obs, 6),
            "mean_oos_sharpe_obs": round(self.mean_oos_sharpe_obs, 6),
            "error": self.error,
        }


def align_return_series(returns_map: Mapping[str, pd.Series]) -> pd.DataFrame:
    """Strictly align candidate bar-return Series on their common UTC DatetimeIndex."""
    valid = {k: s for k, s in returns_map.items() if s is not None and len(s) >= 20}
    if len(valid) < 2:
        return pd.DataFrame()
    df = pd.concat(valid, axis=1, join="inner").sort_index()
    df = df.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return df


def _col_sharpes(M: np.ndarray) -> np.ndarray:
    means = np.mean(M, axis=0)
    stds = np.std(M, axis=0, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(stds > 1e-15, means / stds, 0.0)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


def compute_pbo(
    returns_matrix: pd.DataFrame | np.ndarray,
    *,
    n_splits: int = 10,
    threshold: float = 0.30,
    max_combinations: int = 252,
    seed: int = 42,
) -> PBOResult:
    """Compute CSCV Probability of Backtest Overfitting on a (T x N) return matrix."""
    if isinstance(returns_matrix, pd.DataFrame):
        M = returns_matrix.to_numpy(dtype=np.float64)
    else:
        M = np.asarray(returns_matrix, dtype=np.float64)

    if M.ndim != 2:
        return PBOResult(1.0, 0, 0, 0, n_splits, threshold, False, 0.0, 0.0, error="matrix must be 2D (T x N)")
    T, N = M.shape
    if N < 2:
        return PBOResult(1.0, 0, N, T, n_splits, threshold, False, 0.0, 0.0, error="PBO requires >= 2 configs")

    s = max(4, min(int(n_splits), T // 10))
    if s % 2 == 1:
        s -= 1
    if s < 4:
        return PBOResult(1.0, 0, N, T, s, threshold, False, 0.0, 0.0, error=f"insufficient T={T} for CSCV")

    M = np.nan_to_num(M, nan=0.0, posinf=0.0, neginf=0.0)
    bounds = np.linspace(0, T, s + 1).astype(int)
    blocks = [np.arange(bounds[i], bounds[i + 1]) for i in range(s)]

    combos = list(itertools.combinations(range(s), s // 2))
    if len(combos) > max_combinations:
        rng = np.random.default_rng(seed)
        chosen = sorted(rng.choice(len(combos), size=max_combinations, replace=False))
        combos = [combos[i] for i in chosen]

    logits: list[float] = []
    is_best: list[float] = []
    oos_best: list[float] = []

    for is_b in combos:
        oos_b = [b for b in range(s) if b not in is_b]
        is_rows = np.concatenate([blocks[b] for b in is_b])
        oos_rows = np.concatenate([blocks[b] for b in oos_b])

        r_is = _col_sharpes(M[is_rows, :])
        r_oos = _col_sharpes(M[oos_rows, :])

        n_star = int(np.argmax(r_is))
        is_best.append(float(r_is[n_star]))
        oos_best.append(float(r_oos[n_star]))

        order = np.argsort(np.argsort(r_oos))
        rank = int(order[n_star]) + 1
        w = min(max(rank / (N + 1.0), 1e-9), 1.0 - 1e-9)
        logits.append(math.log(w / (1.0 - w)))

    pbo = float(np.mean(np.asarray(logits) <= 0.0))
    return PBOResult(
        pbo=pbo,
        n_combinations=len(combos),
        n_configs=N,
        n_observations=T,
        n_splits=s,
        threshold=threshold,
        passes=bool(pbo < threshold),
        mean_is_sharpe_obs=float(np.mean(is_best)),
        mean_oos_sharpe_obs=float(np.mean(oos_best)),
    )
