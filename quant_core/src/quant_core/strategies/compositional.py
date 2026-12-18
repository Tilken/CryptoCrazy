"""Compositional Strategy Synthesizer (Entry × Econophysics/Microstructure Filter × SL/TP Exit).

Generates hundreds of structurally distinct, economically coherent, 100% causal
strategies across:
1. **Single-Asset Directional ($100+ Viable)** — Keltner, TTM Squeeze, VWAP, TWAP Skew,
   Supertrend, KAMA, Kalman, Donchian, Amihud/VPIN, TSMOM combined with Hurst, Tsallis,
   DFA, Variance Ratio, Yang-Zhang/Hill, and Funding filters + ATR Stop/Gain/Trailing.
2. **Cross-Sectional Market-Neutral Factor Pairs ($1k–$100k)** — Pairwise combinations of
   8 orthogonal crypto factors (Funding Carry, Vol-Adj Momentum, VWAP-TWAP Institutional Skew,
   Spot-Perp Basis, Kalman-VR Persistence, Amihud Liquidity Reversal, Low Yang-Zhang Vol,
   and KAMA Efficiency) with Maker rebalancing.
3. **Concentrated Top-K Dynamic Altcoin Rotators ($100 Top-1 & $1,000 Top-2)**.
"""

from __future__ import annotations

import itertools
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
from .round4 import _cs_zscore_matrix


def _arrays(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    v = df["volume"].to_numpy(dtype=np.float64) if "volume" in df.columns else np.ones_like(c)
    return o, h, l, c, v


# ---------------------------------------------------------------------------
# Modular Entry Blocks (returns raw conviction in [-1, 0, +1])
# ---------------------------------------------------------------------------
TREND_ENTRIES: tuple[str, ...] = (
    "keltner_break",
    "ttm_squeeze",
    "vwap_twap_skew",
    "supertrend",
    "kama_break",
    "donchian_break",
    "kalman_trend",
)

REVERSION_ENTRIES: tuple[str, ...] = (
    "vwap_z_rev",
    "keltner_fade",
    "kalman_rev",
    "amihud_vpin_rev",
)

TREND_FILTERS: tuple[str, ...] = (
    "tsallis_ordered",
    "hurst_persistent",
    "dfa_persistent",
    "vr_momentum",
    "funding_uncrowded",
    "yz_hill_guard",
    "unfiltered",
)

REVERSION_FILTERS: tuple[str, ...] = (
    "hurst_antipersistent",
    "dfa_antipersistent",
    "vr_reversion",
    "tsallis_ordered",
    "funding_uncrowded",
    "yz_hill_guard",
)

TREND_EXITS: tuple[str, ...] = (
    "chandelier_trail",
    "sl_tp_3r",
    "sl_tp_2r",
)

REVERSION_EXITS: tuple[str, ...] = (
    "fast_timestop",
    "sl_tp_1_5r",
)


def _compute_entry(entry_id: str, df: pd.DataFrame, lookback: int) -> np.ndarray:
    o, h, l, c, v = _arrays(df)
    lb = max(6, int(lookback))
    raw = np.zeros_like(c)

    if entry_id == "keltner_break":
        _, up, lo, _ = keltner_channels(h, l, c, ema_period=lb, atr_period=14, atr_mult=1.8)
        raw[c > up] = 1.0
        raw[c < lo] = -1.0
    elif entry_id == "keltner_fade":
        _, up, lo, _ = keltner_channels(h, l, c, ema_period=lb, atr_period=14, atr_mult=2.2)
        raw[c < lo] = 1.0
        raw[c > up] = -1.0
    elif entry_id == "ttm_squeeze":
        sq_on, sq_rel, osc = ttm_squeeze(h, l, c, period=lb, bb_mult=2.0, kc_mult=1.5)
        _, up, lo, _ = keltner_channels(h, l, c, ema_period=lb, atr_period=lb, atr_mult=1.4)
        raw[(sq_rel | (~sq_on)) & (c > up) & (osc > 0.2)] = 1.0
        raw[(sq_rel | (~sq_on)) & (c < lo) & (osc < -0.2)] = -1.0
    elif entry_id == "vwap_twap_skew":
        vwap, _, _ = rolling_vwap(h, l, c, v, window=lb)
        _, _, sk_z = rolling_twap_and_skew(o, h, l, c, v, window=lb)
        raw[(sk_z > 0.9) & (c > vwap)] = 1.0
        raw[(sk_z < -0.9) & (c < vwap)] = -1.0
    elif entry_id == "vwap_z_rev":
        _, _, vz = rolling_vwap(h, l, c, v, window=lb)
        raw[vz < -1.85] = 1.0
        raw[vz > 1.85] = -1.0
    elif entry_id == "supertrend":
        st_d, _ = supertrend(h, l, c, atr_period=lb, multiplier=2.8)
        raw = st_d.copy()
    elif entry_id == "kama_break":
        kama, er = kama_and_er(c, er_window=lb, fast_period=2, slow_period=30)
        atr = atr_wilder(h, l, c, 14)
        valid = np.isfinite(kama)
        raw[valid & (er >= 0.32) & (c > kama + 0.5 * atr)] = 1.0
        raw[valid & (er >= 0.32) & (c < kama - 0.5 * atr)] = -1.0
    elif entry_id == "donchian_break":
        hh = pd.Series(h).shift(1).rolling(lb, min_periods=lb).max().to_numpy(dtype=np.float64)
        ll = pd.Series(l).shift(1).rolling(lb, min_periods=lb).min().to_numpy(dtype=np.float64)
        raw[np.isfinite(hh) & (c > hh)] = 1.0
        raw[np.isfinite(ll) & (c < ll)] = -1.0
    elif entry_id == "kalman_trend":
        _, innov = causal_kalman_filter(c, process_noise=0.0005, measurement_noise=0.007)
        slow_e = ema(c, lb * 2)
        raw[(innov > 0.85) & (c > slow_e)] = 1.0
        raw[(innov < -0.85) & (c < slow_e)] = -1.0
    elif entry_id == "kalman_rev":
        _, innov = causal_kalman_filter(c, process_noise=0.0004, measurement_noise=0.006)
        raw[innov < -1.65] = 1.0
        raw[innov > 1.65] = -1.0
    elif entry_id == "amihud_vpin_rev":
        micro = rolling_microstructure_and_amihud(o, h, l, c, v, window=lb)
        r3 = pd.Series(c).pct_change(3).fillna(0.0).to_numpy(dtype=np.float64)
        raw[(micro["amihud_z"] > 1.5) & (r3 < -0.045) & (micro["tfi"] < -0.10)] = 1.0
        raw[(micro["amihud_z"] > 1.5) & (r3 > 0.060) & (micro["tfi"] > 0.10)] = -1.0
    return raw


def _apply_regime_filter(filter_id: str, raw: np.ndarray, df: pd.DataFrame) -> np.ndarray:
    if filter_id == "unfiltered":
        return raw
    o, h, l, c, _ = _arrays(df)
    out = raw.copy()

    if filter_id == "hurst_persistent":
        hr = rolling_hurst_rs(c, window=64)
        out[hr < 0.53] = 0.0
    elif filter_id == "hurst_antipersistent":
        hr = rolling_hurst_rs(c, window=64)
        out[hr > 0.50] = 0.0
    elif filter_id == "tsallis_ordered":
        ts = rolling_tsallis_entropy(c, window=45, q=1.5, n_bins=12)
        out[ts > 0.90] = 0.0
    elif filter_id == "dfa_persistent":
        dfa = rolling_dfa(c, window=72)
        out[dfa < 0.53] = 0.0
    elif filter_id == "dfa_antipersistent":
        dfa = rolling_dfa(c, window=72)
        out[dfa > 0.49] = 0.0
    elif filter_id == "vr_momentum":
        vr = rolling_variance_ratio(c, q_lag=5, window=50)
        out[vr < 1.04] = 0.0
    elif filter_id == "vr_reversion":
        vr = rolling_variance_ratio(c, q_lag=5, window=50)
        out[vr > 0.96] = 0.0
    elif filter_id == "yz_hill_guard":
        hill = rolling_hill_tail_alpha(c, window=70)
        yz = yang_zhang_vol(o, h, l, c, window=20)
        yz_med = pd.Series(yz).rolling(90, min_periods=20).median().to_numpy(dtype=np.float64)
        panic = (hill < 1.65) | (np.isfinite(yz_med) & (yz > 2.2 * yz_med))
        out[panic] = 0.0
    elif filter_id == "funding_uncrowded":
        if "funding_rate" in df.columns:
            fr = df["funding_rate"].fillna(0.0)
            fma = fr.rolling(9, min_periods=3).mean().to_numpy(dtype=np.float64)
            # Block longs during extreme positive funding mania; block shorts during negative squeeze
            out[(out > 0.0) & (fma > 0.00035)] = 0.0
            out[(out < 0.0) & (fma < -0.00015)] = 0.0
    return out


def _apply_exit_block(exit_id: str, gated: np.ndarray, df: pd.DataFrame, sl_atr: float) -> np.ndarray:
    _, h, l, c, _ = _arrays(df)
    atr = atr_wilder(h, l, c, 14)
    sl = float(sl_atr)
    if exit_id == "chandelier_trail":
        return apply_stop_gain_trailing(gated, h, l, c, atr, sl_atr=sl, tp_atr=0.0, trail_atr=sl * 1.4, cooldown_bars=1)
    if exit_id == "sl_tp_3r":
        return apply_stop_gain_trailing(gated, h, l, c, atr, sl_atr=sl, tp_atr=sl * 3.0, trail_atr=sl * 1.6, cooldown_bars=1)
    if exit_id == "sl_tp_2r":
        return apply_stop_gain_trailing(gated, h, l, c, atr, sl_atr=sl, tp_atr=sl * 2.0, trail_atr=0.0, cooldown_bars=1)
    if exit_id == "sl_tp_1_5r":
        return apply_stop_gain_trailing(gated, h, l, c, atr, sl_atr=sl, tp_atr=sl * 1.5, trail_atr=0.0, cooldown_bars=1)
    if exit_id == "fast_timestop":
        return apply_stop_gain_trailing(gated, h, l, c, atr, sl_atr=sl, tp_atr=sl * 1.4, max_hold_bars=7, cooldown_bars=2)
    return gated


class CompositionalDirectionalStrategy:
    """Synthesized Single-Asset Strategy (Entry × Regime Filter × SL/TP Exit, 6 configs)."""

    def __init__(self, entry_id: str, filter_id: str, exit_id: str, is_reversion: bool = False) -> None:
        self.entry_id = entry_id
        self.filter_id = filter_id
        self.exit_id = exit_id
        self.is_reversion = is_reversion
        name = f"comp_{entry_id}__{filter_id}__{exit_id}"
        fam = "comp_reversion" if is_reversion else "comp_trend"
        regs = ("sideways", "bear") if is_reversion else ("bull", "bear")
        self.meta = StrategyMeta(
            name=name,
            family=fam,
            kind=StrategyKind.DIRECTIONAL,
            hypothesis=f"Compositional causal strategy: entry={entry_id}, filter={filter_id}, exit={exit_id}.",
            free_params=("lookback", "sl_atr"),
            target_regimes=regs,
            version="7.0.0",
        )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        lbs = (12, 20, 30) if self.is_reversion else (14, 24, 38)
        sls = (1.6, 2.4) if self.is_reversion else (2.0, 3.0)
        return {"lookback": lbs, "sl_atr": sls}

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        lb = int(params["lookback"])
        sl = float(params["sl_atr"])
        raw = _compute_entry(self.entry_id, data, lb)
        gated = _apply_regime_filter(self.filter_id, raw, data)
        managed = _apply_exit_block(self.exit_id, gated, data, sl)
        vs = causal_vol_scale(data["close"], vol_window=25, target_ann_vol=0.32)
        return shift_and_clip(managed * vs, data.index)


# ---------------------------------------------------------------------------
# Synthesized Cross-Sectional 2-Factor Market-Neutral Strategies (28 pairs!)
# ---------------------------------------------------------------------------
XS_FACTORS: tuple[str, ...] = (
    "carry_neg_funding",
    "vol_adj_mom",
    "vwap_twap_skew",
    "spot_perp_basis_rev",
    "kalman_vr_persist",
    "amihud_shock_rev",
    "low_yangzhang_vol",
    "kama_efficiency_drift",
)


def _compute_xs_factor_matrix(
    factor_id: str,
    data: Mapping[str, pd.DataFrame],
    syms: list[str],
    common: pd.DatetimeIndex,
    close: np.ndarray,
    lb: int,
) -> np.ndarray:
    c_df = pd.DataFrame(close, index=common, columns=syms)

    if factor_id == "carry_neg_funding":
        cols = [
            data[s].loc[common, "funding_rate"].fillna(0.0).to_numpy(dtype=np.float64)
            if "funding_rate" in data[s].columns
            else np.zeros(len(common), dtype=np.float64)
            for s in syms
        ]
        f_df = pd.DataFrame(np.column_stack(cols), index=common, columns=syms).rolling(14, min_periods=4).mean()
        return -_cs_zscore_matrix(f_df)

    if factor_id == "vol_adj_mom":
        vol = c_df.pct_change().fillna(0.0).rolling(25, min_periods=15).std(ddof=1)
        mom = c_df.pct_change(lb) / (vol.replace(0.0, np.nan) * np.sqrt(float(lb)))
        return _cs_zscore_matrix(mom)

    if factor_id == "vwap_twap_skew":
        cols = []
        for s in syms:
            o, h, l, c, v = _arrays(data[s].loc[common])
            _, _, sk_z = rolling_twap_and_skew(o, h, l, c, v, window=lb)
            cols.append(sk_z)
        return _cs_zscore_matrix(pd.DataFrame(np.column_stack(cols), index=common, columns=syms))

    if factor_id == "spot_perp_basis_rev":
        cols = []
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
            cols.append(pd.Series(b).rolling(max(5, lb // 2), min_periods=2).mean().to_numpy(dtype=np.float64))
        return -_cs_zscore_matrix(pd.DataFrame(np.column_stack(cols), index=common, columns=syms))

    if factor_id == "kalman_vr_persist":
        cols = []
        for j in range(len(syms)):
            vr = rolling_variance_ratio(close[:, j], q_lag=5, window=max(25, lb))
            _, innov = causal_kalman_filter(close[:, j])
            cols.append(np.tanh((vr - 1.0) * 3.0) * innov)
        return _cs_zscore_matrix(pd.DataFrame(np.column_stack(cols), index=common, columns=syms))

    if factor_id == "amihud_shock_rev":
        cols = []
        for j, s in enumerate(syms):
            o, h, l, c, v = _arrays(data[s].loc[common])
            micro = rolling_microstructure_and_amihud(o, h, l, c, v, window=max(7, lb // 2))
            r5 = pd.Series(c).pct_change(5).fillna(0.0).to_numpy(dtype=np.float64)
            # Oversold illiquid coin -> positive reversal score
            cols.append(-r5 * np.clip(micro["amihud_z"], 0.0, 3.0))
        return _cs_zscore_matrix(pd.DataFrame(np.column_stack(cols), index=common, columns=syms))

    if factor_id == "low_yangzhang_vol":
        cols = []
        for s in syms:
            o, h, l, c, _ = _arrays(data[s].loc[common])
            cols.append(yang_zhang_vol(o, h, l, c, window=max(14, lb)))
        # Betting-against-beta / low-volatility anomaly: prefer lower realized YZ vol
        return -_cs_zscore_matrix(pd.DataFrame(np.column_stack(cols), index=common, columns=syms))

    if factor_id == "kama_efficiency_drift":
        cols = []
        for j in range(len(syms)):
            c = close[:, j]
            kama, er = kama_and_er(c, er_window=max(10, lb))
            sign = np.sign(c - np.nan_to_num(kama, nan=c))
            cols.append(er * sign)
        return _cs_zscore_matrix(pd.DataFrame(np.column_stack(cols), index=common, columns=syms))

    return np.zeros_like(close)


class CompositionalCrossSectionalStrategy:
    """Dollar-Neutral 2-Factor Cross-Sectional Strategy across the Expanded Universe (8 configs)."""

    def __init__(self, factor_a: str, factor_b: str) -> None:
        self.factor_a = factor_a
        self.factor_b = factor_b
        self.meta = StrategyMeta(
            name=f"xs_pair__{factor_a}__{factor_b}",
            family="comp_cross_sectional",
            kind=StrategyKind.CROSS_SECTIONAL,
            hypothesis=f"Dollar-neutral cross-sectional blend of {factor_a} and {factor_b} with inverse-vol leg sizing.",
            free_params=("lookback", "weight_a", "rebalance_every"),
            target_regimes=("bull", "bear", "sideways"),
            version="7.0.0",
        )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "lookback": (18, 36),
            "weight_a": (0.4, 0.65),
            "rebalance_every": (5, 10),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["lookback"])
        wa = float(params["weight_a"])
        reb = int(params["rebalance_every"])
        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        za = _compute_xs_factor_matrix(self.factor_a, data, syms, common, close, lb)
        zb = _compute_xs_factor_matrix(self.factor_b, data, syms, common, close, lb)
        score = wa * za + (1.0 - wa) * zb
        vol_df = pd.DataFrame(close, index=common, columns=syms).pct_change().fillna(0.0).rolling(25, min_periods=15).std(ddof=1)
        k = max(2, min(5, len(syms) // 5))
        raw_w = _build_neutral_weights(score, vol_df.to_numpy(dtype=np.float64), k=k, rebalance_every=reb)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}


def build_compositional_strategy_stream(
    *,
    single_coins_1d: Sequence[str],
    single_coins_4h: Sequence[str],
    include_timeframes: Sequence[str] = ("1d", "4h"),
) -> list[tuple[str, Any, str, str]]:
    """Build an interleaved stream of ``(task_id, strategy_obj, target_symbol_or_BASKET, timeframe)``.

    Interleaves Cross-Sectional Factor Pairs, Multi-Asset Baskets, and Single-Coin $100
    Compositional Strategies so even a 5-minute run samples high variety, while a 2h–8h
    or Continuous run systematically explores 2,000+ distinct hypotheses without duplicates!
    """
    tfs = list(include_timeframes)

    # 1. 28 Cross-Sectional 2-Factor Pairs across timeframes
    xs_tasks: list[tuple[str, Any, str, str]] = []
    for fa, fb in itertools.combinations(XS_FACTORS, 2):
        strat = CompositionalCrossSectionalStrategy(fa, fb)
        for tf in tfs:
            xs_tasks.append((f"{strat.meta.name}|BASKET|{tf}", strat, "BASKET", tf))

    # 2. Economically-coherent Single-Coin $100 Directional Combinations
    trend_combos = [
        CompositionalDirectionalStrategy(e, f, x, is_reversion=False)
        for e, f, x in itertools.product(TREND_ENTRIES, TREND_FILTERS, TREND_EXITS)
    ]
    rev_combos = [
        CompositionalDirectionalStrategy(e, f, x, is_reversion=True)
        for e, f, x in itertools.product(REVERSION_ENTRIES, REVERSION_FILTERS, REVERSION_EXITS)
    ]

    # Interleave trend & reversion templates
    dir_templates: list[CompositionalDirectionalStrategy] = []
    for i in range(max(len(trend_combos), len(rev_combos))):
        if i < len(trend_combos):
            dir_templates.append(trend_combos[i])
        if i < len(rev_combos):
            dir_templates.append(rev_combos[i])

    # Round-robin across templates AND coins so every minute explores maximum structural diversity
    # (instead of testing 1 template on 60 coins before trying template #2!)
    single_tasks: list[tuple[str, Any, str, str]] = []
    coins_by_tf = {
        tf: list(single_coins_1d if tf == "1d" else single_coins_4h)
        for tf in tfs
        if (single_coins_1d if tf == "1d" else single_coins_4h)
    }
    active_tfs = list(coins_by_tf.keys())
    if active_tfs and dir_templates:
        max_coins = max(len(v) for v in coins_by_tf.values())
        seen_pairs: set[str] = set()
        for round_idx in range(max_coins):
            for t_idx, tmpl in enumerate(dir_templates):
                tf = active_tfs[(t_idx + round_idx) % len(active_tfs)]
                c_list = coins_by_tf[tf]
                c_sym = c_list[(t_idx + round_idx) % len(c_list)]
                key = f"{tmpl.meta.name}|{c_sym}|{tf}"
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    single_tasks.append((key, tmpl, c_sym, tf))
        # Append any remaining (template, tf, coin) combinations for deep multi-hour runs
        for tmpl in dir_templates:
            for tf in active_tfs:
                for c_sym in coins_by_tf[tf]:
                    key = f"{tmpl.meta.name}|{c_sym}|{tf}"
                    if key not in seen_pairs:
                        seen_pairs.add(key)
                        single_tasks.append((key, tmpl, c_sym, tf))

    # Interleave: 1 XS multi-asset pair every 3 single-coin $100 tasks -> rich diversity from minute 1!
    stream: list[tuple[str, Any, str, str]] = []
    xi = 0
    si = 0
    while xi < len(xs_tasks) or si < len(single_tasks):
        if xi < len(xs_tasks):
            stream.append(xs_tasks[xi])
            xi += 1
        for _ in range(3):
            if si < len(single_tasks):
                stream.append(single_tasks[si])
                si += 1
    return stream
