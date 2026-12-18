"""Causal Econophysics & Information-Theory Indicators (Numba-JIT Accelerated).

Rebuilt cleanly for ``quant_core`` (fixing the non-stationary price-level Hurst bug
and look-ahead leaks found in legacy ``Econofisica``):
* ``rolling_hurst_rs`` — R/S Hurst exponent strictly on log-returns (H>0.55 persistent, H<0.45 mean-reverting)
* ``rolling_dfa`` — Detrended Fluctuation Analysis alpha on log-returns
* ``rolling_tsallis_entropy`` — Non-extensive Tsallis q-entropy (turbulent order vs noise)
* ``rolling_variance_ratio`` — Lo & MacKinlay VR(q) random-walk deviation
* ``rolling_hill_tail_alpha`` — Hill heavy-tail / Lévy criticality index
* ``causal_kalman_filter`` — 1D state-space equilibrium price & pre-update innovation z-score
* ``rolling_microstructure_and_amihud`` — VPIN proxy, TFI, OBI, and Amihud illiquidity shock z-score
"""

from __future__ import annotations

import numba
import numpy as np
import pandas as pd


def _log_returns(close: np.ndarray) -> np.ndarray:
    c = np.maximum(np.asarray(close, dtype=np.float64), 1e-12)
    r = np.zeros_like(c)
    r[1:] = np.diff(np.log(c))
    return r


@numba.njit(cache=True, nogil=True)
def _hurst_rs_window(ret_win: np.ndarray, lags: np.ndarray) -> float:
    n_lags = lags.size
    lx = np.empty(n_lags, dtype=np.float64)
    ly = np.empty(n_lags, dtype=np.float64)
    cnt = 0
    w_len = ret_win.size

    for k in range(n_lags):
        lag = lags[k]
        if lag < 4 or lag > w_len:
            continue
        n_chunks = w_len // lag
        if n_chunks < 1:
            continue
        rs_sum = 0.0
        rs_valid = 0
        for c_idx in range(n_chunks):
            sub = ret_win[c_idx * lag : (c_idx + 1) * lag]
            m = 0.0
            for j in range(lag):
                m += sub[j]
            m /= lag
            cum = 0.0
            mx = -1e30
            mn = 1e30
            ss = 0.0
            for j in range(lag):
                d = sub[j] - m
                cum += d
                if cum > mx:
                    mx = cum
                if cum < mn:
                    mn = cum
                ss += d * d
            rng = mx - mn
            sd = np.sqrt(ss / max(lag - 1, 1))
            if sd > 1e-15 and rng > 1e-15:
                rs_sum += rng / sd
                rs_valid += 1
        if rs_valid > 0:
            lx[cnt] = np.log(float(lag))
            ly[cnt] = np.log(rs_sum / rs_valid)
            cnt += 1

    if cnt < 2:
        return 0.5
    sx = sy = sxx = sxy = 0.0
    for j in range(cnt):
        sx += lx[j]
        sy += ly[j]
        sxx += lx[j] * lx[j]
        sxy += lx[j] * ly[j]
    denom = cnt * sxx - sx * sx
    if abs(denom) < 1e-30:
        return 0.5
    h = (cnt * sxy - sx * sy) / denom
    return min(1.0, max(0.0, h))


@numba.njit(cache=True, nogil=True)
def _rolling_hurst_kernel(log_ret: np.ndarray, window: int, lags: np.ndarray) -> np.ndarray:
    n = log_ret.size
    out = np.full(n, 0.5, dtype=np.float64)
    for i in range(window, n):
        # Strictly causal: uses log_ret[i - window + 1 : i + 1] (known at bar i close)
        out[i] = _hurst_rs_window(log_ret[i - window + 1 : i + 1], lags)
    return out


def rolling_hurst_rs(close: np.ndarray, window: int = 64) -> np.ndarray:
    lr = np.ascontiguousarray(_log_returns(close), dtype=np.float64)
    w = max(16, int(window))
    cand = np.array([4, 8, 16, 32, 64], dtype=np.int64)
    lags = cand[cand <= w]
    if lags.size < 2:
        lags = np.array([4, 8], dtype=np.int64)
    return _rolling_hurst_kernel(lr, w, lags)


@numba.njit(cache=True, nogil=True)
def _dfa_window(ret_win: np.ndarray) -> float:
    n = ret_win.size
    if n < 32:
        return 0.5
    m = 0.0
    for i in range(n):
        m += ret_win[i]
    m /= n
    y = np.empty(n, dtype=np.float64)
    y[0] = ret_win[0] - m
    for i in range(1, n):
        y[i] = y[i - 1] + (ret_win[i] - m)

    scales = (4, 8, 12, 16, 24, 32)
    lx = np.empty(6, dtype=np.float64)
    ly = np.empty(6, dtype=np.float64)
    cnt = 0
    for s in scales:
        if s > n // 2:
            continue
        n_segs = n // s
        if n_segs < 2:
            continue
        rms_tot = 0.0
        for seg in range(n_segs):
            st = seg * s
            sx = sy = sxx = sxy = 0.0
            for j in range(s):
                xj = float(j)
                yj = y[st + j]
                sx += xj
                sy += yj
                sxx += xj * xj
                sxy += xj * yj
            denom = s * sxx - sx * sx
            a = (s * sxy - sx * sy) / denom if abs(denom) > 1e-30 else 0.0
            b = (sy - a * sx) / s
            rss = 0.0
            for j in range(s):
                res = y[st + j] - (a * float(j) + b)
                rss += res * res
            rms_tot += np.sqrt(rss / s)
        fluct = rms_tot / n_segs
        if fluct > 1e-15:
            lx[cnt] = np.log(float(s))
            ly[cnt] = np.log(fluct)
            cnt += 1

    if cnt < 3:
        return 0.5
    sx = sy = sxx = sxy = 0.0
    for j in range(cnt):
        sx += lx[j]
        sy += ly[j]
        sxx += lx[j] * lx[j]
        sxy += lx[j] * ly[j]
    denom = cnt * sxx - sx * sx
    if abs(denom) < 1e-30:
        return 0.5
    return min(1.2, max(0.0, (cnt * sxy - sx * sy) / denom))


@numba.njit(cache=True, nogil=True)
def _rolling_dfa_kernel(log_ret: np.ndarray, window: int) -> np.ndarray:
    n = log_ret.size
    out = np.full(n, 0.5, dtype=np.float64)
    for i in range(window, n):
        out[i] = _dfa_window(log_ret[i - window + 1 : i + 1])
    return out


def rolling_dfa(close: np.ndarray, window: int = 80) -> np.ndarray:
    lr = np.ascontiguousarray(_log_returns(close), dtype=np.float64)
    return _rolling_dfa_kernel(lr, max(36, int(window)))


@numba.njit(cache=True, nogil=True)
def _rolling_tsallis_kernel(log_ret: np.ndarray, window: int, q: float, n_bins: int) -> np.ndarray:
    n = log_ret.size
    out = np.full(n, 1.0, dtype=np.float64)
    counts = np.empty(n_bins, dtype=np.float64)
    s_max = (1.0 - float(n_bins) ** (1.0 - q)) / (q - 1.0) if abs(q - 1.0) > 1e-3 else np.log(float(n_bins))

    for i in range(window, n):
        sub = log_ret[i - window + 1 : i + 1]
        mn = sub[0]
        mx = sub[0]
        for j in range(1, window):
            if sub[j] < mn:
                mn = sub[j]
            if sub[j] > mx:
                mx = sub[j]
        span = mx - mn
        if span < 1e-15:
            out[i] = 0.0
            continue
        for b in range(n_bins):
            counts[b] = 0.0
        for j in range(window):
            b = int((sub[j] - mn) / span * (n_bins - 1e-9))
            if b < 0:
                b = 0
            elif b >= n_bins:
                b = n_bins - 1
            counts[b] += 1.0

        if abs(q - 1.0) <= 1e-3:
            ent = 0.0
            for b in range(n_bins):
                if counts[b] > 0.0:
                    p = counts[b] / window
                    ent -= p * np.log(p)
        else:
            sum_pq = 0.0
            for b in range(n_bins):
                if counts[b] > 0.0:
                    p = counts[b] / window
                    sum_pq += p**q
            ent = (1.0 - sum_pq) / (q - 1.0)

        out[i] = min(1.0, max(0.0, ent / max(s_max, 1e-12)))
    return out


def rolling_tsallis_entropy(
    close: np.ndarray,
    window: int = 50,
    q: float = 1.5,
    n_bins: int = 12,
) -> np.ndarray:
    lr = np.ascontiguousarray(_log_returns(close), dtype=np.float64)
    return _rolling_tsallis_kernel(lr, max(16, int(window)), float(q), max(4, int(n_bins)))


def rolling_variance_ratio(close: np.ndarray, q_lag: int = 5, window: int = 60) -> np.ndarray:
    """Causal Lo & MacKinlay Variance Ratio ``VR(q) = Var(r_q) / (q * Var(r_1))``.

    * ``VR(q) > 1.0``: positive autocorrelation / momentum persistence.
    * ``VR(q) < 1.0``: negative autocorrelation / mean reversion.
    """
    c = np.maximum(np.asarray(close, dtype=np.float64), 1e-12)
    log_p = pd.Series(np.log(c))
    q = max(2, int(q_lag))
    w = max(q * 4, int(window))
    r1 = log_p.diff(1)
    rq = log_p.diff(q)
    v1 = r1.rolling(w, min_periods=w // 2).var(ddof=1).to_numpy(dtype=np.float64)
    vq = rq.rolling(w, min_periods=w // 2).var(ddof=1).to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        vr = np.where(v1 > 1e-15, vq / (float(q) * v1), 1.0)
    return np.nan_to_num(vr, nan=1.0, posinf=1.0, neginf=1.0)


@numba.njit(cache=True, nogil=True)
def _rolling_hill_kernel(abs_ret: np.ndarray, window: int, k_tail: int) -> np.ndarray:
    n = abs_ret.size
    out = np.full(n, 3.0, dtype=np.float64)
    for i in range(window, n):
        sub = np.sort(abs_ret[i - window + 1 : i + 1])
        thresh = sub[window - k_tail - 1]
        if thresh <= 1e-15:
            continue
        s_log = 0.0
        for j in range(window - k_tail, window):
            if sub[j] > thresh:
                s_log += np.log(sub[j] / thresh)
        if s_log > 1e-12:
            alpha = float(k_tail) / s_log
            out[i] = min(6.0, max(0.5, alpha))
    return out


def rolling_hill_tail_alpha(close: np.ndarray, window: int = 80, tail_frac: float = 0.12) -> np.ndarray:
    lr = np.abs(_log_returns(close))
    w = max(30, int(window))
    k = max(4, int(w * tail_frac))
    return _rolling_hill_kernel(np.ascontiguousarray(lr, dtype=np.float64), w, k)


@numba.njit(cache=True, nogil=True)
def _kalman_causal_kernel(log_p: np.ndarray, q_var: float, r_var: float):
    n = log_p.size
    est = np.empty(n, dtype=np.float64)
    innov_z = np.zeros(n, dtype=np.float64)
    x = log_p[0]
    p_cov = r_var
    for i in range(n):
        x_pred = x
        p_pred = p_cov + q_var
        s_var = p_pred + r_var
        innov = log_p[i] - x_pred
        innov_z[i] = innov / np.sqrt(max(s_var, 1e-15))
        k_gain = p_pred / max(s_var, 1e-15)
        x = x_pred + k_gain * innov
        p_cov = (1.0 - k_gain) * p_pred
        est[i] = np.exp(x)
    return est, innov_z


def causal_kalman_filter(
    close: np.ndarray,
    process_noise: float = 0.0004,
    measurement_noise: float = 0.008,
) -> tuple[np.ndarray, np.ndarray]:
    """Causal 1D log-price Kalman filter returning ``(equilibrium_price, pre_update_innov_z)``."""
    c = np.maximum(np.asarray(close, dtype=np.float64), 1e-12)
    lp = np.ascontiguousarray(np.log(c), dtype=np.float64)
    return _kalman_causal_kernel(lp, float(process_noise), float(measurement_noise))


def rolling_microstructure_and_amihud(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
    window: int = 14,
) -> dict[str, np.ndarray]:
    """Causal Bulk-Volume VPIN, Trade Flow Imbalance (TFI), and Amihud Illiquidity Z-Score."""
    o = np.asarray(open_, dtype=np.float64)
    h = np.asarray(high, dtype=np.float64)
    l = np.asarray(low, dtype=np.float64)
    c = np.asarray(close, dtype=np.float64)
    v = np.maximum(np.asarray(volume, dtype=np.float64), 0.0)
    w = max(3, int(window))

    rng = h - l
    buy_pct = np.where(rng > 1e-12, np.clip((c - l) / np.maximum(rng, 1e-12), 0.0, 1.0), 0.5)
    buy_v = v * buy_pct
    sell_v = v * (1.0 - buy_pct)

    s_bv = pd.Series(buy_v).rolling(w, min_periods=2).sum().to_numpy(dtype=np.float64)
    s_sv = pd.Series(sell_v).rolling(w, min_periods=2).sum().to_numpy(dtype=np.float64)
    tot_v = s_bv + s_sv
    with np.errstate(divide="ignore", invalid="ignore"):
        tfi = np.where(tot_v > 1e-12, (s_bv - s_sv) / tot_v, 0.0)

    imb_bar = np.where(v > 1e-12, np.abs(buy_v - sell_v) / np.maximum(v, 1e-12), 0.0)
    vpin = pd.Series(imb_bar).rolling(w, min_periods=2).mean().to_numpy(dtype=np.float64)

    abs_r = np.abs(_log_returns(c))
    dollar_vol = np.maximum(c * v, 1.0)
    amihud_raw = pd.Series(abs_r / dollar_vol).rolling(w, min_periods=2).mean()
    am_mu = amihud_raw.rolling(max(30, w * 3), min_periods=10).mean().to_numpy(dtype=np.float64)
    am_sd = amihud_raw.rolling(max(30, w * 3), min_periods=10).std(ddof=1).to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        amihud_z = np.where(am_sd > 1e-18, (amihud_raw.to_numpy(dtype=np.float64) - am_mu) / am_sd, 0.0)

    return {
        "tfi": np.nan_to_num(tfi, nan=0.0),
        "vpin": np.nan_to_num(vpin, nan=0.0),
        "amihud_z": np.nan_to_num(amihud_z, nan=0.0, posinf=0.0, neginf=0.0),
    }
