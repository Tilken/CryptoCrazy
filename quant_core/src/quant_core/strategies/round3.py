"""Rodada 3: Smooth Continuous Multi-Asset & Microstructure Strategies (<= 3 Free Params).

Designed directly from Rodada 2 diagnostics:
* Replaces discontinuous binary thresholds (which caused fragile parameter peaks)
  with smooth continuous ``tanh`` conviction scaling -> wide parameter plateaus.
* Adds Moreira & Muir (2017) Volatility-Managed Risk Premium across 15 coins.
* Recovers Round 1's dollar-neutral ``xs_funding_spread`` sweet spot (7-21d) with
  realistic Maker limit rebalancing (2 bps) and composite carry+momentum ranking.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import causal_vol_scale, shift_and_clip
from .cross_sectional import _align_close_matrix, _build_neutral_weights


def _ts_zscore(close: pd.Series, lb: int) -> np.ndarray:
    ret = close.astype(np.float64).pct_change().fillna(0.0)
    cum = close.pct_change(lb)
    sd = ret.rolling(lb, min_periods=lb).std(ddof=1) * np.sqrt(float(lb))
    return (cum / sd.replace(0.0, np.nan)).to_numpy(dtype=np.float64)


class BasketSmoothTSMOMStrategy:
    """Smooth multi-horizon tanh Time-Series Momentum across all 15 liquid coins."""

    meta = StrategyMeta(
        name="basket_smooth_tsmom",
        family="trend_following",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Blending fast and slow volatility-normalized trends via continuous tanh "
            "conviction scaling eliminates binary threshold cliffs, stabilizes parameter "
            "plateaus, and cuts whipsaw turnover across a 15-coin liquid basket."
        ),
        free_params=("fast_lb", "slow_lb", "tanh_scale"),
        target_regimes=("bull", "bear"),
        version="3.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "fast_lb": (15, 30, 45),
            "slow_lb": (60, 100, 150),
            "tanh_scale": (1.0, 1.5, 2.0),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        fast_lb = int(params["fast_lb"])
        slow_lb = int(params["slow_lb"])
        scale_c = float(params["tanh_scale"])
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
            raw = 0.5 * np.tanh(np.nan_to_num(zf, nan=0.0) / scale_c) + 0.5 * np.tanh(
                np.nan_to_num(zs, nan=0.0) / scale_c
            )
            vol_s = causal_vol_scale(close, vol_window=30, target_ann_vol=0.25)
            out[s] = shift_and_clip(raw * vol_s * w_cap, df.index, max_abs=w_cap)
        return out


class BasketCarryTiltedTrendStrategy:
    """Smooth trend following tilted by real historical funding carry alignment."""

    meta = StrategyMeta(
        name="basket_carry_tilted_trend",
        family="funding_microstructure",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Tilting continuous trend signals toward positive funding carry (reducing "
            "overcrowded longs during funding spikes and reinforcing shorts that earn carry) "
            "captures both directional convexity and structural funding tailwind."
        ),
        free_params=("trend_lb", "funding_tilt", "tanh_scale"),
        target_regimes=("bull", "bear", "sideways"),
        version="3.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "trend_lb": (30, 60, 100),
            "funding_tilt": (0.25, 0.50, 0.75),
            "tanh_scale": (1.2, 1.8),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["trend_lb"])
        tilt = float(params["funding_tilt"])
        sc = float(params["tanh_scale"])
        syms = sorted(data)
        if not syms:
            return {}
        w_cap = 1.0 / len(syms)
        out: dict[str, pd.Series] = {}
        for s in syms:
            df = data[s]
            close = df["close"].astype(np.float64)
            zt = np.nan_to_num(_ts_zscore(close, lb), nan=0.0)
            trend_sig = np.tanh(zt / sc)

            if "funding_rate" in df.columns:
                fr = df["funding_rate"].astype(np.float64).fillna(0.0)
                f_ma = fr.rolling(max(6, lb // 4), min_periods=3).mean()
                f_sd = fr.rolling(max(60, lb), min_periods=20).std(ddof=1)
                fz = np.nan_to_num((f_ma / f_sd.replace(0.0, np.nan)).to_numpy(dtype=np.float64), nan=0.0)
                carry_sig = -np.tanh(fz / 1.5)  # positive funding -> negative tilt (collect carry)
            else:
                carry_sig = np.zeros(len(df), dtype=np.float64)

            blended = np.clip((1.0 - tilt) * trend_sig + tilt * carry_sig, -1.0, 1.0)
            vol_s = causal_vol_scale(close, vol_window=30, target_ann_vol=0.25)
            out[s] = shift_and_clip(blended * vol_s * w_cap, df.index, max_abs=w_cap)
        return out


class BasketVolManagedBetaStrategy:
    """Moreira & Muir (2017) Volatility-Managed Crypto Risk Premium with macro regime brake."""

    meta = StrategyMeta(
        name="basket_vol_managed_beta",
        family="volatility_risk_premium",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Volatility spikes in crypto are not compensated by proportional near-term returns "
            "(Moreira & Muir 2017). Scaling long exposure inversely to realized variance while "
            "stepping flat below a slow macro EMA captures upside drift with low drawdown and minimal turnover."
        ),
        free_params=("vol_lb", "macro_ema", "target_vol"),
        target_regimes=("bull", "sideways"),
        version="3.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "vol_lb": (20, 40, 60),
            "macro_ema": (80, 140, 200),
            "target_vol": (0.20, 0.30),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        vol_lb = int(params["vol_lb"])
        ema_w = int(params["macro_ema"])
        tgt = float(params["target_vol"])
        syms = sorted(data)
        if not syms:
            return {}
        w_cap = 1.0 / len(syms)
        out: dict[str, pd.Series] = {}
        for s in syms:
            df = data[s]
            close = df["close"].astype(np.float64)
            ema_s = close.ewm(span=ema_w, adjust=False, min_periods=ema_w).mean()
            # Smooth ramp [0, 1] around macro EMA instead of sharp binary cliff
            dist = ((close / ema_s.replace(0.0, np.nan)) - 1.0).to_numpy(dtype=np.float64)
            regime_gate = np.clip(0.5 + 0.5 * np.tanh(np.nan_to_num(dist, nan=-1.0) / 0.05), 0.0, 1.0)
            # Variance-inverse scaling (vol_scale squared gently via target_vol)
            vs = causal_vol_scale(close, vol_window=vol_lb, target_ann_vol=tgt, max_scale=1.0)
            out[s] = shift_and_clip(regime_gate * vs * w_cap, df.index, max_abs=w_cap)
        return out


class XSFundingSpreadMakerV3Strategy:
    """Dollar-neutral funding spread focused on the 7-21d sweet spot with smooth rebalance."""

    meta = StrategyMeta(
        name="xs_funding_spread_v3_maker",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Shorting the highest-funding perpetuals and buying the lowest-funding perpetuals "
            "over a 7-21 bar window with passive maker limit rebalancing captures structural "
            "funding spread + crowding unwind dollar-neutrally."
        ),
        free_params=("funding_lb", "k", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
        version="3.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "funding_lb": (7, 14, 21),
            "k": (2, 3, 4),
            "rebalance_every": (3, 7, 14),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["funding_lb"])
        k = int(params["k"])
        reb = int(params["rebalance_every"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        f_cols = [
            data[s].loc[common, "funding_rate"].fillna(0.0).to_numpy(dtype=np.float64)
            if "funding_rate" in data[s].columns
            else np.zeros(len(common), dtype=np.float64)
            for s in syms
        ]
        f_mat = pd.DataFrame(np.column_stack(f_cols), index=common, columns=syms)
        f_score = f_mat.rolling(lb, min_periods=max(3, lb // 2)).mean().to_numpy(dtype=np.float64)

        c_df = pd.DataFrame(close, index=common, columns=syms)
        vol = c_df.pct_change().fillna(0.0).rolling(30, min_periods=20).std(ddof=1).to_numpy(dtype=np.float64)
        raw_w = _build_neutral_weights(f_score, vol, k=k, rebalance_every=reb, invert=True)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class XSCarryMomentumMakerStrategy:
    """Dollar-neutral cross-sectional composite: Negative Funding Crowding + Vol-Adjusted Momentum."""

    meta = StrategyMeta(
        name="xs_carry_momentum_maker",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Combining cross-sectional carry (short crowded high-funding coins, long low-funding) "
            "with vol-adjusted momentum avoids shorting strong momentum breakouts while retaining "
            "net-zero market beta and positive funding spread."
        ),
        free_params=("mom_lb", "carry_weight", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
        version="3.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "mom_lb": (20, 45, 75),
            "carry_weight": (0.5, 0.75, 1.0),
            "rebalance_every": (5, 10, 15),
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

        f_cols = [
            data[s].loc[common, "funding_rate"].fillna(0.0).to_numpy(dtype=np.float64)
            if "funding_rate" in data[s].columns
            else np.zeros(len(common), dtype=np.float64)
            for s in syms
        ]
        f_df = pd.DataFrame(np.column_stack(f_cols), index=common, columns=syms).rolling(14, min_periods=5).mean()

        # Cross-sectional z-score each bar (row-wise, zero look-ahead)
        def _cs_z(df_in: pd.DataFrame) -> np.ndarray:
            arr = df_in.to_numpy(dtype=np.float64)
            valid_n = np.sum(np.isfinite(arr), axis=1, keepdims=True)
            safe = np.where(valid_n >= 2, arr, 0.0)
            mu = np.nanmean(safe, axis=1, keepdims=True)
            sd = np.nanstd(safe, axis=1, ddof=1, keepdims=True)
            with np.errstate(divide="ignore", invalid="ignore"):
                z = np.where((valid_n >= 2) & (sd > 1e-12), (arr - mu) / sd, 0.0)
            return np.nan_to_num(z, nan=0.0, posinf=0.0, neginf=0.0)

        # Higher score -> LONG: negative funding z (low funding = good carry) + positive momentum z
        score = cw * (-_cs_z(f_df)) + (1.0 - cw) * _cs_z(mom_raw)
        vol = vol_df.to_numpy(dtype=np.float64)
        raw_w = _build_neutral_weights(score, vol, k=3, rebalance_every=reb, invert=False)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


ROUND3_STRATEGIES = (
    (BasketSmoothTSMOMStrategy(), "taker"),
    (BasketCarryTiltedTrendStrategy(), "taker"),
    (BasketVolManagedBetaStrategy(), "taker"),
    (XSFundingSpreadMakerV3Strategy(), "maker"),
    (XSCarryMomentumMakerStrategy(), "maker"),
)
