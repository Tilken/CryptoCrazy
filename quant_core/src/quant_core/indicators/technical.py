"""Causal Technical, Channel & Institutional Volume Anchor Indicators (Numba/NumPy).

Includes:
* Wilder ATR, EMA, RSI
* Keltner Channels + Bollinger/Keltner TTM Squeeze
* Rolling VWAP & Z-Score Bands
* Rolling TWAP & Institutional VWAP-TWAP Volume Skew
* Supertrend (Numba ratcheting ATR stop-and-reverse)
* Kaufman Adaptive Moving Average (KAMA) & Efficiency Ratio (ER)
* Yang-Zhang Drift-Independent OHLC Volatility
"""

from __future__ import annotations

import numba
import numpy as np
import pandas as pd


def ema(arr: np.ndarray, span: int) -> np.ndarray:
    s = pd.Series(np.asarray(arr, dtype=np.float64))
    return s.ewm(span=max(2, int(span)), adjust=False, min_periods=max(2, int(span) // 2)).mean().to_numpy(dtype=np.float64)


def atr_wilder(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    h = np.asarray(high, dtype=np.float64)
    l = np.asarray(low, dtype=np.float64)
    c = np.asarray(close, dtype=np.float64)
    prev_c = np.empty_like(c)
    prev_c[0] = c[0]
    prev_c[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    alpha = 1.0 / max(1, int(period))
    return pd.Series(tr).ewm(alpha=alpha, adjust=False, min_periods=max(2, int(period) // 2)).mean().to_numpy(dtype=np.float64)


def keltner_channels(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    ema_period: int = 20,
    atr_period: int = 14,
    atr_mult: float = 2.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return ``(mid, upper, lower, normalized_pos)`` where ``normalized_pos = (close - mid) / (atr_mult * atr)``."""
    c = np.asarray(close, dtype=np.float64)
    mid = ema(c, ema_period)
    atr = atr_wilder(high, low, c, atr_period)
    band = float(atr_mult) * atr
    upper = mid + band
    lower = mid - band
    with np.errstate(divide="ignore", invalid="ignore"):
        pos = np.where(band > 1e-12, (c - mid) / band, 0.0)
    return mid, upper, lower, np.nan_to_num(pos, nan=0.0, posinf=0.0, neginf=0.0)


def ttm_squeeze(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 20,
    bb_mult: float = 2.0,
    kc_mult: float = 1.5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """John Carter TTM Squeeze: Bollinger Bands inside Keltner Channels + momentum oscillator.

    Returns ``(squeeze_on_bool, squeeze_release_bool, norm_momentum)``.
    ``squeeze_release_bool[i]`` is True when bar ``i-1`` was compressed inside Keltner and bar ``i`` expands out.
    """
    c = np.asarray(close, dtype=np.float64)
    s_c = pd.Series(c)
    bb_mid = s_c.rolling(period, min_periods=period).mean().to_numpy(dtype=np.float64)
    bb_std = s_c.rolling(period, min_periods=period).std(ddof=1).to_numpy(dtype=np.float64)
    bb_up = bb_mid + float(bb_mult) * bb_std
    bb_lo = bb_mid - float(bb_mult) * bb_std

    kc_mid, kc_up, kc_lo, _ = keltner_channels(high, low, c, ema_period=period, atr_period=period, atr_mult=kc_mult)
    sq_on = (bb_lo > kc_lo) & (bb_up < kc_up)
    sq_prev = np.zeros_like(sq_on)
    sq_prev[1:] = sq_on[:-1]
    sq_release = sq_prev & (~sq_on)

    # Donchian-EMA midline oscillator normalized by ATR
    hh = pd.Series(high).rolling(period, min_periods=period).max().to_numpy(dtype=np.float64)
    ll = pd.Series(low).rolling(period, min_periods=period).min().to_numpy(dtype=np.float64)
    anchor = 0.5 * (0.5 * (hh + ll) + kc_mid)
    atr = atr_wilder(high, low, c, period)
    with np.errstate(divide="ignore", invalid="ignore"):
        osc = np.where(atr > 1e-12, (c - anchor) / atr, 0.0)
    osc_s = pd.Series(np.nan_to_num(osc, nan=0.0)).ewm(span=max(3, period // 3), adjust=False).mean().to_numpy(dtype=np.float64)
    return sq_on, sq_release, osc_s


def rolling_vwap(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
    window: int = 20,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Causal rolling VWAP and volume-weighted dispersion z-score.

    Returns ``(vwap, vwap_std, vwap_zscore)``.
    """
    h = np.asarray(high, dtype=np.float64)
    l = np.asarray(low, dtype=np.float64)
    c = np.asarray(close, dtype=np.float64)
    v = np.maximum(np.asarray(volume, dtype=np.float64), 0.0)
    tp = (h + l + c) / 3.0

    w = max(2, int(window))
    pv = pd.Series(tp * v).rolling(w, min_periods=max(2, w // 2)).sum().to_numpy(dtype=np.float64)
    p2v = pd.Series((tp**2) * v).rolling(w, min_periods=max(2, w // 2)).sum().to_numpy(dtype=np.float64)
    sv = pd.Series(v).rolling(w, min_periods=max(2, w // 2)).sum().to_numpy(dtype=np.float64)

    with np.errstate(divide="ignore", invalid="ignore"):
        vwap = np.where(sv > 1e-12, pv / sv, c)
        var = np.where(sv > 1e-12, np.maximum(p2v / sv - vwap**2, 0.0), 0.0)
        vstd = np.sqrt(var)
        z = np.where(vstd > 1e-12, (c - vwap) / vstd, 0.0)
    return vwap, vstd, np.nan_to_num(z, nan=0.0, posinf=0.0, neginf=0.0)


def rolling_twap_and_skew(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
    window: int = 20,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Causal Rolling TWAP and Institutional VWAP-TWAP Skew Z-Score.

    Economic intuition:
    * ``TWAP`` weights every bar equally in time.
    * ``VWAP`` weights bars by traded volume.
    * ``(VWAP - TWAP) / ATR > 0`` means heavy volume systematically occurred at higher
      prices than the time average (institutional accumulation / aggressive buying);
      ``< 0`` indicates heavy distribution on lower prices.
    """
    o = np.asarray(open_, dtype=np.float64)
    h = np.asarray(high, dtype=np.float64)
    l = np.asarray(low, dtype=np.float64)
    c = np.asarray(close, dtype=np.float64)
    ohlc4 = 0.25 * (o + h + l + c)
    w = max(2, int(window))
    twap = pd.Series(ohlc4).rolling(w, min_periods=max(2, w // 2)).mean().to_numpy(dtype=np.float64)
    vwap, _, _ = rolling_vwap(h, l, c, volume, window=w)
    atr = atr_wilder(h, l, c, period=w)

    with np.errstate(divide="ignore", invalid="ignore"):
        raw_skew = np.where(atr > 1e-12, (vwap - twap) / atr, 0.0)
    s_sk = pd.Series(np.nan_to_num(raw_skew, nan=0.0))
    mu = s_sk.rolling(max(20, w * 2), min_periods=10).mean().to_numpy(dtype=np.float64)
    sd = s_sk.rolling(max(20, w * 2), min_periods=10).std(ddof=1).to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        skew_z = np.where(sd > 1e-12, (s_sk.to_numpy(dtype=np.float64) - mu) / sd, 0.0)
    return twap, raw_skew, np.nan_to_num(skew_z, nan=0.0, posinf=0.0, neginf=0.0)


@numba.njit(cache=True, nogil=True)
def _supertrend_kernel(high: np.ndarray, low: np.ndarray, close: np.ndarray, atr: np.ndarray, mult: float):
    n = close.size
    direction = np.zeros(n, dtype=np.float64)
    st = np.zeros(n, dtype=np.float64)
    final_up = np.zeros(n, dtype=np.float64)
    final_dn = np.zeros(n, dtype=np.float64)

    for i in range(n):
        hl2 = 0.5 * (high[i] + low[i])
        a = atr[i] if np.isfinite(atr[i]) else 0.0
        basic_up = hl2 + mult * a
        basic_dn = hl2 - mult * a
        if i == 0:
            final_up[i] = basic_up
            final_dn[i] = basic_dn
            direction[i] = 1.0
            st[i] = final_dn[i]
            continue

        if basic_up < final_up[i - 1] or close[i - 1] > final_up[i - 1]:
            final_up[i] = basic_up
        else:
            final_up[i] = final_up[i - 1]

        if basic_dn > final_dn[i - 1] or close[i - 1] < final_dn[i - 1]:
            final_dn[i] = basic_dn
        else:
            final_dn[i] = final_dn[i - 1]

        prev_dir = direction[i - 1]
        if prev_dir > 0.0 and close[i] < final_dn[i - 1]:
            direction[i] = -1.0
        elif prev_dir < 0.0 and close[i] > final_up[i - 1]:
            direction[i] = 1.0
        else:
            direction[i] = prev_dir

        st[i] = final_dn[i] if direction[i] > 0.0 else final_up[i]

    return direction, st


def supertrend(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    atr_period: int = 14,
    multiplier: float = 3.0,
) -> tuple[np.ndarray, np.ndarray]:
    h = np.ascontiguousarray(high, dtype=np.float64)
    l = np.ascontiguousarray(low, dtype=np.float64)
    c = np.ascontiguousarray(close, dtype=np.float64)
    atr = np.ascontiguousarray(atr_wilder(h, l, c, atr_period), dtype=np.float64)
    d, st = _supertrend_kernel(h, l, c, atr, float(multiplier))
    d[: max(2, int(atr_period))] = 0.0
    return d, st


@numba.njit(cache=True, nogil=True)
def _kama_kernel(close: np.ndarray, er_win: int, fast_sc: float, slow_sc: float):
    n = close.size
    kama = np.full(n, np.nan, dtype=np.float64)
    er = np.zeros(n, dtype=np.float64)
    if n <= er_win:
        return kama, er

    kama[er_win] = close[er_win]
    for i in range(er_win + 1, n):
        change = abs(close[i] - close[i - er_win])
        vol_sum = 0.0
        for j in range(i - er_win + 1, i + 1):
            vol_sum += abs(close[j] - close[j - 1])
        r = (change / vol_sum) if vol_sum > 1e-12 else 0.0
        er[i] = r
        sc = (r * (fast_sc - slow_sc) + slow_sc) ** 2
        kama[i] = kama[i - 1] + sc * (close[i] - kama[i - 1])
    return kama, er


def kama_and_er(
    close: np.ndarray,
    er_window: int = 15,
    fast_period: int = 2,
    slow_period: int = 30,
) -> tuple[np.ndarray, np.ndarray]:
    c = np.ascontiguousarray(close, dtype=np.float64)
    f_sc = 2.0 / (max(2, int(fast_period)) + 1.0)
    s_sc = 2.0 / (max(5, int(slow_period)) + 1.0)
    return _kama_kernel(c, max(3, int(er_window)), f_sc, s_sc)


def yang_zhang_vol(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    window: int = 20,
    bars_per_year: float = 365.0,
) -> np.ndarray:
    """Causal Yang-Zhang (2000) drift-independent OHLC volatility estimator (annualized)."""
    o = np.maximum(np.asarray(open_, dtype=np.float64), 1e-12)
    h = np.maximum(np.asarray(high, dtype=np.float64), 1e-12)
    l = np.maximum(np.asarray(low, dtype=np.float64), 1e-12)
    c = np.maximum(np.asarray(close, dtype=np.float64), 1e-12)
    w = max(4, int(window))

    prev_c = np.empty_like(c)
    prev_c[0] = c[0]
    prev_c[1:] = c[:-1]

    log_oc = np.log(o / prev_c)
    log_co = np.log(c / o)
    log_ho = np.log(h / o)
    log_hc = np.log(h / c)
    log_lo = np.log(l / o)
    log_lc = np.log(l / c)

    rs = log_ho * log_hc + log_lo * log_lc
    var_o = pd.Series(log_oc).rolling(w, min_periods=w).var(ddof=1).to_numpy(dtype=np.float64)
    var_c = pd.Series(log_co).rolling(w, min_periods=w).var(ddof=1).to_numpy(dtype=np.float64)
    var_rs = pd.Series(rs).rolling(w, min_periods=w).mean().to_numpy(dtype=np.float64)

    k = 0.34 / (1.34 + (w + 1.0) / (w - 1.0))
    yz_var = np.maximum(var_o + k * var_c + (1.0 - k) * var_rs, 0.0)
    return np.sqrt(yz_var * float(bars_per_year))
