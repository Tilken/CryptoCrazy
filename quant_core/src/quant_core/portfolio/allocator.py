"""Portfolio weight allocators: Equal-Weight, Inverse-Vol, Risk Parity, and Top-Down HRP."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.spatial.distance import squareform


def _nearest_pd(cov: np.ndarray, eps: float = 1e-8) -> np.ndarray:
    sym = 0.5 * (cov + cov.T)
    eigvals, eigvecs = np.linalg.eigh(sym)
    eigvals_clipped = np.maximum(eigvals, eps)
    return eigvecs @ np.diag(eigvals_clipped) @ eigvecs.T


def allocate_equal(names: list[str]) -> dict[str, float]:
    if not names:
        return {}
    w = 1.0 / len(names)
    return {n: w for n in names}


def allocate_inverse_vol(returns_df: pd.DataFrame) -> dict[str, float]:
    cols = list(returns_df.columns)
    if not cols:
        return {}
    if len(cols) == 1:
        return {cols[0]: 1.0}
    vols = np.maximum(returns_df.std(ddof=1).to_numpy(dtype=np.float64), 1e-8)
    inv = 1.0 / vols
    w = inv / np.sum(inv)
    return {c: float(w[i]) for i, c in enumerate(cols)}


def allocate_risk_parity(
    returns_df: pd.DataFrame,
    *,
    max_iter: int = 1000,
    tol: float = 1e-8,
) -> dict[str, float]:
    """Equal Risk Contribution (Maillard, Roncalli & Teiletche 2010) with PD repair."""
    cols = list(returns_df.columns)
    n = len(cols)
    if n == 0:
        return {}
    if n == 1:
        return {cols[0]: 1.0}

    cov = returns_df.cov().to_numpy(dtype=np.float64)
    cov = _nearest_pd(np.nan_to_num(cov, nan=0.0))

    w = np.ones(n, dtype=np.float64) / n
    for _ in range(max_iter):
        w_prev = w.copy()
        sigma_w = cov @ w
        rc = w * sigma_w
        tot = float(np.sum(rc))
        if tot <= 1e-15:
            return allocate_equal(cols)
        target = tot / n
        # Damped multiplicative update for guaranteed stability
        ratio = np.where(rc > 1e-15, target / rc, 1.0)
        w = w * np.sqrt(np.clip(ratio, 0.25, 4.0))
        w = np.maximum(w, 1e-12)
        w /= np.sum(w)
        if np.max(np.abs(w - w_prev)) < tol:
            break
    return {c: float(w[i]) for i, c in enumerate(cols)}


def _cluster_var(cov: np.ndarray, indices: list[int]) -> float:
    sub = cov[np.ix_(indices, indices)]
    diag = np.maximum(np.diag(sub), 1e-12)
    ivp = 1.0 / diag
    ivp /= np.sum(ivp)
    return float(ivp @ sub @ ivp)


def _apply_weight_cap(weights: dict[str, float], max_weight: float | None) -> dict[str, float]:
    """Iteratively cap single-strategy weight and redistribute excess proportionally."""
    if max_weight is None or not weights:
        return weights
    cap = float(max_weight)
    n = len(weights)
    if cap * n <= 1.0 + 1e-12:
        return allocate_equal(list(weights.keys()))
    w = {k: float(v) for k, v in weights.items()}
    for _ in range(20):
        over = [k for k, v in w.items() if v > cap + 1e-12]
        if not over:
            break
        excess = sum(w[k] - cap for k in over)
        for k in over:
            w[k] = cap
        under = [k for k in w if k not in over]
        u_sum = sum(w[k] for k in under)
        if u_sum <= 1e-12:
            share = excess / max(len(under), 1)
            for k in under:
                w[k] += share
        else:
            for k in under:
                w[k] += excess * (w[k] / u_sum)
    tot = sum(w.values())
    return {k: v / tot for k, v in w.items()} if tot > 0 else w


def allocate_hrp(
    returns_df: pd.DataFrame,
    *,
    linkage_method: str = "single",
    max_weight: float | None = 0.35,
) -> dict[str, float]:
    """Exact Top-Down Hierarchical Risk Parity (López de Prado 2016).

    1. Correlation distance d_ij = sqrt(0.5 * (1 - corr_ij)).
    2. Quasi-diagonalization via hierarchical clustering leaf ordering.
    3. Top-down recursive bisection inversely proportional to cluster variance.
    4. Optional ``max_weight`` cap so ultra-low-exposure sparse strategies cannot
       absorb >35% of portfolio capital.
    """
    cols = list(returns_df.columns)
    n = len(cols)
    if n == 0:
        return {}
    if n == 1:
        return {cols[0]: 1.0}
    if n == 2:
        return allocate_inverse_vol(returns_df)

    cov = _nearest_pd(np.nan_to_num(returns_df.cov().to_numpy(dtype=np.float64), nan=0.0))
    corr = returns_df.corr().fillna(0.0).to_numpy(dtype=np.float64)
    corr = np.clip(0.5 * (corr + corr.T), -1.0, 1.0)
    np.fill_diagonal(corr, 1.0)

    dist = np.sqrt(np.maximum(0.5 * (1.0 - corr), 0.0))
    np.fill_diagonal(dist, 0.0)
    condensed = squareform(dist, checks=False)
    link = linkage(condensed, method=linkage_method)
    sort_ix = list(leaves_list(link).astype(int))

    weights = np.ones(n, dtype=np.float64)
    clusters: list[list[int]] = [sort_ix]

    while clusters:
        next_clusters: list[list[int]] = []
        for cluster in clusters:
            if len(cluster) <= 1:
                continue
            mid = len(cluster) // 2
            left = cluster[:mid]
            right = cluster[mid:]
            v_left = _cluster_var(cov, left)
            v_right = _cluster_var(cov, right)
            denom = v_left + v_right
            alpha = (1.0 - v_left / denom) if denom > 1e-15 else 0.5
            weights[left] *= alpha
            weights[right] *= (1.0 - alpha)
            if len(left) > 1:
                next_clusters.append(left)
            if len(right) > 1:
                next_clusters.append(right)
        clusters = next_clusters

    weights /= np.sum(weights)
    raw = {cols[i]: float(weights[i]) for i in range(n)}
    return _apply_weight_cap(raw, max_weight)
