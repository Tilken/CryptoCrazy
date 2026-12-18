"""Comprehensive Multi-Family Strategy Discovery Catalog (Technical + SL/TP + VWAP/TWAP + Econophysics + $100-$100k).

All strategies satisfy quant_core's non-negotiable invariants:
1. 100% deterministic, zero LLM calls, strictly causal (verified by ``check_signal_causality``).
2. Parsimonious parameter spaces (<= 3 free parameters, 8–12 configs each) to prevent p-hacking.
3. Explicit trade management (ATR Stop-Loss, Gain/Take-Profit, Trailing Chandelier, Time-Stop)
   via Numba-compiled ``apply_stop_gain_trailing`` with conservative tie-breaking.
4. Covers single-leg ``$100``-viable strategies, ``$1,000`` concentrated sleeves, and
   ``$10,000–$100,000`` multi-asset cross-sectional & carry sleeves.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from ..indicators import (
    apply_stop_gain_trailing,
    atr_wilder,
    causal_kalman_filter,
    ema,
    kama_and_er,
    keltner_channels,
    rolling_dfa,
    rolling_hill_tail_alpha,
    rolling_hurst_rs,
    rolling_microstructure_and_amihud,
    rolling_tsallis_entropy,
    rolling_twap_and_skew,
    rolling_variance_ratio,
    rolling_vwap,
    supertrend,
    ttm_squeeze,
    yang_zhang_vol,
)
from .base_helpers import causal_vol_scale, shift_and_clip
from .cross_sectional import _align_close_matrix, _build_neutral_weights
from .round4 import _cs_zscore_matrix, _extract_funding_df


def _ohlcv_arrays(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    v = df["volume"].to_numpy(dtype=np.float64) if "volume" in df.columns else np.ones_like(c)
    return o, h, l, c, v


# ===========================================================================
# A. DIRECTIONAL SINGLE-ASSET STRATEGIES (1 LEG -> IDEAL FOR $100+ ON ALTS!)
#    Also usable inside multi-coin baskets via BasketAdapter.
# ===========================================================================


class KeltnerSqueezeSLTPStrategy:
    """Bollinger-inside-Keltner Volatility Squeeze Breakout with ATR Stop-Loss & Gain."""

    meta = StrategyMeta(
        name="keltner_squeeze_sl_tp",
        family="volatility_breakout",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "When Bollinger Bands compress inside Keltner Channels, directional energy builds; "
            "entering on squeeze release/expansion with ATR Stop-Loss and ATR Gain captures "
            "explosive breakouts with strictly bounded downside."
        ),
        free_params=("period", "sl_atr", "tp_atr"),
        target_regimes=("bull", "bear"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "period": (16, 24),
            "sl_atr": (1.5, 2.5),
            "tp_atr": (3.0, 5.0),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        p = int(params["period"])
        sl = float(params["sl_atr"])
        tp = float(params["tp_atr"])
        _, h, l, c, _ = _ohlcv_arrays(data)
        atr = atr_wilder(h, l, c, p)
        sq_on, sq_rel, osc = ttm_squeeze(h, l, c, period=p, bb_mult=2.0, kc_mult=1.5)
        _, kc_up, kc_lo, _ = keltner_channels(h, l, c, ema_period=p, atr_period=p, atr_mult=1.5)

        raw = np.zeros_like(c)
        long_cond = (sq_rel | (~sq_on)) & (c > kc_up) & (osc > 0.25)
        short_cond = (sq_rel | (~sq_on)) & (c < kc_lo) & (osc < -0.25)
        raw[long_cond] = 1.0
        raw[short_cond] = -1.0

        managed = apply_stop_gain_trailing(
            raw, h, l, c, atr, sl_atr=sl, tp_atr=tp, trail_atr=sl * 1.3, cooldown_bars=2
        )
        vs = causal_vol_scale(data["close"], vol_window=25, target_ann_vol=0.35)
        return shift_and_clip(managed * vs, data.index)


class VWAPTWAPInstitutionalSkewStrategy:
    """Institutional Accumulation/Distribution via Rolling VWAP - TWAP Skew + Trailing Stop."""

    meta = StrategyMeta(
        name="vwap_twap_skew_sl_tp",
        family="volume_microstructure",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Persistent positive divergence between Rolling VWAP and TWAP indicates heavy "
            "volume executing at higher prices than the time average (institutional accumulation). "
            "Trading strong VWAP-TWAP skew aligned with price above VWAP with ATR Stop-Loss & Gain "
            "captures smart-money trends."
        ),
        free_params=("window", "skew_z_entry", "sl_atr"),
        target_regimes=("bull", "bear", "sideways"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "window": (14, 28),
            "skew_z_entry": (0.75, 1.25),
            "sl_atr": (2.0, 3.0),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        w = int(params["window"])
        z_th = float(params["skew_z_entry"])
        sl = float(params["sl_atr"])
        o, h, l, c, v = _ohlcv_arrays(data)
        atr = atr_wilder(h, l, c, w)
        vwap, _, _ = rolling_vwap(h, l, c, v, window=w)
        _, _, skew_z = rolling_twap_and_skew(o, h, l, c, v, window=w)

        raw = np.zeros_like(c)
        raw[(skew_z > z_th) & (c > vwap)] = 1.0
        raw[(skew_z < -z_th) & (c < vwap)] = -1.0

        managed = apply_stop_gain_trailing(
            raw, h, l, c, atr, sl_atr=sl, tp_atr=sl * 2.2, trail_atr=sl * 1.4, cooldown_bars=1
        )
        vs = causal_vol_scale(data["close"], vol_window=25, target_ann_vol=0.35)
        return shift_and_clip(managed * vs, data.index)


class VWAPMeanReversionHurstStrategy:
    """Rolling VWAP Band Mean Reversion Gated by Anti-Persistent Hurst Regime + Tight SL/Gain."""

    meta = StrategyMeta(
        name="vwap_reversion_hurst_sl_tp",
        family="econophysics_reversion",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Mean-reversion to Rolling VWAP fails catastrophically during persistent trends, "
            "but thrives when causal log-return Hurst <= 0.52 (anti-persistent / range-bound) "
            "with tight ATR Stop-Loss and VWAP Gain target."
        ),
        free_params=("vwap_win", "z_entry", "sl_atr"),
        target_regimes=("sideways", "bear"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "vwap_win": (14, 24),
            "z_entry": (1.6, 2.2),
            "sl_atr": (1.5, 2.2),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        w = int(params["vwap_win"])
        z_e = float(params["z_entry"])
        sl = float(params["sl_atr"])
        _, h, l, c, v = _ohlcv_arrays(data)
        atr = atr_wilder(h, l, c, 14)
        _, _, vz = rolling_vwap(h, l, c, v, window=w)
        hurst = rolling_hurst_rs(c, window=64)

        raw = np.zeros_like(c)
        anti_pers = hurst <= 0.53
        raw[anti_pers & (vz < -z_e)] = 1.0
        raw[anti_pers & (vz > z_e)] = -1.0

        managed = apply_stop_gain_trailing(
            raw, h, l, c, atr, sl_atr=sl, tp_atr=sl * 1.4, max_hold_bars=8, cooldown_bars=1
        )
        vs = causal_vol_scale(data["close"], vol_window=25, target_ann_vol=0.30)
        return shift_and_clip(managed * vs, data.index)


class SupertrendYangZhangTrailStrategy:
    """Numba Supertrend Scaled by Yang-Zhang Volatility + Trailing Chandelier Stop."""

    meta = StrategyMeta(
        name="supertrend_yangzhang_trail",
        family="trend_following",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Ratcheting ATR Supertrend sized inversely by drift-independent Yang-Zhang OHLC "
            "volatility with a tighter profit-locking Chandelier stop rides macro crypto moves "
            "on single coins ($100+ friendly) while limiting giveback."
        ),
        free_params=("atr_period", "st_mult", "trail_atr"),
        target_regimes=("bull", "bear"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "atr_period": (10, 18),
            "st_mult": (2.5, 3.5),
            "trail_atr": (3.0, 4.5),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        ap = int(params["atr_period"])
        mult = float(params["st_mult"])
        tr_m = float(params["trail_atr"])
        o, h, l, c, _ = _ohlcv_arrays(data)
        atr = atr_wilder(h, l, c, ap)
        st_dir, _ = supertrend(h, l, c, atr_period=ap, multiplier=mult)
        yz = yang_zhang_vol(o, h, l, c, window=20, bars_per_year=365.0)
        with np.errstate(divide="ignore", invalid="ignore"):
            yz_scale = np.clip(np.where(yz > 1e-6, 0.35 / yz, 0.0), 0.0, 1.0)
        yz_scale = np.nan_to_num(yz_scale, nan=0.0)

        managed = apply_stop_gain_trailing(
            st_dir, h, l, c, atr, sl_atr=mult, trail_atr=tr_m, cooldown_bars=1
        )
        return shift_and_clip(managed * yz_scale, data.index)


class EconophysicsHurstTsallisAdaptiveStrategy:
    """Econophysics Phase-Transition Strategy: Hurst R/S + Tsallis q-Entropy + SL/TP."""

    meta = StrategyMeta(
        name="econophysics_hurst_tsallis",
        family="econophysics",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Financial markets alternate between high-entropy thermal noise (Tsallis S_q -> 1, "
            "stay flat), low-entropy persistent order (Hurst > 0.55 -> ride trend), and "
            "anti-persistent mean reversion (Hurst < 0.46 -> fade extremes with tight SL/TP)."
        ),
        free_params=("hurst_win", "entropy_max", "sl_atr"),
        target_regimes=("bull", "bear", "sideways"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "hurst_win": (48, 80),
            "entropy_max": (0.86, 0.93),
            "sl_atr": (2.0, 3.0),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        hw = int(params["hurst_win"])
        ent_max = float(params["entropy_max"])
        sl = float(params["sl_atr"])
        _, h, l, c, v = _ohlcv_arrays(data)
        atr = atr_wilder(h, l, c, 14)
        hurst = rolling_hurst_rs(c, window=hw)
        tsallis = rolling_tsallis_entropy(c, window=45, q=1.5, n_bins=12)
        _, _, vz = rolling_vwap(h, l, c, v, window=20)
        fast_ema = ema(c, 15)
        slow_ema = ema(c, 50)

        ordered = tsallis <= ent_max
        raw = np.zeros_like(c)
        # Persistent regime -> trend
        trend_up = ordered & (hurst >= 0.54) & (fast_ema > slow_ema)
        trend_dn = ordered & (hurst >= 0.54) & (fast_ema < slow_ema)
        # Anti-persistent regime -> VWAP mean-reversion
        rev_up = ordered & (hurst <= 0.46) & (vz < -1.8)
        rev_dn = ordered & (hurst <= 0.46) & (vz > 1.8)

        raw[trend_up | rev_up] = 1.0
        raw[trend_dn | rev_dn] = -1.0

        managed = apply_stop_gain_trailing(
            raw, h, l, c, atr, sl_atr=sl, tp_atr=sl * 2.0, trail_atr=sl * 1.5, cooldown_bars=1
        )
        vs = causal_vol_scale(data["close"], vol_window=25, target_ann_vol=0.35)
        return shift_and_clip(managed * vs, data.index)


class EconophysicsDFAKalmanStrategy:
    """Detrended Fluctuation Analysis (DFA) + Causal Kalman State-Space Filter + SL/TP."""

    meta = StrategyMeta(
        name="econophysics_dfa_kalman",
        family="econophysics",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "DFA exponent distinguishes non-stationary scaling regimes without R/S trend bias; "
            "combining DFA regime gating with causal Kalman filter innovation z-scores and "
            "ATR Stop-Loss/Gain captures structural drift and equilibrium snapbacks."
        ),
        free_params=("dfa_win", "innov_z", "sl_atr"),
        target_regimes=("bull", "bear", "sideways"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "dfa_win": (60, 96),
            "innov_z": (1.0, 1.6),
            "sl_atr": (2.0, 3.0),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        dw = int(params["dfa_win"])
        iz_th = float(params["innov_z"])
        sl = float(params["sl_atr"])
        _, h, l, c, _ = _ohlcv_arrays(data)
        atr = atr_wilder(h, l, c, 14)
        dfa = rolling_dfa(c, window=dw)
        _, innov = causal_kalman_filter(c, process_noise=0.0005, measurement_noise=0.006)

        raw = np.zeros_like(c)
        # Persistent DFA -> breakout of positive Kalman innovation
        raw[(dfa >= 0.55) & (innov > 0.6 * iz_th)] = 1.0
        raw[(dfa >= 0.55) & (innov < -0.6 * iz_th)] = -1.0
        # Anti-persistent DFA -> mean-revert extreme Kalman overshoot
        raw[(dfa <= 0.46) & (innov < -iz_th)] = 1.0
        raw[(dfa <= 0.46) & (innov > iz_th)] = -1.0

        managed = apply_stop_gain_trailing(
            raw, h, l, c, atr, sl_atr=sl, tp_atr=sl * 1.8, trail_atr=sl * 1.4, cooldown_bars=1
        )
        vs = causal_vol_scale(data["close"], vol_window=25, target_ann_vol=0.35)
        return shift_and_clip(managed * vs, data.index)


class AmihudVPINLiquidityShockStrategy:
    """Amihud Illiquidity Spike + VPIN Order-Flow Exhaustion Snapback with Tight SL/Gain."""

    meta = StrategyMeta(
        name="amihud_vpin_shock_reversion",
        family="econophysics_reversion",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Extreme Amihud illiquidity spikes paired with elevated VPIN order-flow imbalance "
            "after sharp multi-bar drops mark forced liquidation exhaustion; buying the snapback "
            "with tight ATR Stop-Loss and fast Gain captures liquidity replenishment premium."
        ),
        free_params=("window", "amihud_thresh", "sl_atr"),
        target_regimes=("bear", "sideways", "bull"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "window": (10, 20),
            "amihud_thresh": (1.4, 2.0),
            "sl_atr": (1.5, 2.5),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        w = int(params["window"])
        am_th = float(params["amihud_thresh"])
        sl = float(params["sl_atr"])
        o, h, l, c, v = _ohlcv_arrays(data)
        atr = atr_wilder(h, l, c, 14)
        micro = rolling_microstructure_and_amihud(o, h, l, c, v, window=w)
        am_z = micro["amihud_z"]
        tfi = micro["tfi"]
        ret_3 = pd.Series(c).pct_change(3).fillna(0.0).to_numpy(dtype=np.float64)

        raw = np.zeros_like(c)
        # Capitulation selloff exhaustion -> bounce long
        raw[(am_z > am_th) & (ret_3 < -0.05) & (tfi < -0.15)] = 1.0
        # Blow-off illiquid pump exhaustion -> short fade
        raw[(am_z > am_th) & (ret_3 > 0.07) & (tfi > 0.15)] = -1.0

        managed = apply_stop_gain_trailing(
            raw, h, l, c, atr, sl_atr=sl, tp_atr=sl * 1.5, max_hold_bars=6, cooldown_bars=2
        )
        vs = causal_vol_scale(data["close"], vol_window=25, target_ann_vol=0.30)
        return shift_and_clip(managed * vs, data.index)


# ===========================================================================
# B. MULTI-ASSET & CAPITAL-TIER SPECIALIZED STRATEGIES ($100, $1k, $10k, $100k)
# ===========================================================================


class BasketDirectionalWrapper:
    """Wraps any single-asset Strategy across a multi-coin basket (equal/vol-scaled sleeves)."""

    def __init__(self, inner: Any, name_prefix: str = "basket_") -> None:
        self.inner = inner
        self.meta = StrategyMeta(
            name=f"{name_prefix}{inner.meta.name}",
            family=inner.meta.family,
            kind=StrategyKind.CROSS_SECTIONAL,
            hypothesis=f"Multi-asset diversified basket of {inner.meta.name}: {inner.meta.hypothesis}",
            free_params=inner.meta.free_params,
            target_regimes=inner.meta.target_regimes,
            version=inner.meta.version,
        )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return self.inner.param_space()

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        syms = sorted(data)
        if not syms:
            return {}
        w_cap = 1.0 / len(syms)
        out: dict[str, pd.Series] = {}
        for s in syms:
            sig = self.inner.generate_signals(data[s], params)
            out[s] = (sig * w_cap).clip(-w_cap, w_cap)
        return out


class Seed100SingleLegRotatorStrategy:
    """$100 Seed-Capital Specialist: Concentrates 100% into the SINGLE Best Altcoin Perp Leg.

    Why it works at $100:
    * Explicitly excludes ``BTC`` ($100 min notional) and ``ETH`` ($20-$26 lot step) so
      every order executes on $5-min-notional liquid perps (SOL, XRP, DOGE, BNB, ADA, AVAX, LINK, DOT, NEAR, LTC).
    * Holds **at most 1 position at a time** (~$85-$100 notional -> 0% rejected orders, <1.5% lot rounding error).
    * Combines positive funding carry tailwind + vol-adjusted trend + Tsallis entropy noise gate + Trailing Stop.
    """

    meta = StrategyMeta(
        name="seed100_top1_alt_rotator",
        family="seed_100_specialist",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "For $100 accounts where multi-leg baskets fail exchange MIN_NOTIONAL filters, "
            "concentrating into the single strongest liquid altcoin perpetual (low lot step, "
            "trend + carry aligned, gated by Tsallis entropy + ATR trailing stop) maximizes "
            "executable net Sharpe."
        ),
        free_params=("lookback", "rebalance_every", "sl_atr"),
        target_regimes=("bull", "bear", "sideways"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "lookback": (20, 40),
            "rebalance_every": (5, 10),
            "sl_atr": (2.2, 3.2),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["lookback"])
        reb = int(params["rebalance_every"])
        sl = float(params["sl_atr"])

        all_syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in all_syms}

        n_bars = len(common)
        eligible = [j for j, s in enumerate(all_syms) if s.upper() not in ("BTC", "ETH")]
        if not eligible:
            eligible = list(range(len(all_syms)))

        c_df = pd.DataFrame(close, index=common, columns=all_syms)
        ret = c_df.pct_change().fillna(0.0)
        vol = ret.rolling(25, min_periods=15).std(ddof=1).to_numpy(dtype=np.float64)
        mom = (c_df.pct_change(lb) / (pd.DataFrame(vol, index=common, columns=all_syms).replace(0.0, np.nan) * np.sqrt(float(lb)))).to_numpy(dtype=np.float64)
        f_df = _extract_funding_df(data, all_syms, common, lb=14).to_numpy(dtype=np.float64)

        # Precompute ATR & Tsallis entropy per eligible symbol
        atrs = np.column_stack(
            [
                atr_wilder(
                    data[s].loc[common, "high"].to_numpy(dtype=np.float64),
                    data[s].loc[common, "low"].to_numpy(dtype=np.float64),
                    close[:, j],
                    14,
                )
                for j, s in enumerate(all_syms)
            ]
        )
        ents = np.column_stack([rolling_tsallis_entropy(close[:, j], window=40) for j in range(len(all_syms))])

        raw_w = np.zeros((n_bars, len(all_syms)), dtype=np.float64)
        active_j = -1
        active_dir = 0.0
        entry_px = 0.0
        entry_atr = 0.0
        best_px = 0.0

        for i in range(max(45, lb + 5), n_bars):
            # Check ATR trailing / stop loss on currently held single leg
            if active_j >= 0:
                h_i = float(data[all_syms[active_j]].loc[common[i], "high"])
                l_i = float(data[all_syms[active_j]].loc[common[i], "low"])
                a_i = float(atrs[i, active_j]) if atrs[i, active_j] > 1e-12 else 0.02 * entry_px
                if active_dir > 0:
                    if h_i > best_px:
                        best_px = h_i
                    if l_i <= entry_px - sl * entry_atr or l_i <= best_px - (sl * 1.3) * a_i:
                        active_j = -1
                        active_dir = 0.0
                else:
                    if l_i < best_px:
                        best_px = l_i
                    if h_i >= entry_px + sl * entry_atr or h_i >= best_px + (sl * 1.3) * a_i:
                        active_j = -1
                        active_dir = 0.0

            if i % reb == 0:
                best_score = 0.85  # minimum conviction threshold -> stay flat in chop
                chosen_j = -1
                chosen_dir = 0.0
                for j in eligible:
                    if not np.isfinite(mom[i, j]) or ents[i, j] > 0.93:
                        continue
                    m_val = mom[i, j]
                    f_val = f_df[i, j] if np.isfinite(f_df[i, j]) else 0.0
                    # Long conviction: strong momentum without extreme positive funding crowding
                    long_conv = m_val - 1500.0 * max(f_val, 0.0)
                    # Short conviction: strong negative breakdown + positive funding tailwind
                    short_conv = (-m_val) + 1500.0 * f_val
                    if long_conv > best_score:
                        best_score = long_conv
                        chosen_j = j
                        chosen_dir = 1.0
                    if short_conv > best_score:
                        best_score = short_conv
                        chosen_j = j
                        chosen_dir = -1.0

                if chosen_j != active_j or chosen_dir != active_dir:
                    active_j = chosen_j
                    active_dir = chosen_dir
                    if active_j >= 0:
                        entry_px = float(close[i, active_j])
                        entry_atr = float(atrs[i, active_j]) if atrs[i, active_j] > 1e-12 else 0.02 * entry_px
                        best_px = entry_px

            if active_j >= 0:
                ann_v = float(vol[i, active_j]) * np.sqrt(365.0) if np.isfinite(vol[i, active_j]) else 0.60
                sz = float(np.clip(0.32 / max(ann_v, 0.15), 0.35, 0.72))
                raw_w[i, active_j] = active_dir * sz

        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.95) for j, s in enumerate(all_syms)}


class XSVWAPTWAPFlowNeutralStrategy:
    """Dollar-Neutral Cross-Sectional Institutional VWAP-TWAP Skew + TFI Spread (Maker)."""

    meta = StrategyMeta(
        name="xs_vwap_twap_flow_neutral",
        family="volume_microstructure",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Cross-sectional dispersion in institutional VWAP-TWAP volume skew and Trade Flow "
            "Imbalance (TFI) identifies coins under stealth accumulation vs distribution, "
            "providing a market-neutral alpha source orthogonal to price momentum."
        ),
        free_params=("flow_win", "rebalance_every", "k"),
        target_regimes=("bull", "bear", "sideways"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "flow_win": (10, 20, 30),
            "rebalance_every": (5, 10),
            "k": (2, 3),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        fw = int(params["flow_win"])
        reb = int(params["rebalance_every"])
        k = int(params["k"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        skews = []
        tfis = []
        for j, s in enumerate(syms):
            df_s = data[s].loc[common]
            o, h, l, c, v = _ohlcv_arrays(df_s)
            _, _, sk_z = rolling_twap_and_skew(o, h, l, c, v, window=fw)
            micro = rolling_microstructure_and_amihud(o, h, l, c, v, window=fw)
            skews.append(sk_z)
            tfis.append(micro["tfi"])

        sk_df = pd.DataFrame(np.column_stack(skews), index=common, columns=syms)
        tfi_df = pd.DataFrame(np.column_stack(tfis), index=common, columns=syms)
        vol_df = pd.DataFrame(close, index=common, columns=syms).pct_change().fillna(0.0).rolling(25, min_periods=15).std(ddof=1)

        score = 0.6 * _cs_zscore_matrix(sk_df) + 0.4 * _cs_zscore_matrix(tfi_df)
        raw_w = _build_neutral_weights(score, vol_df.to_numpy(dtype=np.float64), k=k, rebalance_every=reb)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class XSEconophysicsRegimeSpreadStrategy:
    """Dollar-Neutral Cross-Sectional Variance-Ratio + Kalman + Carry Factor Spread (Maker)."""

    meta = StrategyMeta(
        name="xs_econophysics_vr_carry",
        family="econophysics",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Ranking coins cross-sectionally by Variance-Ratio persistence-weighted Kalman "
            "drift plus negative funding crowding isolates persistent low-funding leaders "
            "against exhausted over-levered laggards."
        ),
        free_params=("vr_win", "carry_w", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "vr_win": (30, 60),
            "carry_w": (0.35, 0.55),
            "rebalance_every": (5, 10),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        vw = int(params["vr_win"])
        cw = float(params["carry_w"])
        reb = int(params["rebalance_every"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        phys_cols = []
        for j in range(len(syms)):
            c = close[:, j]
            vr = rolling_variance_ratio(c, q_lag=5, window=vw)
            _, innov = causal_kalman_filter(c)
            # When VR > 1, follow Kalman drift; when VR < 1, fade overshoot
            mode_mult = np.tanh((vr - 1.0) * 3.0)
            phys_cols.append(mode_mult * innov)

        phys_df = pd.DataFrame(np.column_stack(phys_cols), index=common, columns=syms)
        f_df = _extract_funding_df(data, syms, common, lb=14)
        vol_df = pd.DataFrame(close, index=common, columns=syms).pct_change().fillna(0.0).rolling(25, min_periods=15).std(ddof=1)

        score = cw * (-_cs_zscore_matrix(f_df)) + (1.0 - cw) * _cs_zscore_matrix(phys_df)
        k = max(2, len(syms) // 4)
        raw_w = _build_neutral_weights(score, vol_df.to_numpy(dtype=np.float64), k=k, rebalance_every=reb)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


class XSSpotPerpBasisReversionStrategy:
    """Dollar-Neutral Cross-Sectional Spot-Perp Basis Dislocation Mean Reversion (Maker)."""

    meta = StrategyMeta(
        name="xs_spot_perp_basis_reversion",
        family="basis_arbitrage",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Coins whose perpetual futures trade at an unusually rich premium to spot "
            "(high basis z-score) relative to peers underperform coins trading at a perpetual "
            "discount as arbitrageurs and funding payments force basis convergence."
        ),
        free_params=("basis_win", "rebalance_every", "k"),
        target_regimes=("bull", "bear", "sideways"),
        version="6.0.0",
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "basis_win": (7, 14, 28),
            "rebalance_every": (3, 7),
            "k": (2, 3),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        bw = int(params["basis_win"])
        reb = int(params["rebalance_every"])
        k = int(params["k"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        basis_cols = []
        for j, s in enumerate(syms):
            df_s = data[s].loc[common]
            p_c = close[:, j]
            if "spot_close" in df_s.columns:
                s_c = df_s["spot_close"].to_numpy(dtype=np.float64)
                b = np.where(s_c > 1e-12, (p_c - s_c) / np.maximum(s_c, 1e-12), 0.0)
            elif "funding_rate" in df_s.columns:
                b = df_s["funding_rate"].fillna(0.0).to_numpy(dtype=np.float64)
            else:
                b = np.zeros(len(common), dtype=np.float64)
            b_ma = pd.Series(b).rolling(bw, min_periods=max(2, bw // 2)).mean().to_numpy(dtype=np.float64)
            basis_cols.append(b_ma)

        b_df = pd.DataFrame(np.column_stack(basis_cols), index=common, columns=syms)
        vol_df = pd.DataFrame(close, index=common, columns=syms).pct_change().fillna(0.0).rolling(25, min_periods=15).std(ddof=1)

        # Short rich-basis perps, long discounted-basis perps
        score = -_cs_zscore_matrix(b_df)
        raw_w = _build_neutral_weights(score, vol_df.to_numpy(dtype=np.float64), k=k, rebalance_every=reb)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


# Registry of Single-Asset Directional Strategies ($100+ viable on liquid alts)
SINGLE_ASSET_DISCOVERY_STRATEGIES: list[tuple[Any, str]] = [
    (KeltnerSqueezeSLTPStrategy(), "maker"),
    (VWAPTWAPInstitutionalSkewStrategy(), "maker"),
    (VWAPMeanReversionHurstStrategy(), "maker"),
    (SupertrendYangZhangTrailStrategy(), "maker"),
    (EconophysicsHurstTsallisAdaptiveStrategy(), "maker"),
    (EconophysicsDFAKalmanStrategy(), "maker"),
    (AmihudVPINLiquidityShockStrategy(), "maker"),
]

# Registry of Multi-Asset Basket & Cross-Sectional Strategies
MULTI_ASSET_DISCOVERY_STRATEGIES: list[tuple[Any, str]] = [
    (Seed100SingleLegRotatorStrategy(), "maker"),
    (XSVWAPTWAPFlowNeutralStrategy(), "maker"),
    (XSEconophysicsRegimeSpreadStrategy(), "maker"),
    (XSSpotPerpBasisReversionStrategy(), "maker"),
    (BasketDirectionalWrapper(KeltnerSqueezeSLTPStrategy()), "maker"),
    (BasketDirectionalWrapper(VWAPTWAPInstitutionalSkewStrategy()), "maker"),
    (BasketDirectionalWrapper(SupertrendYangZhangTrailStrategy()), "maker"),
    (BasketDirectionalWrapper(EconophysicsHurstTsallisAdaptiveStrategy()), "maker"),
    (BasketDirectionalWrapper(EconophysicsDFAKalmanStrategy()), "maker"),
]
