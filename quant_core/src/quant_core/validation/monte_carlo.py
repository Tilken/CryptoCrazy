"""Monte Carlo Robustness Testing (Trade-Order Bootstrap + Execution Cost/Skip Stress).

Two complementary Monte Carlo stress tests on realized strategy returns/trades:
1. **Trade-Order Resampling (500–1000 paths):** resamples trade sequences with
   replacement AND adds random execution slippage/fee jitter + 5% random missed
   trades (simulating exchange outages/unfilled orders) to estimate P5/P50/P95
   terminal return, Sharpe, and P95 Max Drawdown.
2. **Fan-Chart Equity Paths:** returns compact percentile bands (P5, P25, P50,
   P75, P95) + sample trajectories ready for visual inspection in the dashboard.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np


@dataclass
class MonteCarloResult:
    n_simulations: int = 0
    n_trades: int = 0
    original_return_pct: float = 0.0
    original_max_dd_pct: float = 0.0
    p5_return_pct: float = 0.0
    p50_return_pct: float = 0.0
    p95_return_pct: float = 0.0
    p50_max_dd_pct: float = 0.0
    p95_max_dd_pct: float = 0.0
    prob_positive: float = 0.0
    prob_ruin_25dd: float = 0.0
    passes: bool = False
    # Compact fan-chart bands (step 0..M) for interactive visualization
    fan_x: list[int] = field(default_factory=list)
    fan_p5: list[float] = field(default_factory=list)
    fan_p25: list[float] = field(default_factory=list)
    fan_p50: list[float] = field(default_factory=list)
    fan_p75: list[float] = field(default_factory=list)
    fan_p95: list[float] = field(default_factory=list)
    sample_paths: list[list[float]] = field(default_factory=list)
    terminal_returns_hist: list[float] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_simulations": self.n_simulations,
            "n_trades": self.n_trades,
            "original_return_pct": round(self.original_return_pct, 4),
            "original_max_dd_pct": round(self.original_max_dd_pct, 4),
            "p5_return_pct": round(self.p5_return_pct, 4),
            "p50_return_pct": round(self.p50_return_pct, 4),
            "p95_return_pct": round(self.p95_return_pct, 4),
            "p50_max_dd_pct": round(self.p50_max_dd_pct, 4),
            "p95_max_dd_pct": round(self.p95_max_dd_pct, 4),
            "prob_positive": round(self.prob_positive, 4),
            "prob_ruin_25dd": round(self.prob_ruin_25dd, 4),
            "passes": self.passes,
            "fan_x": self.fan_x,
            "fan_p5": self.fan_p5,
            "fan_p25": self.fan_p25,
            "fan_p50": self.fan_p50,
            "fan_p75": self.fan_p75,
            "fan_p95": self.fan_p95,
            "sample_paths": self.sample_paths,
            "terminal_returns_hist": self.terminal_returns_hist,
        }


def run_monte_carlo(
    returns_seq: Sequence[float] | np.ndarray,
    *,
    n_simulations: int = 500,
    cost_jitter_std: float = 0.0005,
    skip_prob: float = 0.05,
    max_p95_dd_pct: float = 35.0,
    min_prob_positive: float = 0.75,
    seed: int = 42,
    n_sample_paths: int = 25,
) -> MonteCarloResult:
    """Run Monte Carlo bootstrap + execution perturbation (cost jitter + trade skipping).

    Accepts either discrete trade returns or daily/bar OOS returns.
    """
    arr = np.asarray(returns_seq, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n < 10:
        return MonteCarloResult(n_simulations=0, n_trades=n, passes=False)

    orig_eq = np.cumprod(1.0 + np.clip(arr, -0.99, 10.0))
    orig_ret = float((orig_eq[-1] - 1.0) * 100.0)
    orig_peak = np.maximum.accumulate(np.maximum(orig_eq, 1e-12))
    orig_dd = float(np.max((orig_peak - orig_eq) / orig_peak) * 100.0)

    if cost_jitter_std <= 0.0:
        from ..acceleration.gpu_engine import gpu_monte_carlo_paths

        paths, max_dds = gpu_monte_carlo_paths(
            arr, n_simulations=n_simulations, skip_prob=skip_prob, seed=seed
        )
        term_rets = (paths[:, -1] - 1.0) * 100.0
    else:
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, n, size=(n_simulations, n))
        sampled = arr[idx].copy()
        if skip_prob > 0.0:
            skip_mask = rng.random((n_simulations, n)) < skip_prob
            sampled[skip_mask] = 0.0
        jitter = np.abs(rng.normal(0.0, cost_jitter_std, size=(n_simulations, n)))
        active = sampled != 0.0
        sampled[active] -= jitter[active]
        sampled = np.clip(sampled, -0.99, 10.0)
        paths = np.cumprod(1.0 + sampled, axis=1)
        peaks = np.maximum.accumulate(np.maximum(paths, 1e-12), axis=1)
        max_dds = np.max((peaks - paths) / peaks, axis=1) * 100.0
        term_rets = (paths[:, -1] - 1.0) * 100.0

    p5_ret = float(np.percentile(term_rets, 5))
    p50_ret = float(np.percentile(term_rets, 50))
    p95_ret = float(np.percentile(term_rets, 95))
    p50_dd = float(np.percentile(max_dds, 50))
    p95_dd = float(np.percentile(max_dds, 95))
    prob_pos = float(np.mean(term_rets > 0.0))
    prob_ruin = float(np.mean(max_dds >= 25.0))

    # Downsample x-axis to <= 120 points for lightweight HTML rendering
    step = max(1, n // 120)
    xs = list(range(0, n, step))
    if xs[-1] != n - 1:
        xs.append(n - 1)
    sub = paths[:, xs]

    passes = bool(prob_pos >= min_prob_positive and p5_ret > -5.0 and p95_dd <= max_p95_dd_pct)
    return MonteCarloResult(
        n_simulations=n_simulations,
        n_trades=n,
        original_return_pct=orig_ret,
        original_max_dd_pct=orig_dd,
        p5_return_pct=p5_ret,
        p50_return_pct=p50_ret,
        p95_return_pct=p95_ret,
        p50_max_dd_pct=p50_dd,
        p95_max_dd_pct=p95_dd,
        prob_positive=prob_pos,
        prob_ruin_25dd=prob_ruin,
        passes=passes,
        fan_x=xs,
        fan_p5=[round(float(v), 5) for v in np.percentile(sub, 5, axis=0)],
        fan_p25=[round(float(v), 5) for v in np.percentile(sub, 25, axis=0)],
        fan_p50=[round(float(v), 5) for v in np.percentile(sub, 50, axis=0)],
        fan_p75=[round(float(v), 5) for v in np.percentile(sub, 75, axis=0)],
        fan_p95=[round(float(v), 5) for v in np.percentile(sub, 95, axis=0)],
        sample_paths=[
            [round(float(v), 5) for v in sub[i]]
            for i in range(min(n_sample_paths, n_simulations))
        ],
        terminal_returns_hist=[round(float(v), 3) for v in term_rets],
    )
