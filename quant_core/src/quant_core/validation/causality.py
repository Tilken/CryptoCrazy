"""Automated Look-Ahead Bias Detector via Temporal Truncation Invariance.

Every strategy (hand-written or AI-generated) MUST pass this gate before
validation metrics are trusted.

Mathematical property tested:
    For any interior cutoff t < T:
        signals(data[:t])[:t] == signals(data[:T])[:t]

If hiding future bars changes ANY historical signal (caused by ``shift(-1)``,
``bfill()``, ``rolling(..., center=True)``, global mean/std scaling, full-sample
PCA/clustering, etc.), causality fails immediately.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

import numpy as np
import pandas as pd


class CausalityViolation(RuntimeError):
    """Raised when a strategy leaks future data into historical signals."""


@dataclass(frozen=True)
class CausalityReport:
    is_causal: bool
    n_checkpoints: int
    max_abs_diff: float
    first_violation_cutoff: int | None = None
    first_violation_bar: int | None = None
    detail: str = "OK"

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_causal": self.is_causal,
            "n_checkpoints": self.n_checkpoints,
            "max_abs_diff": round(self.max_abs_diff, 12),
            "first_violation_cutoff": self.first_violation_cutoff,
            "first_violation_bar": self.first_violation_bar,
            "detail": self.detail,
        }


def _common_index(data: Mapping[str, pd.DataFrame]) -> pd.DatetimeIndex | None:
    if not data:
        return None
    vals = list(data.values())
    idx = vals[0].index
    for v in vals[1:]:
        idx = idx.intersection(v.index)
    return idx.sort_values()


def _slice_input(data: pd.DataFrame | Mapping[str, pd.DataFrame], cutoff: int):
    if isinstance(data, pd.DataFrame):
        return data.iloc[:cutoff].copy()
    common = _common_index(data)
    if common is not None and len(common) >= cutoff > 0:
        ts_cut = common[cutoff - 1]
        return {k: v.loc[v.index <= ts_cut].copy() for k, v in data.items()}
    return {k: v.iloc[:cutoff].copy() for k, v in data.items()}


def _input_length(data: pd.DataFrame | Mapping[str, pd.DataFrame]) -> int:
    if isinstance(data, pd.DataFrame):
        return len(data)
    if not data:
        return 0
    common = _common_index(data)
    if common is not None and len(common) > 0:
        return len(common)
    return min(len(v) for v in data.values())


def _compare_outputs(
    full_out: pd.Series | Mapping[str, pd.Series],
    trunc_out: pd.Series | Mapping[str, pd.Series],
    cutoff: int,
    atol: float,
) -> tuple[bool, float, int | None]:
    if isinstance(full_out, pd.Series):
        assert isinstance(trunc_out, pd.Series)
        if len(trunc_out) == 0:
            return False, float("inf"), 0
        if isinstance(full_out.index, pd.DatetimeIndex) and isinstance(trunc_out.index, pd.DatetimeIndex):
            common_idx = full_out.index.intersection(trunc_out.index)
            if len(common_idx) < min(len(trunc_out), cutoff):
                return False, float("inf"), 0
            a = np.nan_to_num(full_out.loc[common_idx].to_numpy(dtype=np.float64), nan=0.0)
            b = np.nan_to_num(trunc_out.loc[common_idx].to_numpy(dtype=np.float64), nan=0.0)
        else:
            a = np.nan_to_num(full_out.iloc[:cutoff].to_numpy(dtype=np.float64), nan=0.0)
            b = np.nan_to_num(trunc_out.iloc[:cutoff].to_numpy(dtype=np.float64), nan=0.0)
        if a.shape != b.shape:
            return False, float("inf"), 0
        diff = np.abs(a - b)
        max_d = float(np.max(diff)) if diff.size else 0.0
        if max_d > atol:
            bad = int(np.argmax(diff > atol))
            return False, max_d, bad
        return True, max_d, None

    # Mapping[str, pd.Series] (cross-sectional)
    assert isinstance(trunc_out, Mapping)
    worst = 0.0
    for k in full_out:
        if k not in trunc_out:
            return False, float("inf"), 0
        ok, d, bar = _compare_outputs(full_out[k], trunc_out[k], cutoff, atol)
        worst = max(worst, d)
        if not ok:
            return False, worst, bar
    return True, worst, None


def check_signal_causality(
    signal_fn: Callable[[Any, Mapping[str, Any]], Any],
    data: pd.DataFrame | Mapping[str, pd.DataFrame],
    params: Mapping[str, Any],
    *,
    n_checkpoints: int = 4,
    atol: float = 1e-10,
    strict: bool = False,
) -> CausalityReport:
    """Verify strict causality by comparing full-series signals against truncated prefixes."""
    n = _input_length(data)
    if n < 60:
        return CausalityReport(
            is_causal=True,
            n_checkpoints=0,
            max_abs_diff=0.0,
            detail=f"skipped (n={n} < 60)",
        )

    full_out = signal_fn(data, params)
    fracs = np.linspace(0.40, 0.85, max(1, n_checkpoints))
    cutoffs = sorted({int(n * f) for f in fracs if 30 < int(n * f) < n})

    max_diff = 0.0
    for cutoff in cutoffs:
        sub = _slice_input(data, cutoff)
        trunc_out = signal_fn(sub, params)
        ok, d, bad_bar = _compare_outputs(full_out, trunc_out, cutoff, atol)
        max_diff = max(max_diff, d)
        if not ok:
            msg = (
                f"Look-ahead bias detected at cutoff={cutoff} (bar={bad_bar}, "
                f"max_abs_diff={d:.3e} > atol={atol:.1e})"
            )
            if strict:
                raise CausalityViolation(msg)
            return CausalityReport(
                is_causal=False,
                n_checkpoints=len(cutoffs),
                max_abs_diff=max_diff,
                first_violation_cutoff=cutoff,
                first_violation_bar=bad_bar,
                detail=msg,
            )

    return CausalityReport(
        is_causal=True,
        n_checkpoints=len(cutoffs),
        max_abs_diff=max_diff,
        detail="causal (truncation invariance verified)",
    )
