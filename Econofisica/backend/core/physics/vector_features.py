"""
Vectorized physics features — pre-compute ALL features for the entire price series at once.

Instead of computing features per-bar (slow Python loops), this module returns
arrays of length N (one value per bar) using NumPy vectorization and Numba JIT.

Each function mirrors the scalar version in features.py / base.py but operates
on the full series, enabling O(1)-amortized per-bar access during the trade loop.
"""

import numpy as np
import numba

# ---------------------------------------------------------------------------
# 1. Hurst exponent (R/S method) — rolling, Numba-accelerated
# ---------------------------------------------------------------------------

@numba.njit(cache=True, nogil=True)
def _hurst_rs_single(ts, lags):
    """Compute Hurst exponent for a single window via R/S analysis.

    Mirrors BaseStrategy.hurst_exponent: for each lag, take first `lag` elements,
    compute R/S, then log-log regression of R/S vs lag.
    """
    n_lags = len(lags)
    log_lags = np.empty(n_lags)
    log_rs = np.empty(n_lags)
    count = 0

    for k in range(n_lags):
        lag = lags[k]
        if lag >= len(ts):
            continue
        sub = ts[:lag]
        m = 0.0
        for j in range(lag):
            m += sub[j]
        m /= lag

        # cumulative deviation
        cum = 0.0
        max_dev = -1e30
        min_dev = 1e30
        ss = 0.0
        for j in range(lag):
            diff = sub[j] - m
            cum += diff
            if cum > max_dev:
                max_dev = cum
            if cum < min_dev:
                min_dev = cum
            ss += diff * diff

        R = max_dev - min_dev
        var = ss / max(lag - 1, 1)
        S = np.sqrt(var) if var > 0 else 0.0

        if S > 0 and R > 0:
            log_lags[count] = np.log(float(lag))
            log_rs[count] = np.log(R / S)
            count += 1

    if count < 2:
        return 0.5

    # Linear regression (manual — polyfit not available in Numba)
    sx = 0.0
    sy = 0.0
    sxx = 0.0
    sxy = 0.0
    for j in range(count):
        sx += log_lags[j]
        sy += log_rs[j]
        sxx += log_lags[j] * log_lags[j]
        sxy += log_lags[j] * log_rs[j]
    denom = count * sxx - sx * sx
    if abs(denom) < 1e-30:
        return 0.5
    slope = (count * sxy - sx * sy) / denom
    if slope < 0.0:
        slope = 0.0
    if slope > 1.0:
        slope = 1.0
    return slope


@numba.njit(cache=True, nogil=True)
def _rolling_hurst_inner(prices, window, lags):
    """Inner loop for rolling Hurst — called once on the full series."""
    n = len(prices)
    out = np.full(n, np.nan)
    for i in range(window, n):
        out[i] = _hurst_rs_single(prices[i - window:i], lags)
    return out


def vectorized_hurst(prices: np.ndarray, window: int = 100) -> np.ndarray:
    """Rolling Hurst exponent (R/S) for the full series.

    Returns array of shape (N,) with NaN for bars before *window*.
    """
    prices = np.ascontiguousarray(prices, dtype=np.float64)
    lags = np.array([2, 4, 8, 16, 32], dtype=np.int64)
    # Filter lags that fit in the window
    lags = lags[lags < window]
    if len(lags) < 2:
        lags = np.array([2, 4], dtype=np.int64)
    return _rolling_hurst_inner(prices, window, lags)


# ---------------------------------------------------------------------------
# 2. Shannon entropy — rolling, NumPy-based
# ---------------------------------------------------------------------------

def vectorized_entropy(returns: np.ndarray, window: int = 50, n_bins: int = 20) -> np.ndarray:
    """Rolling Shannon entropy of return distribution.

    Returns array of shape (N,) with NaN before *window*.
    """
    returns = np.asarray(returns, dtype=np.float64)
    n = len(returns)
    out = np.full(n, np.nan)
    max_entropy = np.log(n_bins) if n_bins > 1 else 1.0

    for i in range(window, n):
        r = returns[i - window:i]
        hist, _ = np.histogram(r, bins=n_bins, density=True)
        hist = hist[hist > 0]
        if len(hist) == 0 or max_entropy < 1e-10:
            out[i] = 1.0
            continue
        ent = -np.sum(hist * np.log(hist + 1e-10))
        out[i] = np.clip(ent / max_entropy, 0.0, 1.0)

    return out


# ---------------------------------------------------------------------------
# 3. Detrended Fluctuation Analysis (DFA) — rolling, Numba-accelerated
# ---------------------------------------------------------------------------

@numba.njit(cache=True, nogil=True)
def _dfa_single(ts):
    """Compute DFA alpha for a single window. Mirrors PhysicsFeatures.dfa."""
    n = len(ts)
    if n < 40:
        return 0.5

    # Integrate (profile)
    m = 0.0
    for i in range(n):
        m += ts[i]
    m /= n

    y = np.empty(n)
    y[0] = ts[0] - m
    for i in range(1, n):
        y[i] = y[i - 1] + (ts[i] - m)

    # Geometric scales
    min_s = max(10, n // 20)
    max_s = n // 4
    if min_s >= max_s:
        return 0.5

    # Generate ~15 log-spaced scales manually
    n_scales = 15
    log_min = np.log(float(min_s))
    log_max = np.log(float(max_s))
    step = (log_max - log_min) / max(n_scales - 1, 1)

    # Collect unique scales
    scales = np.empty(n_scales, dtype=np.int64)
    n_unique = 0
    prev_s = -1
    for k in range(n_scales):
        s = int(np.exp(log_min + k * step) + 0.5)
        if s < 4 or s >= n or s == prev_s:
            continue
        scales[n_unique] = s
        n_unique += 1
        prev_s = s

    if n_unique < 3:
        return 0.5

    log_s = np.empty(n_unique)
    log_f = np.empty(n_unique)
    valid_count = 0

    for k in range(n_unique):
        s = scales[k]
        n_segs = n // s
        if n_segs < 2:
            continue

        rms_sum = 0.0
        for seg in range(n_segs):
            start = seg * s
            # Linear fit via least squares (manual)
            sx = 0.0
            sy = 0.0
            sxx = 0.0
            sxy = 0.0
            for j in range(s):
                xj = float(j)
                yj = y[start + j]
                sx += xj
                sy += yj
                sxx += xj * xj
                sxy += xj * yj
            denom = s * sxx - sx * sx
            if abs(denom) < 1e-30:
                a = 0.0
                b = sy / s
            else:
                a = (s * sxy - sx * sy) / denom
                b = (sy - a * sx) / s

            rms = 0.0
            for j in range(s):
                res = y[start + j] - (a * float(j) + b)
                rms += res * res
            rms = np.sqrt(rms / s)
            rms_sum += rms

        fluct = rms_sum / n_segs
        if fluct > 1e-10:
            log_s[valid_count] = np.log(float(s))
            log_f[valid_count] = np.log(fluct)
            valid_count += 1

    if valid_count < 3:
        return 0.5

    # Linear regression
    sx = 0.0
    sy = 0.0
    sxx = 0.0
    sxy = 0.0
    for j in range(valid_count):
        sx += log_s[j]
        sy += log_f[j]
        sxx += log_s[j] * log_s[j]
        sxy += log_s[j] * log_f[j]
    denom = valid_count * sxx - sx * sx
    if abs(denom) < 1e-30:
        return 0.5
    alpha = (valid_count * sxy - sx * sy) / denom
    if alpha < 0.0:
        alpha = 0.0
    if alpha > 1.0:
        alpha = 1.0
    return alpha


@numba.njit(cache=True, nogil=True)
def _rolling_dfa_inner(returns, window):
    n = len(returns)
    out = np.full(n, np.nan)
    for i in range(window, n):
        out[i] = _dfa_single(returns[i - window:i])
    return out


def vectorized_dfa(returns: np.ndarray, window: int = 200) -> np.ndarray:
    """Rolling DFA alpha for the full return series.

    Returns array of shape (N,) with NaN before *window*.
    """
    returns = np.ascontiguousarray(returns, dtype=np.float64)
    return _rolling_dfa_inner(returns, window)


# ---------------------------------------------------------------------------
# 4. Tsallis entropy — rolling, NumPy-based
# ---------------------------------------------------------------------------

def vectorized_tsallis(returns: np.ndarray, q: float = 1.5, window: int = 100) -> np.ndarray:
    """Rolling Tsallis entropy (non-extensive entropy).

    Mirrors PhysicsFeatures.tsallis_entropy.
    Returns array of shape (N,) with NaN before *window*.
    """
    returns = np.asarray(returns, dtype=np.float64)
    n = len(returns)
    out = np.full(n, np.nan)

    for i in range(window, n):
        r = returns[i - window:i]
        n_r = len(r)
        n_bins = max(10, min(50, n_r // 5))
        hist, bin_edges = np.histogram(r, bins=n_bins, density=True)
        widths = np.diff(bin_edges)
        probs = hist * widths
        probs = probs[probs > 1e-10]

        if len(probs) == 0:
            out[i] = 0.5
            continue

        probs = probs / probs.sum()

        if abs(q - 1.0) < 0.01:
            s = float(-np.sum(probs * np.log(probs + 1e-10)))
            s_max = np.log(len(probs)) if len(probs) > 1 else 1.0
        else:
            s = float((1.0 - np.sum(probs ** q)) / (q - 1.0))
            n_b = len(probs)
            s_max = (1.0 - n_b ** (1.0 - q)) / (q - 1.0) if n_b > 1 else 1.0

        if s_max < 1e-10:
            out[i] = 0.5
        else:
            out[i] = np.clip(s / s_max, 0.0, 1.0)

    return out


# ---------------------------------------------------------------------------
# 5. Kalman filter — single pass O(n)
# ---------------------------------------------------------------------------

@numba.njit(cache=True, nogil=True)
def _kalman_pass(prices, Q, R):
    """Full-series Kalman filter. Returns (kalman_prices, kalman_deviations)."""
    n = len(prices)
    xs = np.empty(n)
    devs = np.empty(n)

    x = prices[0]
    P = 1.0

    for i in range(n):
        # Predict
        x_pred = x
        P_pred = P + Q
        # Update
        K = P_pred / (P_pred + R)
        x = x_pred + K * (prices[i] - x_pred)
        P = (1.0 - K) * P_pred
        xs[i] = x
        # Deviation = |price - estimate| / price
        if abs(prices[i]) > 1e-10:
            devs[i] = abs(prices[i] - x) / abs(prices[i])
        else:
            devs[i] = 0.0

    return xs, devs


def vectorized_kalman(prices: np.ndarray, process_noise: float = 0.001,
                      measurement_noise: float = 0.1) -> tuple:
    """Full-series Kalman filter (single pass, O(n)).

    Returns:
        (kalman_prices, kalman_deviations) — both arrays of shape (N,).
    """
    prices = np.ascontiguousarray(prices, dtype=np.float64)
    return _kalman_pass(prices, process_noise, measurement_noise)


# ---------------------------------------------------------------------------
# 6. Microstructure proxies — OBI, TFI, VPIN (rolling, NumPy)
# ---------------------------------------------------------------------------

def vectorized_microstructure(opens: np.ndarray, highs: np.ndarray,
                              lows: np.ndarray, closes: np.ndarray,
                              volumes: np.ndarray, window: int = 5) -> dict:
    """Compute OBI, TFI, VPIN proxies for ALL bars at once.

    Returns dict with keys "obi", "tfi", "vpin" — each np.ndarray of shape (N,).
    Uses cumsum-based rolling where possible.
    """
    opens = np.asarray(opens, dtype=np.float64)
    highs = np.asarray(highs, dtype=np.float64)
    lows = np.asarray(lows, dtype=np.float64)
    closes = np.asarray(closes, dtype=np.float64)
    volumes = np.asarray(volumes, dtype=np.float64)
    n = len(closes)

    # --- OBI: (close - open) / (high - low), rolling mean ---
    ranges = highs - lows
    safe_ranges = np.where(ranges > 1e-10, ranges, 1.0)
    obi_bar = np.where(ranges > 1e-10, (closes - opens) / safe_ranges, 0.0)

    # Rolling mean via cumsum
    obi = _rolling_mean(obi_bar, window)
    obi = np.clip(obi, -1.0, 1.0)

    # --- TFI: rolling (buy_vol - sell_vol) / total_vol ---
    buy_mask = (closes >= opens).astype(np.float64)
    buy_vol_bar = volumes * buy_mask
    sell_vol_bar = volumes * (1.0 - buy_mask)

    cum_buy = _rolling_sum(buy_vol_bar, window)
    cum_sell = _rolling_sum(sell_vol_bar, window)
    total = cum_buy + cum_sell
    tfi = np.where(total > 1e-10, (cum_buy - cum_sell) / total, 0.0)
    tfi = np.clip(tfi, -1.0, 1.0)

    # --- VPIN: rolling mean of |buy_vol - sell_vol| / volume ---
    # buy_pct = (close - low) / (high - low)  (Bulk Volume Classification)
    safe_ranges2 = np.where(ranges > 1e-10, ranges, 1.0)
    buy_pct = np.where(ranges > 1e-10, np.clip((closes - lows) / safe_ranges2, 0.0, 1.0), 0.5)
    bv = volumes * buy_pct
    sv = volumes * (1.0 - buy_pct)
    imbalance = np.abs(bv - sv)
    vpin_bar = np.where(volumes > 1e-10, imbalance / volumes, 0.0)

    vpin = _rolling_mean(vpin_bar, window)
    vpin = np.clip(vpin, 0.0, 1.0)

    return {"obi": obi, "tfi": tfi, "vpin": vpin}


def _rolling_sum(arr: np.ndarray, window: int) -> np.ndarray:
    """O(1)-amortized rolling sum via cumsum."""
    n = len(arr)
    out = np.full(n, np.nan)
    cs = np.concatenate(([0.0], np.cumsum(arr)))
    for i in range(n):
        w = min(window, i + 1)
        out[i] = cs[i + 1] - cs[i + 1 - w]
    return out


def _rolling_mean(arr: np.ndarray, window: int) -> np.ndarray:
    """O(1)-amortized rolling mean via cumsum."""
    n = len(arr)
    out = np.full(n, np.nan)
    cs = np.concatenate(([0.0], np.cumsum(arr)))
    for i in range(n):
        w = min(window, i + 1)
        out[i] = (cs[i + 1] - cs[i + 1 - w]) / w
    return out


# ---------------------------------------------------------------------------
# 7. Volatility regime — rolling short_vol / long_vol
# ---------------------------------------------------------------------------

def vectorized_volatility_regime(returns: np.ndarray, short_window: int = 20,
                                  long_window: int = 60) -> np.ndarray:
    """Rolling vol regime ratio: short_std / long_std.

    Returns array of shape (N,) with NaN before *long_window*.
    Uses cumsum trick for rolling variance.
    """
    returns = np.asarray(returns, dtype=np.float64)
    n = len(returns)
    out = np.full(n, np.nan)

    # Rolling std via cumsum of x and x^2
    cs1 = np.concatenate(([0.0], np.cumsum(returns)))
    cs2 = np.concatenate(([0.0], np.cumsum(returns ** 2)))

    for i in range(long_window, n):
        # Short window std
        sw = short_window
        s1 = cs1[i + 1] - cs1[i + 1 - sw]
        s2 = cs2[i + 1] - cs2[i + 1 - sw]
        var_short = s2 / sw - (s1 / sw) ** 2
        std_short = np.sqrt(max(var_short, 0.0))

        # Long window std
        lw = long_window
        l1 = cs1[i + 1] - cs1[i + 1 - lw]
        l2 = cs2[i + 1] - cs2[i + 1 - lw]
        var_long = l2 / lw - (l1 / lw) ** 2
        std_long = np.sqrt(max(var_long, 0.0))

        if std_long > 1e-10:
            out[i] = std_short / std_long
        else:
            out[i] = 1.0

    return out


# ---------------------------------------------------------------------------
# 8. Lyapunov exponent (simplified Rosenstein) — rolling, Numba-accelerated
# ---------------------------------------------------------------------------

@numba.njit(cache=True, nogil=True)
def _lyapunov_single(prices, emb_dim, tau):
    """Compute approximate Lyapunov exponent for a single window.

    Simplified Rosenstein method: delay embedding + nearest neighbour divergence.
    """
    n = len(prices)
    min_n = (emb_dim - 1) * tau + 15
    if n < min_n:
        return 0.0

    # Log prices
    log_p = np.empty(n)
    for i in range(n):
        log_p[i] = np.log(prices[i] + 1e-10)

    n_points = n - (emb_dim - 1) * tau
    if n_points < 10:
        return 0.0

    # Limit for speed
    max_pts = min(150, n_points)
    offset = n_points - max_pts

    # Build embedding
    emb = np.empty((max_pts, emb_dim))
    for i in range(max_pts):
        for j in range(emb_dim):
            emb[i, j] = log_p[offset + i + j * tau]

    n_pts = max_pts

    # Find nearest neighbours (excluding temporal neighbours ±5)
    min_dist = np.full(n_pts, 1e30)
    min_idx = np.zeros(n_pts, dtype=np.int64)
    for i in range(n_pts):
        for j in range(n_pts):
            if abs(i - j) <= 5:
                continue
            d = 0.0
            for k in range(emb_dim):
                diff = emb[i, k] - emb[j, k]
                d += diff * diff
            d = np.sqrt(d)
            if d < min_dist[i]:
                min_dist[i] = d
                min_idx[i] = j

    # Estimate divergence
    n_future = min(8, n_pts // 5)
    log_divs_sum = np.zeros(n_future)
    log_divs_count = np.zeros(n_future, dtype=np.int64)

    for steps in range(1, n_future + 1):
        for i in range(n_pts - steps):
            j = min_idx[i]
            if j + steps >= n_pts:
                continue
            if min_dist[i] < 1e-12:
                continue
            d_t = 0.0
            for k in range(emb_dim):
                diff = emb[i + steps, k] - emb[j + steps, k]
                d_t += diff * diff
            d_t = np.sqrt(d_t)
            if d_t > 1e-12:
                log_divs_sum[steps - 1] += np.log(d_t / min_dist[i])
                log_divs_count[steps - 1] += 1

    # Collect valid mean divergences
    xs = np.empty(n_future)
    ys = np.empty(n_future)
    valid = 0
    for s in range(n_future):
        if log_divs_count[s] > 0:
            xs[valid] = float(s)
            ys[valid] = log_divs_sum[s] / log_divs_count[s]
            valid += 1

    if valid < 3:
        return 0.0

    # Linear regression
    sx = 0.0
    sy = 0.0
    sxx = 0.0
    sxy = 0.0
    for j in range(valid):
        sx += xs[j]
        sy += ys[j]
        sxx += xs[j] * xs[j]
        sxy += xs[j] * ys[j]
    denom = valid * sxx - sx * sx
    if abs(denom) < 1e-30:
        return 0.0
    slope = (valid * sxy - sx * sy) / denom

    # Normalize: slope typically in [-0.5, 0.5] → [-1, 1]
    lyap = slope * 5.0
    if lyap < -1.0:
        lyap = -1.0
    if lyap > 1.0:
        lyap = 1.0
    return lyap


@numba.njit(cache=True, nogil=True)
def _rolling_lyapunov_inner(prices, window, emb_dim, tau):
    n = len(prices)
    out = np.full(n, np.nan)
    for i in range(window, n):
        out[i] = _lyapunov_single(prices[i - window:i], emb_dim, tau)
    return out


def vectorized_lyapunov(prices: np.ndarray, window: int = 150,
                         m: int = 3, tau: int = 1) -> np.ndarray:
    """Rolling Lyapunov exponent (simplified Rosenstein method).

    Returns array of shape (N,) with NaN before *window*.
    """
    prices = np.ascontiguousarray(prices, dtype=np.float64)
    return _rolling_lyapunov_inner(prices, window, m, tau)


# ---------------------------------------------------------------------------
# 9. Autocorrelation — rolling, pure NumPy
# ---------------------------------------------------------------------------

def vectorized_autocorrelation(returns: np.ndarray, window: int = 60,
                                lag: int = 1) -> np.ndarray:
    """Rolling autocorrelation at given lag.

    Returns array of shape (N,) with NaN before *window*.
    """
    returns = np.asarray(returns, dtype=np.float64)
    n = len(returns)
    out = np.full(n, np.nan)

    for i in range(window, n):
        r = returns[i - window:i]
        r1 = r[lag:]
        r0 = r[:-lag]
        std1 = np.std(r1)
        std0 = np.std(r0)
        if std1 < 1e-10 or std0 < 1e-10:
            out[i] = 0.0
            continue
        corr = np.corrcoef(r0, r1)[0, 1]
        if np.isnan(corr):
            out[i] = 0.0
        else:
            out[i] = np.clip(corr, -1.0, 1.0)

    return out


# ---------------------------------------------------------------------------
# 10. Skewness — rolling, pure NumPy
# ---------------------------------------------------------------------------

def vectorized_skewness(returns: np.ndarray, window: int = 60) -> np.ndarray:
    """Rolling realized skewness.

    Returns array of shape (N,) with NaN before *window*.
    """
    returns = np.asarray(returns, dtype=np.float64)
    n = len(returns)
    out = np.full(n, np.nan)

    for i in range(window, n):
        r = returns[i - window:i]
        mean_r = np.mean(r)
        std_r = np.std(r)
        if std_r < 1e-10:
            out[i] = 0.0
            continue
        skew = float(np.mean(((r - mean_r) / std_r) ** 3))
        out[i] = np.clip(skew, -3.0, 3.0)

    return out


# ---------------------------------------------------------------------------
# 11. precompute_all_features — master function
# ---------------------------------------------------------------------------

def precompute_all_features(df_or_arrays, genome_params: dict) -> dict:
    """Pre-compute ALL physics features for the entire series.

    Args:
        df_or_arrays: Either a pandas DataFrame with columns
            {open, high, low, close, volume} or a dict of numpy arrays
            with keys "open", "high", "low", "close", "volume".
        genome_params: Dict with genome parameters.  Used keys:
            - hurst_window (int, default 100)
            - process_noise / kalman_q (float, default 0.001)
            - measurement_noise / kalman_r (float, default 0.1)
            - use_dfa (bool, default False)
            - use_lyapunov (bool, default False)
            - use_psd (bool, default False)  — not vectorized here, skipped
            - Any missing key → sensible default

    Returns:
        Dict of arrays, each of shape (N,) aligned with input data:
            hurst, entropy, kalman_price, kalman_deviation,
            dfa, tsallis, volatility_regime,
            obi, tfi, vpin,
            lyapunov, autocorrelation, skewness
    """
    # --- Extract arrays ---
    if hasattr(df_or_arrays, "columns"):
        # pandas DataFrame
        closes = df_or_arrays["close"].values.astype(np.float64)
        opens = df_or_arrays["open"].values.astype(np.float64)
        highs = df_or_arrays["high"].values.astype(np.float64)
        lows = df_or_arrays["low"].values.astype(np.float64)
        volumes = df_or_arrays["volume"].values.astype(np.float64)
    else:
        closes = np.asarray(df_or_arrays["close"], dtype=np.float64)
        opens = np.asarray(df_or_arrays["open"], dtype=np.float64)
        highs = np.asarray(df_or_arrays["high"], dtype=np.float64)
        lows = np.asarray(df_or_arrays["low"], dtype=np.float64)
        volumes = np.asarray(df_or_arrays["volume"], dtype=np.float64)

    n = len(closes)
    returns = np.diff(np.log(np.maximum(closes, 1e-10)))
    # Pad returns to length N (first element = 0)
    returns_full = np.concatenate(([0.0], returns))

    # --- Genome params with defaults ---
    gp = genome_params
    hurst_window = int(gp.get("hurst_window", 100))
    kalman_q = float(gp.get("process_noise", gp.get("kalman_q", 0.001)))
    kalman_r = float(gp.get("measurement_noise", gp.get("kalman_r", 0.1)))
    use_dfa = bool(gp.get("use_dfa", False))
    use_lyapunov = bool(gp.get("use_lyapunov", False))

    result = {}

    # --- Always compute ---
    result["hurst"] = vectorized_hurst(closes, window=hurst_window)
    result["entropy"] = vectorized_entropy(returns_full, window=50, n_bins=20)

    kalman_p, kalman_d = vectorized_kalman(closes, kalman_q, kalman_r)
    result["kalman_price"] = kalman_p
    result["kalman_deviation"] = kalman_d

    result["tsallis"] = vectorized_tsallis(returns_full, q=1.5, window=100)
    result["volatility_regime"] = vectorized_volatility_regime(
        returns_full, short_window=20, long_window=60
    )

    # Microstructure
    micro = vectorized_microstructure(opens, highs, lows, closes, volumes, window=5)
    result["obi"] = micro["obi"]
    result["tfi"] = micro["tfi"]
    result["vpin"] = micro["vpin"]

    result["autocorrelation"] = vectorized_autocorrelation(returns_full, window=60, lag=1)
    result["skewness"] = vectorized_skewness(returns_full, window=60)

    # --- Conditional (expensive) ---
    if use_dfa:
        result["dfa"] = vectorized_dfa(returns_full, window=200)
    else:
        result["dfa"] = np.full(n, np.nan)

    if use_lyapunov:
        result["lyapunov"] = vectorized_lyapunov(closes, window=150, m=3, tau=1)
    else:
        result["lyapunov"] = np.full(n, np.nan)

    return result
