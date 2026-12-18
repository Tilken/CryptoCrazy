"""Rodada 4: 6-Year Multi-Cycle Cross-Sectional Factor & Smooth Trend Strategies (1d, Maker).

Designed from Rodada 3 empirical diagnostics:
* Focuses exclusively on ``1d`` timeframe (proven strongest signal-to-cost ratio;
  ``1h`` and ``4h`` directional were discarded after failing WFA/regimes/MC across Rounds 1-3).
* Uses lean parsimonious grids (6-12 configs per strategy, <= 3 free params) so
  multiple-testing penalty (DSR) reflects disciplined hypothesis testing.
* Introduces **continuous cross-sectional demeaned vol-weighted portfolios**
  (eliminating discontinuous top-k rank-jump cliffs while enforcing exact
  dollar neutrality: ``sum(w+) = +0.5``, ``sum(w-) = -0.5``, ``gross = 1.0``, ``net = 0.0``).
* All signals are strictly causal (shifted by 1 bar) and pass truncation-invariance checks.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import causal_vol_scale, shift_and_clip
from .cross_sectional import _align_close_matrix, _build_neutral_weights
from .round3 import _ts_zscore


def _cs_zscore_matrix(df_in: pd.DataFrame) -> np.ndarray:
    """Row-wise cross-sectional z-score (strictly same-bar, zero look-ahead, warning-free)."""
    arr = df_in.to_numpy(dtype=np.float64)
    valid_n = np.sum(np.isfinite(arr), axis=1, keepdims=True)
    safe = np.where(valid_n >= 2, arr, 0.0)
    mu = np.nanmean(safe, axis=1, keepdims=True)
    sd = np.nanstd(safe, axis=1, ddof=1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where((valid_n >= 2) & (sd > 1e-12), (arr - mu) / sd, 0.0)
    return np.nan_to_num(z, nan=0.0, posinf=0.0, neginf=0.0)


def _extract_funding_df(
    data: Mapping[str, pd.DataFrame],
    syms: list[str],
    common: pd.DatetimeIndex,
    lb: int,
) -> pd.DataFrame:
    cols = [
        data[s].loc[common, "funding_rate"].fillna(0.0).to_numpy(dtype=np.float64)
        if "funding_rate" in data[s].columns
        else np.zeros(len(common), dtype=np.float64)
        for s in syms
    ]
    return pd.DataFrame(np.column_stack(cols), index=common, columns=syms).rolling(
        lb, min_periods=max(3, lb // 2)
    ).mean()


def _build_continuous_neutral_weights(
    score: np.ndarray,
    vol: np.ndarray,
    rebalance_every: int,
    *,
    max_single_weight: float = 0.25,
) -> np.ndarray:
    """Build smooth continuous dollar-neutral weights across all valid assets.

    On each rebalance bar:
      1. Demean valid scores cross-sectionally (zero net bias).
      2. Scale inversely by realized asset volatility (prevents high-vol alts from dominating).
      3. Re-center and normalize positive legs to +0.5 and negative legs to -0.5
         (exact gross = 1.0, net = 0.0), capping individual legs at ``max_single_weight``.
    """
    n_bars, n_sym = score.shape
    reb = max(1, int(rebalance_every))
    raw = np.zeros((n_bars, n_sym), dtype=np.float64)
    cur = np.zeros(n_sym, dtype=np.float64)

    for i in range(n_bars):
        if i % reb == 0:
            row = score[i]
            vrow = vol[i]
            valid = np.isfinite(row) & np.isfinite(vrow) & (vrow > 1e-12)
            if int(np.sum(valid)) >= 4:
                idx = np.where(valid)[0]
                s_val = row[idx]
                s_val = s_val - float(np.mean(s_val))
                if float(np.max(np.abs(s_val))) > 1e-12:
                    inv_v = 1.0 / np.maximum(vrow[idx], 1e-6)
                    # Inverse-vol tilt before splitting long/short sleeves
                    tilted = s_val * inv_v
                    tilted = tilted - float(np.mean(tilted))

                    pos_mask = tilted > 0.0
                    neg_mask = tilted < 0.0
                    if np.any(pos_mask) and np.any(neg_mask):
                        w = np.zeros(n_sym, dtype=np.float64)
                        w_pos = tilted[pos_mask]
                        w_neg = -tilted[neg_mask]
                        w_pos = 0.5 * (w_pos / float(np.sum(w_pos)))
                        w_neg = 0.5 * (w_neg / float(np.sum(w_neg)))

                        # Iterative single-leg cap preserving exact 0.5 per side
                        for _ in range(4):
                            w_pos = np.minimum(w_pos, max_single_weight)
                            s_p = float(np.sum(w_pos))
                            if s_p > 1e-12:
                                w_pos = 0.5 * (w_pos / s_p)
                            w_neg = np.minimum(w_neg, max_single_weight)
                            s_n = float(np.sum(w_neg))
                            if s_n > 1e-12:
                                w_neg = 0.5 * (w_neg / s_n)

                        w[idx[pos_mask]] = w_pos
                        w[idx[neg_mask]] = -w_neg
                        cur = w
        raw[i] = cur
    return raw


class XSCarryMomentumV4Strategy:
    """Refined Top/Bottom-k Dollar-Neutral Carry + Vol-Adjusted Momentum (1d Maker, lean grid)."""

    meta = StrategyMeta(
        name="xs_carry_momentum_v4",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Refinement of Rodada 3's 11/13-gate champion evaluated over 6 full years (2020-2026): "
            "long low-funding + strong risk-adjusted momentum coins, short crowded high-funding "
            "laggards with inverse-vol leg weights and passive maker rebalancing."
        ),
        free_params=("mom_lb", "carry_weight", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
        version="4.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        # Lean 12-config grid -> preserves DSR statistical power
        return {
            "mom_lb": (20, 45, 75),
            "carry_weight": (0.4, 0.6),
            "rebalance_every": (7, 14),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        mom_lb = int(params["mom_lb"])
        cw = float(params["carry_weight"])
        reb = int(params["rebalance_every"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        ret = c_df.pct_change().fillna(0.0)
        vol_df = ret.rolling(30, min_periods=20).std(ddof=1)
        mom_raw = c_df.pct_change(mom_lb) / (vol_df.replace(0.0, np.nan) * np.sqrt(float(mom_lb)))
        f_df = _extract_funding_df(data, syms, common, lb=14)

        score = cw * (-_cs_zscore_matrix(f_df)) + (1.0 - cw) * _cs_zscore_matrix(mom_raw)
        k = max(2, len(syms) // 4)  # top quartile vs bottom quartile (3 vs 3 on 12 coins)
        raw_w = _build_neutral_weights(
            score, vol_df.to_numpy(dtype=np.float64), k=k, rebalance_every=reb, invert=False
        )
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class XSCarryMomentumContinuousV4Strategy:
    """Smooth Continuous Dollar-Neutral Carry + Momentum across the entire liquid universe."""

    meta = StrategyMeta(
        name="xs_carry_mom_continuous_v4",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Replacing discrete top-k rank cutoffs with continuous cross-sectional demeaned "
            "inverse-volatility weights across all 12 coins eliminates rank-boundary turnover, "
            "broadens diversification, and widens parameter stability plateaus."
        ),
        free_params=("mom_lb", "carry_weight", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
        version="4.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "mom_lb": (20, 45, 75),
            "carry_weight": (0.4, 0.65),
            "rebalance_every": (5, 10),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        mom_lb = int(params["mom_lb"])
        cw = float(params["carry_weight"])
        reb = int(params["rebalance_every"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        ret = c_df.pct_change().fillna(0.0)
        vol_df = ret.rolling(30, min_periods=20).std(ddof=1)
        mom_raw = c_df.pct_change(mom_lb) / (vol_df.replace(0.0, np.nan) * np.sqrt(float(mom_lb)))
        f_df = _extract_funding_df(data, syms, common, lb=14)

        score = cw * (-_cs_zscore_matrix(f_df)) + (1.0 - cw) * _cs_zscore_matrix(mom_raw)
        raw_w = _build_continuous_neutral_weights(
            score, vol_df.to_numpy(dtype=np.float64), rebalance_every=reb, max_single_weight=0.22
        )
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class XSFundingCarryContinuousV4Strategy:
    """Pure Continuous Dollar-Neutral Funding Spread across all liquid coins (2 free params)."""

    meta = StrategyMeta(
        name="xs_funding_carry_cont_v4",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Continuously shorting high-funding perpetuals and going long low/negative-funding "
            "perpetuals with inverse-volatility sizing captures pure cross-sectional carry "
            "and crowding unwind across full bull and bear cycles."
        ),
        free_params=("funding_lb", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
        version="4.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "funding_lb": (7, 14, 21, 30),
            "rebalance_every": (5, 10, 15),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["funding_lb"])
        reb = int(params["rebalance_every"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        vol_df = c_df.pct_change().fillna(0.0).rolling(30, min_periods=20).std(ddof=1)
        f_df = _extract_funding_df(data, syms, common, lb=lb)

        score = -_cs_zscore_matrix(f_df)
        raw_w = _build_continuous_neutral_weights(
            score, vol_df.to_numpy(dtype=np.float64), rebalance_every=reb, max_single_weight=0.22
        )
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class XSRiskAdjMomentumV4Strategy:
    """Pure Continuous Dollar-Neutral Risk-Adjusted Momentum with 2-day skip (2 free params)."""

    meta = StrategyMeta(
        name="xs_risk_adj_momentum_v4",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Cross-sectional risk-adjusted momentum skipping the most recent 2 days (avoiding "
            "short-term liquidity reversal) with continuous inverse-vol dollar-neutral weighting "
            "provides a clean orthogonal alpha sleeve."
        ),
        free_params=("mom_lb", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
        version="4.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "mom_lb": (20, 45, 75, 110),
            "rebalance_every": (5, 10, 15),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        mom_lb = int(params["mom_lb"])
        reb = int(params["rebalance_every"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        ret = c_df.pct_change().fillna(0.0)
        vol_df = ret.rolling(30, min_periods=20).std(ddof=1)
        # Skip 2 most recent days (strictly causal: uses t-2 vs t-2-mom_lb)
        lag_close = c_df.shift(2)
        mom_raw = lag_close.pct_change(mom_lb) / (vol_df.replace(0.0, np.nan) * np.sqrt(float(mom_lb)))

        score = _cs_zscore_matrix(mom_raw)
        raw_w = _build_continuous_neutral_weights(
            score, vol_df.to_numpy(dtype=np.float64), rebalance_every=reb, max_single_weight=0.22
        )
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class BasketSmoothTSMOMV4Strategy:
    """Lean 2-Param Continuous Multi-Horizon Trend Basket (directional diversifier, 6 configs)."""

    meta = StrategyMeta(
        name="basket_smooth_tsmom_v4",
        family="trend_following",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Smooth multi-horizon volatility-normalized trend following across 12 major coins "
            "with only 2 free parameters provides directional convexity during macro bull and "
            "bear cycles with near-zero correlation to dollar-neutral carry/momentum sleeves."
        ),
        free_params=("fast_lb", "slow_lb"),
        target_regimes=("bull", "bear"),
        version="4.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "fast_lb": (15, 30),
            "slow_lb": (60, 100, 150),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        fast_lb = int(params["fast_lb"])
        slow_lb = int(params["slow_lb"])
        syms = sorted(data)
        if not syms:
            return {}
        w_cap = 1.0 / len(syms)
        out: dict[str, pd.Series] = {}
        for s in syms:
            df = data[s]
            close = df["close"].astype(np.float64)
            zf = _ts_zscore(close, fast_lb)
            zs = _ts_zscore(close, slow_lb)
            raw = 0.5 * np.tanh(np.nan_to_num(zf, nan=0.0) / 1.5) + 0.5 * np.tanh(
                np.nan_to_num(zs, nan=0.0) / 1.5
            )
            vol_s = causal_vol_scale(close, vol_window=30, target_ann_vol=0.25)
            out[s] = shift_and_clip(raw * vol_s * w_cap, df.index, max_abs=w_cap)
        return out


ROUND4_STRATEGIES: list[tuple[Any, str]] = [
    (XSCarryMomentumV4Strategy(), "maker"),
    (XSCarryMomentumContinuousV4Strategy(), "maker"),
    (XSFundingCarryContinuousV4Strategy(), "maker"),
    (XSRiskAdjMomentumV4Strategy(), "maker"),
    (BasketSmoothTSMOMV4Strategy(), "maker"),
]
