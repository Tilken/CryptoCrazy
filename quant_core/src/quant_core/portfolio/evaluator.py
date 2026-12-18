"""Multi-Strategy Portfolio Evaluation: Real Correlations, MRC, and Volatility Targeting."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .allocator import (
    allocate_equal,
    allocate_hrp,
    allocate_inverse_vol,
    allocate_risk_parity,
)


@dataclass
class PortfolioEvaluation:
    method: str
    selected_strategies: list[str]
    weights: dict[str, float]
    marginal_risk_contrib_pct: dict[str, float]
    correlation_matrix: dict[str, dict[str, float]]
    mean_pairwise_corr: float
    diversification_ratio: float
    n_days: int
    total_return_pct: float
    cagr_pct: float
    annual_vol_pct: float
    sharpe: float
    sortino: float
    max_drawdown_pct: float
    calmar: float
    target_vol_applied: float | None = None
    daily_returns: pd.Series | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "selected_strategies": self.selected_strategies,
            "weights": {k: round(v, 4) for k, v in self.weights.items()},
            "marginal_risk_contrib_pct": {k: round(v, 2) for k, v in self.marginal_risk_contrib_pct.items()},
            "mean_pairwise_corr": round(self.mean_pairwise_corr, 4),
            "diversification_ratio": round(self.diversification_ratio, 4),
            "n_days": self.n_days,
            "total_return_pct": round(self.total_return_pct, 4),
            "cagr_pct": round(self.cagr_pct, 4),
            "annual_vol_pct": round(self.annual_vol_pct, 4),
            "sharpe": round(self.sharpe, 4),
            "sortino": round(self.sortino, 4),
            "max_drawdown_pct": round(self.max_drawdown_pct, 4),
            "calmar": round(self.calmar, 4),
            "target_vol_applied": self.target_vol_applied,
            "correlation_matrix": {
                r: {c: round(v, 4) for c, v in row.items()}
                for r, row in self.correlation_matrix.items()
            },
        }


def align_strategy_returns_daily(
    strategy_returns: Mapping[str, pd.Series],
    *,
    min_overlap_days: int = 30,
) -> pd.DataFrame:
    """Resample heterogeneous strategy return streams (1h/4h/8h/1d) to UTC daily compounded returns."""
    daily_map: dict[str, pd.Series] = {}
    for name, s in strategy_returns.items():
        if s is None or len(s) < 10:
            continue
        ser = s.astype(np.float64).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        if not isinstance(ser.index, pd.DatetimeIndex):
            continue
        if ser.index.tz is None:
            ser.index = ser.index.tz_localize("UTC")
        else:
            ser.index = ser.index.tz_convert("UTC")
        daily = (1.0 + ser).resample("1D").prod() - 1.0
        daily = daily.dropna()
        if len(daily) >= min_overlap_days:
            daily_map[name] = daily

    if not daily_map:
        return pd.DataFrame()
    df = pd.concat(daily_map, axis=1, join="inner").sort_index()
    return df.fillna(0.0)


def compute_marginal_risk_contributions(
    returns_df: pd.DataFrame,
    weights: Mapping[str, float],
) -> dict[str, float]:
    """Exact Euler percentage risk contribution of each strategy (sums to 100%)."""
    cols = list(returns_df.columns)
    if not cols:
        return {}
    w = np.array([float(weights.get(c, 0.0)) for c in cols], dtype=np.float64)
    cov = np.nan_to_num(returns_df.cov().to_numpy(dtype=np.float64), nan=0.0)
    port_var = float(w @ cov @ w)
    if port_var <= 1e-18:
        return {c: 100.0 / len(cols) for c in cols}
    mrc = w * (cov @ w)
    pct = (mrc / port_var) * 100.0
    return {cols[i]: float(pct[i]) for i in range(len(cols))}


def apply_portfolio_vol_target(
    daily_returns: pd.Series,
    *,
    target_ann_vol: float = 0.15,
    vol_lookback_days: int = 30,
    max_leverage: float = 2.0,
    trading_days_per_year: float = 365.0,
) -> pd.Series:
    """Strictly causal portfolio-level volatility targeting (lagged by 1 day)."""
    r = daily_returns.astype(np.float64)
    roll_vol = r.rolling(vol_lookback_days, min_periods=max(10, vol_lookback_days // 2)).std(ddof=1)
    ann_vol = roll_vol * math.sqrt(trading_days_per_year)
    scale = (float(target_ann_vol) / ann_vol.replace(0.0, np.nan)).shift(1)
    scale = scale.fillna(1.0).clip(lower=0.0, upper=float(max_leverage))
    return (r * scale).rename("vol_targeted_return")


def select_uncorrelated_subset(
    daily_df: pd.DataFrame,
    *,
    max_pairwise_corr: float = 0.45,
    max_strategies: int = 10,
) -> list[str]:
    """Greedy marginal selection: ranks by Sharpe and only admits strategies below correlation cap."""
    if daily_df.empty:
        return []
    cols = list(daily_df.columns)
    ann = math.sqrt(365.0)
    sharpes = {}
    for c in cols:
        arr = daily_df[c].to_numpy(dtype=np.float64)
        sd = float(np.std(arr, ddof=1))
        sharpes[c] = float(np.mean(arr) / sd * ann) if sd > 1e-15 else -1e9

    ranked = sorted(cols, key=lambda c: sharpes[c], reverse=True)
    corr = daily_df.corr().fillna(0.0)

    selected: list[str] = []
    for cand in ranked:
        if len(selected) >= max_strategies:
            break
        if not selected:
            selected.append(cand)
            continue
        max_c = max(abs(float(corr.loc[cand, s])) for s in selected)
        if max_c <= max_pairwise_corr:
            selected.append(cand)
    return selected


def evaluate_portfolio(
    daily_df: pd.DataFrame,
    *,
    method: str = "hrp",
    target_ann_vol: float | None = 0.15,
    max_leverage: float = 2.0,
    trading_days_per_year: float = 365.0,
) -> PortfolioEvaluation:
    """Allocate weights and compute full multi-strategy portfolio metrics."""
    cols = list(daily_df.columns)
    if daily_df.empty or not cols:
        return PortfolioEvaluation(
            method=method,
            selected_strategies=[],
            weights={},
            marginal_risk_contrib_pct={},
            correlation_matrix={},
            mean_pairwise_corr=0.0,
            diversification_ratio=1.0,
            n_days=0,
            total_return_pct=0.0,
            cagr_pct=0.0,
            annual_vol_pct=0.0,
            sharpe=0.0,
            sortino=0.0,
            max_drawdown_pct=0.0,
            calmar=0.0,
            target_vol_applied=target_ann_vol,
        )

    m = method.lower()
    if m == "equal":
        weights = allocate_equal(cols)
    elif m == "inverse_vol":
        weights = allocate_inverse_vol(daily_df)
    elif m == "risk_parity":
        weights = allocate_risk_parity(daily_df)
    elif m == "hrp":
        weights = allocate_hrp(daily_df)
    else:
        raise ValueError(f"Unknown allocation method: {method!r}")

    w_vec = np.array([weights[c] for c in cols], dtype=np.float64)
    raw_port = pd.Series(
        daily_df.to_numpy(dtype=np.float64) @ w_vec,
        index=daily_df.index,
        name=f"portfolio_{m}",
    )

    if target_ann_vol is not None and len(raw_port) >= 30:
        port_ret = apply_portfolio_vol_target(
            raw_port,
            target_ann_vol=target_ann_vol,
            max_leverage=max_leverage,
            trading_days_per_year=trading_days_per_year,
        )
    else:
        port_ret = raw_port

    arr = port_ret.to_numpy(dtype=np.float64)
    n_days = arr.size
    eq = np.cumprod(1.0 + np.clip(arr, -0.999, 10.0))
    tot_ret = float((eq[-1] - 1.0) * 100.0)
    years = n_days / trading_days_per_year
    cagr = float(((max(eq[-1], 1e-12)) ** (1.0 / years) - 1.0) * 100.0) if years > 1e-6 else 0.0

    sd = float(np.std(arr, ddof=1)) if n_days > 1 else 0.0
    ann_vol = sd * math.sqrt(trading_days_per_year) * 100.0
    sharpe = float((np.mean(arr) / sd) * math.sqrt(trading_days_per_year)) if sd > 1e-15 else 0.0
    down = arr[arr < 0.0]
    dstd = float(np.sqrt(np.mean(down**2))) if down.size >= 3 else sd
    sortino = float((np.mean(arr) / dstd) * math.sqrt(trading_days_per_year)) if dstd > 1e-15 else 0.0

    peak = np.maximum.accumulate(np.maximum(eq, 1e-12))
    max_dd = float(np.max((peak - eq) / peak) * 100.0)
    calmar = (cagr / max_dd) if max_dd > 1e-6 else 0.0

    # Diversification ratio = weighted average individual vol / portfolio vol
    ind_vols = daily_df.std(ddof=1).to_numpy(dtype=np.float64)
    raw_sd = float(np.std(raw_port.to_numpy(dtype=np.float64), ddof=1))
    div_ratio = float((w_vec @ ind_vols) / raw_sd) if raw_sd > 1e-15 else 1.0

    corr_df = daily_df.corr().fillna(0.0)
    corr_dict = {r: {c: float(corr_df.loc[r, c]) for c in cols} for r in cols}
    if len(cols) >= 2:
        cmat = corr_df.to_numpy(dtype=np.float64)
        off_diag = cmat[~np.eye(len(cols), dtype=bool)]
        mean_corr = float(np.mean(off_diag))
    else:
        mean_corr = 1.0

    mrc = compute_marginal_risk_contributions(daily_df, weights)

    return PortfolioEvaluation(
        method=m,
        selected_strategies=cols,
        weights=weights,
        marginal_risk_contrib_pct=mrc,
        correlation_matrix=corr_dict,
        mean_pairwise_corr=mean_corr,
        diversification_ratio=div_ratio,
        n_days=n_days,
        total_return_pct=tot_ret,
        cagr_pct=cagr,
        annual_vol_pct=ann_vol,
        sharpe=sharpe,
        sortino=sortino,
        max_drawdown_pct=max_dd,
        calmar=calmar,
        target_vol_applied=target_ann_vol,
        daily_returns=port_ret,
    )
