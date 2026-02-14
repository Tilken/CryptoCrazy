"""
Hurst exponent via Rescaled Range (R/S) analysis.

H < 0.5  ->  Mean-reverting (tight range LP works well, lower IL risk)
H = 0.5  ->  Random walk
H > 0.5  ->  Trending (wider range needed, higher IL risk)
"""

import numpy as np


def calculate_hurst_exponent(prices: np.ndarray, max_lag: int = 20) -> float:
    """
    Calculate Hurst exponent using R/S analysis.

    Args:
        prices: Array of historical prices (at least 30 data points).
        max_lag: Maximum lag for chunk sizes.

    Returns:
        Hurst exponent in [0, 1].
    """
    if len(prices) < 20:
        return 0.5  # Not enough data, assume random walk

    log_returns = np.diff(np.log(prices))
    n = len(log_returns)

    lags = range(2, min(max_lag, n // 2))
    log_rs = []
    log_lags = []

    for lag in lags:
        n_chunks = n // lag
        if n_chunks < 1:
            continue

        rs_values = []
        for i in range(n_chunks):
            chunk = log_returns[i * lag : (i + 1) * lag]
            mean_chunk = chunk.mean()
            cumdev = np.cumsum(chunk - mean_chunk)

            R = cumdev.max() - cumdev.min()
            S = chunk.std(ddof=1)

            if S > 1e-10:
                rs_values.append(R / S)

        if rs_values:
            log_rs.append(np.log(np.mean(rs_values)))
            log_lags.append(np.log(lag))

    if len(log_rs) < 2:
        return 0.5

    # Linear regression: log(R/S) = H * log(lag) + c
    hurst = float(np.polyfit(log_lags, log_rs, 1)[0])
    return float(np.clip(hurst, 0.01, 0.99))
