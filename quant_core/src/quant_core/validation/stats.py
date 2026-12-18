"""Multiple-testing statistics: DSR, cumulative TrialCounter, and Stationary Block Bootstrap.

All Sharpe statistics passed to DSR are strictly **per-observation** (matching
``expected_max_sharpe_h0``) so the ~16x unit mismatch that broke Econofisica v2
cannot recur. Bootstrap testing explicitly requires BOTH ``p_value < alpha`` AND
``observed_sharpe > 0`` so losing strategies can never pass as "better than random".
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import kurtosis, norm, skew

_EULER_GAMMA = 0.5772156649015329


def expected_max_sharpe_h0(n_trials: int, n_obs: int) -> float:
    """Expected max per-observation Sharpe of ``n_trials`` zero-edge strategies (Bailey & LdP 2014)."""
    if n_trials < 2 or n_obs < 2:
        return 0.0
    ln_k = math.log(float(n_trials))
    z = (
        math.sqrt(2.0 * ln_k) * (1.0 - _EULER_GAMMA / (2.0 * ln_k))
        + _EULER_GAMMA / (2.0 * math.sqrt(2.0 * ln_k))
    )
    return z / math.sqrt(float(n_obs))


def expected_max_sharpe_annualized(
    n_trials: int,
    n_obs: int,
    bars_per_year: float,
) -> float:
    return expected_max_sharpe_h0(n_trials, n_obs) * math.sqrt(max(bars_per_year, 1e-9))


def deflated_sharpe(
    sharpe_per_obs: float,
    n_obs: int,
    n_trials: int,
    *,
    ret_skew: float = 0.0,
    ret_excess_kurtosis: float = 0.0,
) -> float:
    """Deflated Sharpe Ratio in [0, 1] using strictly per-observation units."""
    if n_obs < 4 or n_trials < 1:
        return 0.0
    sr = float(sharpe_per_obs)
    if not math.isfinite(sr):
        return 0.0
    e_max = expected_max_sharpe_h0(max(int(n_trials), 1), int(n_obs))
    var_sr = (
        1.0
        + 0.5 * sr**2
        - float(ret_skew) * sr
        + (float(ret_excess_kurtosis) / 4.0) * sr**2
    ) / max(n_obs - 1, 1)
    se = math.sqrt(max(var_sr, 1e-18))
    if se < 1e-12:
        return 1.0 if sr > e_max else 0.0
    return float(np.clip(norm.cdf((sr - e_max) / se), 0.0, 1.0))


def deflated_sharpe_from_returns(
    bar_returns: np.ndarray,
    n_trials: int,
) -> float:
    """Compute DSR directly from per-bar returns including empirical skew and kurtosis."""
    r = np.asarray(bar_returns, dtype=np.float64)
    r = r[np.isfinite(r)]
    n = r.size
    if n < 10:
        return 0.0
    sd = float(np.std(r, ddof=1))
    if sd < 1e-15:
        return 0.0
    sr_obs = float(np.mean(r) / sd)
    sk = float(skew(r, bias=False)) if n >= 10 else 0.0
    ek = float(kurtosis(r, fisher=True, bias=False)) if n >= 10 else 0.0
    sk = sk if math.isfinite(sk) else 0.0
    ek = ek if math.isfinite(ek) else 0.0
    return deflated_sharpe(sr_obs, n, n_trials, ret_skew=sk, ret_excess_kurtosis=ek)


def min_sharpe_to_pass(
    n_obs: int,
    n_trials: int,
    bars_per_year: float,
    alpha: float = 0.95,
) -> float:
    if n_obs < 4:
        return float("inf")
    e_max = expected_max_sharpe_h0(max(int(n_trials), 1), int(n_obs))
    z = float(norm.ppf(alpha))
    sr = e_max
    for _ in range(64):
        se = math.sqrt(max((1.0 + 0.5 * sr**2) / max(n_obs - 1, 1), 1e-18))
        nxt = e_max + z * se
        if abs(nxt - sr) < 1e-12:
            break
        sr = nxt
    return sr * math.sqrt(max(bars_per_year, 1e-9))


@dataclass(frozen=True)
class BootstrapResult:
    observed_sharpe: float
    null_mean_sharpe: float
    null_p95_sharpe: float
    p_value: float
    n_bootstrap: int
    avg_block_len: int
    alpha: float
    significant: bool
    profitable: bool
    passes: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "observed_sharpe": round(self.observed_sharpe, 4),
            "null_mean_sharpe": round(self.null_mean_sharpe, 4),
            "null_p95_sharpe": round(self.null_p95_sharpe, 4),
            "p_value": round(self.p_value, 4),
            "n_bootstrap": self.n_bootstrap,
            "avg_block_len": self.avg_block_len,
            "alpha": self.alpha,
            "significant": self.significant,
            "profitable": self.profitable,
            "passes": self.passes,
        }


def stationary_block_bootstrap(
    bar_returns: np.ndarray,
    bars_per_year: float,
    *,
    n_bootstrap: int = 500,
    avg_block_len: int = 24,
    alpha: float = 0.05,
    seed: int = 42,
) -> BootstrapResult:
    """Politis & Romano (1994) Stationary Block Bootstrap test for H0: mean(r) <= 0.

    Preserves volatility clustering and short-horizon autocorrelation, unlike
    naive i.i.d. bar permutation. Explicitly enforces ``observed_sharpe > 0``.
    """
    r = np.asarray(bar_returns, dtype=np.float64)
    r = r[np.isfinite(r)]
    n = r.size
    if n < 20:
        return BootstrapResult(
            observed_sharpe=0.0,
            null_mean_sharpe=0.0,
            null_p95_sharpe=0.0,
            p_value=1.0,
            n_bootstrap=0,
            avg_block_len=avg_block_len,
            alpha=alpha,
            significant=False,
            profitable=False,
            passes=False,
        )

    ann = math.sqrt(max(bars_per_year, 1e-9))
    sd_obs = float(np.std(r, ddof=1))
    obs_sr = float((np.mean(r) / sd_obs) * ann) if sd_obs > 1e-15 else 0.0

    # Center under H0 (zero expected return, identical dependence & vol clustering)
    centered = r - np.mean(r)
    p_restart = 1.0 / max(float(avg_block_len), 1.0)
    rng = np.random.default_rng(seed)

    # Vectorized stationary block index matrix (n_bootstrap x n) + GPU reduction when available
    restarts = rng.random((n_bootstrap, n)) < p_restart
    restarts[:, 0] = True
    starts = rng.integers(0, n, size=(n_bootstrap, n))
    idx = np.empty((n_bootstrap, n), dtype=np.int64)
    idx[:, 0] = starts[:, 0]
    for i in range(1, n):
        idx[:, i] = np.where(restarts[:, i], starts[:, i], (idx[:, i - 1] + 1) % n)

    from ..acceleration.gpu_engine import _CUPY_AVAILABLE, _cp

    if _CUPY_AVAILABLE and _cp is not None:
        try:
            d_c = _cp.asarray(centered, dtype=_cp.float64)
            d_idx = _cp.asarray(idx)
            samples = d_c[d_idx]
            mu = _cp.mean(samples, axis=1)
            sd = _cp.std(samples, axis=1, ddof=1)
            null_srs = _cp.asnumpy(_cp.where(sd > 1e-15, (mu / sd) * ann, 0.0))
        except Exception:
            samples = centered[idx]
            mu = np.mean(samples, axis=1)
            sd = np.std(samples, axis=1, ddof=1)
            null_srs = np.where(sd > 1e-15, (mu / sd) * ann, 0.0)
    else:
        samples = centered[idx]
        mu = np.mean(samples, axis=1)
        sd = np.std(samples, axis=1, ddof=1)
        null_srs = np.where(sd > 1e-15, (mu / sd) * ann, 0.0)

    p_val = float((np.sum(null_srs >= obs_sr) + 1) / (n_bootstrap + 1))
    significant = p_val < alpha
    profitable = obs_sr > 0.0
    return BootstrapResult(
        observed_sharpe=obs_sr,
        null_mean_sharpe=float(np.mean(null_srs)),
        null_p95_sharpe=float(np.percentile(null_srs, 95)),
        p_value=p_val,
        n_bootstrap=n_bootstrap,
        avg_block_len=avg_block_len,
        alpha=alpha,
        significant=significant,
        profitable=profitable,
        passes=bool(significant and profitable),
    )


@dataclass
class TrialCounter:
    """Global cumulative hypothesis counter across families, symbols, and runs."""

    total: int = 0
    by_family: dict[str, int] = field(default_factory=dict)
    by_symbol: dict[str, int] = field(default_factory=dict)

    def add(self, n: int, *, family: str = "", symbol: str = "") -> None:
        count = int(n)
        if count <= 0:
            return
        self.total += count
        if family:
            self.by_family[family] = self.by_family.get(family, 0) + count
        if symbol:
            self.by_symbol[symbol] = self.by_symbol.get(symbol, 0) + count

    def merge(self, other: "TrialCounter") -> None:
        self.total += other.total
        for k, v in other.by_family.items():
            self.by_family[k] = self.by_family.get(k, 0) + v
        for k, v in other.by_symbol.items():
            self.by_symbol[k] = self.by_symbol.get(k, 0) + v

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "by_family": dict(sorted(self.by_family.items())),
            "by_symbol": dict(sorted(self.by_symbol.items())),
        }

    def save(self, path: Path | str) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(p)

    @classmethod
    def load(cls, path: Path | str) -> "TrialCounter":
        p = Path(path)
        if not p.exists():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        return cls(
            total=int(raw.get("total", 0)),
            by_family={str(k): int(v) for k, v in (raw.get("by_family") or {}).items()},
            by_symbol={str(k): int(v) for k, v in (raw.get("by_symbol") or {}).items()},
        )
