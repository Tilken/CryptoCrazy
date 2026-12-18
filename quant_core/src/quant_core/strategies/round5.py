"""Rodada 5: Causal Portfolio Volatility-Targeted Carry-Momentum Strategies (1d Maker).

Designed strictly from Rodada 4 diagnostics where ``xs_carry_momentum_v4`` passed
11/13 gates (WFA SR +1.16, Ret +59.1%, PBO 0.18, Stab 0.89, MC+ 94.4%, positive
in Bull/Bear/Sideways) and missed only Bootstrap (p=0.0519 vs 0.05) and DSR due
to fixed 1.0 gross exposure during altcoin squeeze / crash volatility spikes
(MaxDD 19.7%).

Key structural upgrade (zero curve-fitting, strictly causal):
* **Ex-Ante Portfolio Volatility Targeting:** On every bar ``t``, computes the
  realized volatility of the active dollar-neutral basket ``std(R[t-W:t+1] @ w_t)``
  (capturing both individual vol AND cross-asset correlation breaks) and smoothly
  scales gross exposure by ``min(1.0, target_ann_vol / realized_ann_vol)`` before
  the mandatory 1-bar execution shift.
* Lean 8-to-12 config grids (<= 3 free params) to maximize DSR statistical power.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import shift_and_clip
from .cross_sectional import _align_close_matrix, _build_neutral_weights
from .round4 import _cs_zscore_matrix, _extract_funding_df


def _apply_causal_portfolio_vol_target(
    raw_w: np.ndarray,
    asset_returns: np.ndarray,
    *,
    target_ann_vol: float,
    vol_window: int = 20,
    bars_per_year: float = 365.0,
    min_scale: float = 0.20,
    max_scale: float = 1.00,
) -> np.ndarray:
    """Scale dollar-neutral portfolio weights causally to target ex-ante basket volatility.

    For each bar ``i``:
      1. Evaluates the hypothetical trailing ``vol_window`` returns of holding ``raw_w[i]``
         over historical returns ``asset_returns[i - vol_window + 1 : i + 1]`` (strictly <= i).
      2. Computes ``ann_vol = std(port_hist, ddof=1) * sqrt(bars_per_year)``.
      3. Multiplies ``raw_w[i]`` by ``clip(target_ann_vol / ann_vol, min_scale, max_scale)``.

    Preserves exact dollar neutrality (``sum(w_i) == 0``) while shrinking gross exposure
    during dispersion/squeeze turbulence. 100% truncation-invariant (causal).
    """
    n_bars, _ = raw_w.shape
    out = raw_w.copy()
    ann = float(np.sqrt(bars_per_year))
    w_len = max(5, int(vol_window))

    for i in range(n_bars):
        wi = raw_w[i]
        if float(np.sum(np.abs(wi))) < 1e-12:
            continue
        if i < w_len:
            continue
        hist_r = asset_returns[i - w_len + 1 : i + 1]
        port_hist = hist_r @ wi
        sd = float(np.std(port_hist, ddof=1))
        if np.isfinite(sd) and sd > 1e-12:
            ann_vol = sd * ann
            scale = float(np.clip(target_ann_vol / ann_vol, min_scale, max_scale))
            out[i] = wi * scale
    return out


class XSCarryMomentumV5VolTargetStrategy:
    """Dollar-Neutral Top/Bot-3 Carry + Momentum with Causal Ex-Ante Basket Vol Targeting."""

    meta = StrategyMeta(
        name="xs_carry_mom_v5_voltarget",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Scaling dollar-neutral top/bottom-3 carry+momentum gross exposure inversely to "
            "ex-ante realized basket volatility (computed causally from trailing covariance "
            "R @ w) cuts alt-squeeze crash drawdowns and boosts risk-adjusted OOS Sharpe."
        ),
        free_params=("mom_lb", "carry_weight", "target_vol"),
        target_regimes=("bull", "bear", "sideways"),
        version="5.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        # Ultra-lean 8-config grid (fixed reb=7, k=3) for strong DSR power
        return {
            "mom_lb": (20, 45),
            "carry_weight": (0.4, 0.6),
            "target_vol": (0.10, 0.15),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        mom_lb = int(params["mom_lb"])
        cw = float(params["carry_weight"])
        tgt_vol = float(params["target_vol"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        ret_df = c_df.pct_change().fillna(0.0)
        vol_df = ret_df.rolling(30, min_periods=20).std(ddof=1)
        mom_raw = c_df.pct_change(mom_lb) / (vol_df.replace(0.0, np.nan) * np.sqrt(float(mom_lb)))
        f_df = _extract_funding_df(data, syms, common, lb=14)

        score = cw * (-_cs_zscore_matrix(f_df)) + (1.0 - cw) * _cs_zscore_matrix(mom_raw)
        k = max(2, len(syms) // 4)
        raw_w = _build_neutral_weights(
            score, vol_df.to_numpy(dtype=np.float64), k=k, rebalance_every=7, invert=False
        )
        scaled_w = _apply_causal_portfolio_vol_target(
            raw_w,
            ret_df.to_numpy(dtype=np.float64),
            target_ann_vol=tgt_vol,
            vol_window=20,
        )
        return {s: shift_and_clip(scaled_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class XSCarryMultiHorizonMomV5Strategy:
    """Dollar-Neutral Multi-Horizon Momentum (20d+60d) + Multi-Horizon Funding Carry (7d+21d) + Vol Target."""

    meta = StrategyMeta(
        name="xs_carry_multih_v5_vt",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Blending fast and medium momentum (20d + 60d) with persistent funding carry "
            "(7d + 21d) removes single-lookback noise while ex-ante basket vol-targeting "
            "caps left-tail drawdowns across bull, bear, and sideways regimes."
        ),
        free_params=("carry_weight", "rebalance_every", "target_vol"),
        target_regimes=("bull", "bear", "sideways"),
        version="5.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        # Lean 8-config grid
        return {
            "carry_weight": (0.4, 0.6),
            "rebalance_every": (7, 10),
            "target_vol": (0.10, 0.15),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        cw = float(params["carry_weight"])
        reb = int(params["rebalance_every"])
        tgt_vol = float(params["target_vol"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        ret_df = c_df.pct_change().fillna(0.0)
        vol_df = ret_df.rolling(30, min_periods=20).std(ddof=1)
        mom_fast = c_df.pct_change(20) / (vol_df.replace(0.0, np.nan) * np.sqrt(20.0))
        mom_slow = c_df.pct_change(60) / (vol_df.replace(0.0, np.nan) * np.sqrt(60.0))
        mom_z = 0.5 * _cs_zscore_matrix(mom_fast) + 0.5 * _cs_zscore_matrix(mom_slow)

        f_fast = _extract_funding_df(data, syms, common, lb=7)
        f_slow = _extract_funding_df(data, syms, common, lb=21)
        carry_z = 0.5 * (-_cs_zscore_matrix(f_fast)) + 0.5 * (-_cs_zscore_matrix(f_slow))

        score = cw * carry_z + (1.0 - cw) * mom_z
        k = max(2, len(syms) // 4)
        raw_w = _build_neutral_weights(
            score, vol_df.to_numpy(dtype=np.float64), k=k, rebalance_every=reb, invert=False
        )
        scaled_w = _apply_causal_portfolio_vol_target(
            raw_w,
            ret_df.to_numpy(dtype=np.float64),
            target_ann_vol=tgt_vol,
            vol_window=20,
        )
        return {s: shift_and_clip(scaled_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class XSFundingCarryV5VolTargetStrategy:
    """Pure Top/Bot-3 Dollar-Neutral Funding Carry with Ex-Ante Basket Vol Targeting (6 configs)."""

    meta = StrategyMeta(
        name="xs_funding_carry_v5_vt",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Pure dollar-neutral funding spread on the top/bottom quartile coins with "
            "ex-ante basket vol-targeting captures crowding unwind cleanly with lower "
            "drawdown and high orthogonality to momentum and trend."
        ),
        free_params=("funding_lb", "target_vol"),
        target_regimes=("bull", "bear", "sideways"),
        version="5.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        # Ultra-lean 6-config grid
        return {
            "funding_lb": (7, 14, 21),
            "target_vol": (0.10, 0.15),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["funding_lb"])
        tgt_vol = float(params["target_vol"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        c_df = pd.DataFrame(close, index=common, columns=syms)
        ret_df = c_df.pct_change().fillna(0.0)
        vol_df = ret_df.rolling(30, min_periods=20).std(ddof=1)
        f_df = _extract_funding_df(data, syms, common, lb=lb)

        score = -_cs_zscore_matrix(f_df)
        k = max(2, len(syms) // 4)
        raw_w = _build_neutral_weights(
            score, vol_df.to_numpy(dtype=np.float64), k=k, rebalance_every=7, invert=False
        )
        scaled_w = _apply_causal_portfolio_vol_target(
            raw_w,
            ret_df.to_numpy(dtype=np.float64),
            target_ann_vol=tgt_vol,
            vol_window=20,
        )
        return {s: shift_and_clip(scaled_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


ROUND5_STRATEGIES: list[tuple[Any, str]] = [
    (XSCarryMomentumV5VolTargetStrategy(), "maker"),
    (XSCarryMultiHorizonMomV5Strategy(), "maker"),
    (XSFundingCarryV5VolTargetStrategy(), "maker"),
]
