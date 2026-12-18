"""Crypto-Native Microstructure & Asymmetric Families (Funding Alpha, OI Trend, XS Funding Spread).

Every strategy here exploits structural features unique to crypto perpetual markets,
with <= 4 free parameters and strict 1-bar causal lag via ``shift_and_clip``.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..domain.strategy import StrategyKind, StrategyMeta
from .base_helpers import causal_vol_scale, shift_and_clip
from .cross_sectional import _align_close_matrix, _build_neutral_weights


class FundingExtremeContrarianStrategy:
    """Directional contrarian signal driven by real historical funding rate crowding.

    Requires ``funding_rate`` column attached causally (backward-aligned) onto OHLCV.
    Economic rationale: extreme positive funding reflects overcrowded retail long
    leverage vulnerable to flush; extreme negative funding reflects panic shorting
    vulnerable to short squeezes.
    """

    meta = StrategyMeta(
        name="funding_extreme_contrarian",
        family="funding_microstructure",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Extreme rolling funding rate z-scores identify overcrowded leveraged positioning "
            "that precedes directional squeezes and mean-reversion unwinds."
        ),
        free_params=("funding_avg_bars", "z_window", "z_threshold", "hold_bars"),
        target_regimes=("bull", "bear", "sideways"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "funding_avg_bars": (6, 18),
            "z_window": (120, 240),
            "z_threshold": (1.8, 2.5),
            "hold_bars": (6, 18, 36),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        if "funding_rate" not in data.columns:
            return pd.Series(0.0, index=data.index, dtype=np.float64, name="position")

        avg_b = int(params["funding_avg_bars"])
        zw = int(params["z_window"])
        thr = float(params["z_threshold"])
        hold = max(1, int(params["hold_bars"]))

        fr = data["funding_rate"].astype(np.float64).fillna(0.0)
        f_smooth = fr.rolling(avg_b, min_periods=max(2, avg_b // 2)).mean()
        f_mean = f_smooth.rolling(zw, min_periods=zw // 2).mean()
        f_std = f_smooth.rolling(zw, min_periods=zw // 2).std(ddof=1)
        fz = ((f_smooth - f_mean) / f_std.replace(0.0, np.nan)).to_numpy(dtype=np.float64)

        n = len(data)
        state = np.zeros(n, dtype=np.float64)
        cur = 0.0
        rem = 0
        for i in range(n):
            if rem > 0:
                state[i] = cur
                rem -= 1
                if rem == 0:
                    cur = 0.0
                continue
            zi = fz[i]
            if not np.isfinite(zi):
                continue
            if zi >= thr:
                cur = -1.0  # overcrowded longs -> fade short (also collects positive funding!)
                rem = hold
                state[i] = cur
            elif zi <= -thr:
                cur = 1.0   # overcrowded shorts -> squeeze long (also collects negative funding!)
                rem = hold
                state[i] = cur

        scale = causal_vol_scale(data["close"], vol_window=30, target_ann_vol=0.25)
        return shift_and_clip(state * scale, data.index)


class OIDivergenceTrendStrategy:
    """Trend following confirmed by Open Interest expansion (new money entering trend)."""

    meta = StrategyMeta(
        name="oi_confirmed_trend",
        family="trend_following",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Price breakouts accompanied by expanding Open Interest indicate fresh institutional "
            "positioning rather than short-covering exhaustion, improving trend persistence."
        ),
        free_params=("price_window", "oi_window", "oi_min_change", "vol_window"),
        target_regimes=("bull", "bear"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "price_window": (20, 50, 100),
            "oi_window": (12, 30),
            "oi_min_change": (0.0, 0.03),
            "vol_window": (20, 50),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        pw = int(params["price_window"])
        oiw = int(params["oi_window"])
        oi_thr = float(params["oi_min_change"])
        vw = int(params["vol_window"])

        close = data["close"].astype(np.float64)
        ema_p = close.ewm(span=pw, adjust=False, min_periods=pw).mean().to_numpy(dtype=np.float64)
        c = close.to_numpy(dtype=np.float64)

        has_oi = "open_interest" in data.columns and data["open_interest"].notna().mean() > 0.5
        if has_oi:
            oi = data["open_interest"].astype(np.float64).ffill()
            oi_chg = oi.pct_change(oiw).to_numpy(dtype=np.float64)
            oi_expanding = np.isfinite(oi_chg) & (oi_chg >= oi_thr)
        else:
            # Fallback to volume expansion proxy when OI series is unavailable
            vol = data["volume"].astype(np.float64)
            v_ratio = (vol.rolling(oiw).mean() / vol.rolling(oiw * 3).mean().replace(0.0, np.nan)).to_numpy()
            oi_expanding = np.isfinite(v_ratio) & (v_ratio >= 1.0 + oi_thr)

        state = np.zeros(len(data), dtype=np.float64)
        cur = 0.0
        for i in range(len(data)):
            if not np.isfinite(ema_p[i]):
                continue
            if cur == 0.0:
                if oi_expanding[i]:
                    if c[i] > ema_p[i]:
                        cur = 1.0
                    elif c[i] < ema_p[i]:
                        cur = -1.0
            elif cur > 0.0 and c[i] < ema_p[i]:
                cur = 0.0
            elif cur < 0.0 and c[i] > ema_p[i]:
                cur = 0.0
            state[i] = cur

        scale = causal_vol_scale(close, vol_window=vw, target_ann_vol=0.25)
        return shift_and_clip(state * scale, data.index)


class AsymmetricCryptoTrendStrategy:
    """Long-biased trend/breakout capturing positive crypto drift while flatting in bear regimes."""

    meta = StrategyMeta(
        name="asymmetric_crypto_trend",
        family="trend_following",
        kind=StrategyKind.DIRECTIONAL,
        hypothesis=(
            "Major crypto assets exhibit positive long-term drift and violent bear-market "
            "short squeezes; going long on confirmed uptrends and flatting in downtrends "
            "avoids short-squeeze whipsaw and negative funding bleed."
        ),
        free_params=("fast_ema", "slow_ema", "breakout_window", "vol_window"),
        target_regimes=("bull", "sideways"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "fast_ema": (15, 30),
            "slow_ema": (60, 120, 200),
            "breakout_window": (20, 50),
            "vol_window": (20, 50),
        }

    def generate_signals(self, data: pd.DataFrame, params: Mapping[str, Any]) -> pd.Series:
        f_w = int(params["fast_ema"])
        s_w = int(params["slow_ema"])
        bo_w = int(params["breakout_window"])
        vol_w = int(params["vol_window"])

        close = data["close"].astype(np.float64)
        high = data["high"].astype(np.float64)
        low = data["low"].astype(np.float64)
        c = close.to_numpy(dtype=np.float64)
        ema_f = close.ewm(span=f_w, adjust=False, min_periods=f_w).mean().to_numpy(dtype=np.float64)
        ema_s = close.ewm(span=s_w, adjust=False, min_periods=s_w).mean().to_numpy(dtype=np.float64)
        hh = high.rolling(bo_w, min_periods=bo_w).max().shift(1).to_numpy(dtype=np.float64)
        ll_exit = low.rolling(max(10, bo_w // 2), min_periods=max(10, bo_w // 2)).min().shift(1).to_numpy(dtype=np.float64)

        state = np.zeros(len(data), dtype=np.float64)
        cur = 0.0
        for i in range(len(data)):
            if not (np.isfinite(ema_f[i]) and np.isfinite(ema_s[i]) and np.isfinite(hh[i])):
                continue
            uptrend = ema_f[i] > ema_s[i]
            if cur == 0.0:
                if uptrend and c[i] > hh[i]:
                    cur = 1.0
            else:
                if (not uptrend) or (np.isfinite(ll_exit[i]) and c[i] < ll_exit[i]):
                    cur = 0.0
            state[i] = cur

        scale = causal_vol_scale(close, vol_window=vol_w, target_ann_vol=0.25)
        return shift_and_clip(state * scale, data.index)


class CrossSectionalFundingSpreadStrategy:
    """Dollar-neutral cross-sectional perp strategy: short highest-funding / long lowest-funding coins."""

    meta = StrategyMeta(
        name="xs_funding_spread_neutral",
        family="cross_sectional",
        kind=StrategyKind.CROSS_SECTIONAL,
        hypothesis=(
            "Cross-sectionally shorting perpetuals with the highest positive funding and "
            "buying those with the lowest funding earns a positive net funding carry spread "
            "while fading overcrowded altcoin positioning dollar-neutrally."
        ),
        free_params=("funding_lookback", "k", "rebalance_every"),
        target_regimes=("bull", "bear", "sideways"),
    )

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        return {
            "funding_lookback": (12, 36, 72),
            "k": (2, 3),
            "rebalance_every": (6, 18),
        }

    def generate_signals(
        self,
        data: Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> dict[str, pd.Series]:
        lb = int(params["funding_lookback"])
        k = int(params["k"])
        reb = int(params["rebalance_every"])

        syms, common, close = _align_close_matrix(data)
        if close.size == 0:
            return {s: pd.Series(dtype=np.float64) for s in syms}

        # Check funding availability across panels
        f_cols = []
        for s in syms:
            df_s = data[s].loc[common]
            if "funding_rate" in df_s.columns:
                f_cols.append(df_s["funding_rate"].fillna(0.0).to_numpy(dtype=np.float64))
            else:
                f_cols.append(np.zeros(len(common), dtype=np.float64))
        f_mat = pd.DataFrame(np.column_stack(f_cols), index=common, columns=syms)
        f_score = f_mat.rolling(lb, min_periods=max(3, lb // 2)).mean().to_numpy(dtype=np.float64)

        c_df = pd.DataFrame(close, index=common, columns=syms)
        vol = c_df.pct_change().fillna(0.0).rolling(30, min_periods=20).std(ddof=1).to_numpy(dtype=np.float64)

        # invert=True -> long lowest funding, short highest funding!
        raw_w = _build_neutral_weights(f_score, vol, k=k, rebalance_every=reb, invert=True)
        return {s: shift_and_clip(raw_w[:, j], common, max_abs=0.5) for j, s in enumerate(syms)}
