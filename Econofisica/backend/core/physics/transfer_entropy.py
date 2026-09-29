"""
Transfer Entropy — Rastreador de Causalidade / Fluxo de Informação.

Mede a quantidade de informação direcional que flui de uma série temporal
para outra, usando entropia condicional com binning por quantis.

TE(X -> Y) = H(Y_t | Y_{t-1}) - H(Y_t | Y_{t-1}, X_{t-1})

Positivo: X fornece informação sobre Y além do histórico de Y.
Assimétrico: TE(X->Y) != TE(Y->X) — revela quem lidera quem.

Implementação pura numpy (sem dependência de NPEET/coniii).
Usa binning por quantis + teste de permutação para significância.

Referência: Schreiber, T. "Measuring Information Transfer" (2000).
"""
import logging
import time as _time
from dataclasses import dataclass, field
from typing import Dict, List

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class TEResult:
    """Transfer Entropy result for a pair."""
    source: str
    target: str
    te_value: float        # TE(source -> target) in bits
    p_value: float         # Statistical significance (permutation test)
    significant: bool      # p < 0.05


@dataclass
class TEMatrixResult:
    """Full TE matrix for multiple assets."""
    symbols: List[str]
    matrix: Dict[str, Dict[str, float]]         # Asymmetric: matrix[source][target]
    significance: Dict[str, Dict[str, bool]]
    dominant_influencer: str   # Symbol with highest outgoing TE
    most_influenced: str       # Symbol with highest incoming TE
    analysis_time_sec: float
    pairs: List[TEResult] = field(default_factory=list)  # All significant pairs


def _quantile_bin(x: np.ndarray, n_bins: int) -> np.ndarray:
    """Bin values into n_bins quantile buckets."""
    n = len(x)
    ranks = np.argsort(np.argsort(x))
    return (ranks * n_bins // n).astype(int)


def _conditional_entropy_binned(
    y_future: np.ndarray,
    *conditions: np.ndarray,
    n_bins: int = 8,
) -> float:
    """
    Estimate H(Y_future | conditions...) using quantile binning.

    Bins each variable into quantile bins, computes conditional entropy
    from the joint distribution.
    """
    n = len(y_future)
    if n < 20:
        return 0.0

    y_binned = _quantile_bin(y_future, n_bins)

    # Create joint state index for all conditions
    cond_state = np.zeros(n, dtype=np.int64)
    multiplier = 1
    for c in conditions:
        cond_state += _quantile_bin(c, n_bins) * multiplier
        multiplier *= n_bins

    # H(Y | conditions) = sum_c P(c) * H(Y | c)
    unique_states = np.unique(cond_state)
    h_cond = 0.0

    for state in unique_states:
        mask = cond_state == state
        p_state = mask.sum() / n
        if p_state < 1e-10:
            continue

        y_in_state = y_binned[mask]
        counts = np.bincount(y_in_state, minlength=n_bins)
        probs = counts / counts.sum()
        probs = probs[probs > 1e-10]
        h_y_given_state = float(-np.sum(probs * np.log2(probs)))

        h_cond += p_state * h_y_given_state

    return float(h_cond)


def transfer_entropy(
    source: np.ndarray,
    target: np.ndarray,
    lag: int = 1,
    n_bins: int = 8,
) -> float:
    """
    Compute Transfer Entropy from source -> target.

    TE(X -> Y) = H(Y_t | Y_{t-1}) - H(Y_t | Y_{t-1}, X_{t-1})

    Args:
        source: Time series of source (returns)
        target: Time series of target (returns)
        lag: Lag for conditioning
        n_bins: Number of quantile bins

    Returns:
        te: Transfer entropy in bits (>= 0)
    """
    n = min(len(source), len(target))
    if n < lag + 20:
        return 0.0

    # M3: warn if source or target is constant (TE=0 is trivially correct but misleading)
    if np.std(source[:n]) < 1e-10 or np.std(target[:n]) < 1e-10:
        logger.warning(
            "TE=0 because source or target returns are constant. "
            "This may produce misleading results in portfolio optimization."
        )
        return 0.0

    # Align series
    y_future = target[lag:n]
    y_past = target[:n - lag]
    x_past = source[:n - lag]

    # Trim to same length
    min_len = min(len(y_future), len(y_past), len(x_past))
    y_future = y_future[:min_len]
    y_past = y_past[:min_len]
    x_past = x_past[:min_len]

    # H(Y_t | Y_{t-1})
    h_y_given_ypast = _conditional_entropy_binned(y_future, y_past, n_bins=n_bins)

    # H(Y_t | Y_{t-1}, X_{t-1})
    h_y_given_both = _conditional_entropy_binned(y_future, y_past, x_past, n_bins=n_bins)

    te = max(0.0, h_y_given_ypast - h_y_given_both)
    return float(te)


def transfer_entropy_with_significance(
    source: np.ndarray,
    target: np.ndarray,
    source_name: str = "",
    target_name: str = "",
    lag: int = 1,
    n_bins: int = 8,
    n_permutations: int = 100,
) -> TEResult:
    """
    TE with permutation test for statistical significance.

    Shuffles the source to create a null distribution,
    computes p-value as fraction of permuted TE >= observed TE.
    """
    te_observed = transfer_entropy(source, target, lag, n_bins)

    # Permutation test
    rng = np.random.default_rng()
    te_null = np.zeros(n_permutations)
    for i in range(n_permutations):
        source_shuffled = rng.permutation(source)
        te_null[i] = transfer_entropy(source_shuffled, target, lag, n_bins)

    # F8 fix: include observed value in denominator (North et al. correction)
    p_value = float((np.sum(te_null >= te_observed) + 1) / (len(te_null) + 1))

    return TEResult(
        source=source_name,
        target=target_name,
        te_value=round(te_observed, 6),
        p_value=round(p_value, 4),
        significant=p_value < 0.05,
    )


def compute_te_matrix(
    returns_dict: Dict[str, np.ndarray],
    lag: int = 1,
    n_bins: int = 8,
    n_permutations: int = 50,
) -> TEMatrixResult:
    """
    Compute full asymmetric Transfer Entropy matrix.

    O(N^2) pairs, each with permutation test.

    Args:
        returns_dict: {symbol: returns_array}
        lag: TE lag
        n_bins: Quantile bins
        n_permutations: For significance test
    """
    start = _time.time()

    symbols = list(returns_dict.keys())
    n = len(symbols)

    matrix: Dict[str, Dict[str, float]] = {s: {} for s in symbols}
    significance: Dict[str, Dict[str, bool]] = {s: {} for s in symbols}
    pairs: List[TEResult] = []

    for i, src in enumerate(symbols):
        for j, tgt in enumerate(symbols):
            if i == j:
                matrix[src][tgt] = 0.0
                significance[src][tgt] = False
                continue

            result = transfer_entropy_with_significance(
                returns_dict[src], returns_dict[tgt],
                source_name=src, target_name=tgt,
                lag=lag, n_bins=n_bins, n_permutations=n_permutations,
            )
            matrix[src][tgt] = result.te_value
            significance[src][tgt] = result.significant

            if result.significant:
                pairs.append(result)

    # Find dominant influencer (highest total outgoing TE)
    outgoing = {s: sum(matrix[s][t] for t in symbols if t != s) for s in symbols}
    incoming = {s: sum(matrix[t][s] for t in symbols if t != s) for s in symbols}

    dominant = max(outgoing, key=outgoing.get) if outgoing else symbols[0]
    influenced = max(incoming, key=incoming.get) if incoming else symbols[0]

    # Sort pairs by TE value descending
    pairs.sort(key=lambda p: p.te_value, reverse=True)

    elapsed = _time.time() - start
    logger.info(f"TE matrix computed: {n} symbols, {len(pairs)} significant pairs, "
                f"dominant={dominant}, elapsed={elapsed:.1f}s")

    return TEMatrixResult(
        symbols=symbols,
        matrix=matrix,
        significance=significance,
        dominant_influencer=dominant,
        most_influenced=influenced,
        analysis_time_sec=round(elapsed, 2),
        pairs=pairs,
    )
