"""Expoente de Hurst — R/S e DFA. Porte de core/hurst.py da branch v2.

H < 0.5 → reversão à média · H = 0.5 → passeio aleatório · H > 0.5 → tendência.

Código portado sem alteração de fórmula (só numpy puro). DFA é usado quando
há >= 100 pontos; R/S abaixo disso.
"""
from __future__ import annotations

import numpy as np


def calculate_hurst_rs(prices: np.ndarray, max_lag: int = 20) -> float:
    """Hurst por Rescaled Range (R/S). Melhor para séries curtas (<100)."""
    if len(prices) < 20:
        return 0.5

    log_returns = np.diff(np.log(prices))
    n = len(log_returns)

    log_rs, log_lags = [], []
    for lag in range(2, min(max_lag, n // 2)):
        n_chunks = n // lag
        if n_chunks < 1:
            continue
        # Todos os chunks de uma vez. Mesma conta do laço original (R/S por
        # chunk, média dos que têm desvio não-nulo) — esta função é chamada
        # uma vez por dia de backtest, o laço em Python dominava o perfil.
        chunks = log_returns[:n_chunks * lag].reshape(n_chunks, lag)
        cumdev = np.cumsum(chunks - chunks.mean(axis=1, keepdims=True), axis=1)
        R = cumdev.max(axis=1) - cumdev.min(axis=1)
        S = chunks.std(axis=1, ddof=1)
        ok = S > 1e-10
        if np.any(ok):
            log_rs.append(np.log(float((R[ok] / S[ok]).mean())))
            log_lags.append(np.log(lag))

    if len(log_rs) < 2:
        return 0.5
    hurst = float(np.polyfit(log_lags, log_rs, 1)[0])
    if np.isnan(hurst) or np.isinf(hurst):
        return 0.5
    return float(np.clip(hurst, 0.01, 0.99))


def calculate_hurst_dfa(prices: np.ndarray, min_scale: int = 4,
                        max_scale: int = 50) -> float:
    """Hurst por Detrended Fluctuation Analysis. Mais robusto com tendência."""
    if len(prices) < 30:
        return 0.5

    log_returns = np.diff(np.log(prices))
    n = len(log_returns)
    profile = np.cumsum(log_returns - log_returns.mean())

    max_scale = min(max_scale, n // 4)
    if max_scale < min_scale:
        return 0.5
    scales = np.unique(np.logspace(np.log10(min_scale), np.log10(max_scale),
                                   num=15, dtype=int))
    scales = scales[scales >= min_scale]
    if len(scales) < 3:
        return 0.5

    log_scales, log_flucts = [], []
    for s in scales:
        n_windows = n // s
        if n_windows < 1:
            continue
        # Detrend linear de TODAS as janelas de uma vez. Mesma conta do
        # polyfit por janela (mínimos quadrados de grau 1), em forma fechada:
        # b = cov(x,y)/var(x), a = ȳ − b·x̄. Isto é chamado a cada dia do
        # backtest, então o laço em Python custava caro.
        seg = profile[:n_windows * s].reshape(n_windows, s)
        x = np.arange(s, dtype=float)
        x_c = x - x.mean()
        denom = float((x_c ** 2).sum())
        if denom <= 0:
            continue
        y_mean = seg.mean(axis=1, keepdims=True)
        slope = ((seg - y_mean) @ x_c)[:, None] / denom
        resid = seg - (y_mean + slope * x_c)
        F_s = float(np.sqrt((resid ** 2).mean(axis=1)).mean())
        if F_s > 1e-15:
            log_scales.append(np.log(float(s)))
            log_flucts.append(np.log(F_s))

    if len(log_scales) < 3:
        return 0.5
    hurst = float(np.polyfit(log_scales, log_flucts, 1)[0])
    if np.isnan(hurst) or np.isinf(hurst):
        return 0.5
    return float(np.clip(hurst, 0.01, 0.99))


def calculate_hurst(prices: np.ndarray, max_lag: int = 20) -> float:
    if len(prices) < 20:
        return 0.5
    if len(prices) >= 100:
        return calculate_hurst_dfa(prices)
    return calculate_hurst_rs(prices, max_lag=max_lag)
