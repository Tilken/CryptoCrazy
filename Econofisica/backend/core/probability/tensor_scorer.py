"""
Tensorized batch scorer for vectorized evolution.

Replaces per-bar TradeScorer.score() calls with a single matrix operation
over ALL bars. For N bars and 16 features:

    features_matrix: (N, 16)
    weights_vector:  (16,)
    logits = w0 + features_matrix @ weights_vector   → (N,)
    p_wins = sigmoid(logits)                          → (N,)

For population-level scoring (M genomes × N bars):

    weights_matrix:  (M, 16)
    p_wins_matrix = sigmoid(w0s + weights_matrix @ features_matrix.T)  → (M, N)

Feature normalization matches scorer.py _extract_features() exactly.
"""
import numpy as np
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Ordered feature keys matching the weight vector layout.
# Must stay in sync with _WEIGHT_KEYS below.
_FEATURE_KEYS = [
    "hurst", "entropy", "kalman_deviation", "dfa_alpha", "vol_ratio",
    "regime_stability", "levy_tail", "tsallis_entropy", "lyapunov_exponent",
    "psd_beta", "autocorrelation", "obi", "tfi", "vpin", "oi_change",
    "ising_susceptibility",
]

_WEIGHT_KEYS = [
    "w_hurst", "w_entropy", "w_kalman", "w_dfa", "w_vol",
    "w_stability", "w_levy", "w_tsallis", "w_lyapunov",
    "w_psd", "w_autocorr", "w_obi", "w_tfi", "w_vpin", "w_oi",
    "w_ising_chi",
]

N_FEATURES = len(_FEATURE_KEYS)  # 16


def _batch_sigmoid(x: np.ndarray) -> np.ndarray:
    """Numerically stable vectorized sigmoid."""
    x = np.clip(x, -20.0, 20.0)
    return 1.0 / (1.0 + np.exp(-x))


def _safe_arr(features_dict: dict, key: str, n: int, default: float) -> np.ndarray:
    """Extract array from dict, filling with default if missing or wrong size."""
    val = features_dict.get(key)
    if val is None:
        return np.full(n, default, dtype=np.float64)
    arr = np.asarray(val, dtype=np.float64).ravel()
    if arr.shape[0] != n:
        logger.warning(
            "TensorScorer: feature '%s' has %d elements, expected %d — padding with default",
            key, arr.shape[0], n,
        )
        padded = np.full(n, default, dtype=np.float64)
        m = min(arr.shape[0], n)
        padded[:m] = arr[:m]
        return padded
    return arr


class TensorScorer:
    """
    Batch scorer: computes P(win) for ALL bars in a single matrix multiply.

    Drop-in replacement for TradeScorer when action-direction is not needed
    (evolution fitness loop scores direction-neutral — Kalman/autocorr/OBI/TFI
    use absolute values for directionless P(quality)).

    For directional scoring, use ``score_batch_directional`` which accepts
    a sign array (+1 for buy, -1 for sell).
    """

    def __init__(self, weights: dict):
        """
        Args:
            weights: dict with keys w_hurst, w_entropy, w_kalman, w_dfa, w_vol,
                     w_stability, w_tsallis, w_lyapunov, w_psd, w_autocorr,
                     w_obi, w_tfi, w_vpin, w_oi, w_ising_chi.
                     Also reads 'w0' for bias (default 0.0).
        """
        self._w0 = float(weights.get("w0", 0.0))

        # Levy penalty always has weight 1.0 (hard-coded in scorer.py)
        self._weights_vec = np.array([
            float(weights.get("w_hurst", 0.8)),
            float(weights.get("w_entropy", -0.6)),
            float(weights.get("w_kalman", 0.5)),
            float(weights.get("w_dfa", 0.7)),
            float(weights.get("w_vol", -0.4)),
            float(weights.get("w_stability", 0.6)),
            1.0,  # levy_penalty — fixed weight (scorer.py line 198)
            float(weights.get("w_tsallis", 0.4)),
            float(weights.get("w_lyapunov", -0.5)),
            float(weights.get("w_psd", 0.3)),
            float(weights.get("w_autocorr", 0.0)),
            float(weights.get("w_obi", 0.6)),
            float(weights.get("w_tfi", 0.5)),
            float(weights.get("w_vpin", -0.4)),
            float(weights.get("w_oi", 0.3)),
            float(weights.get("w_ising_chi", -0.3)),
        ], dtype=np.float64)

    # ──────────────────────────────────────────────────────────────────────
    # Feature normalisation (matches scorer.py _extract_features exactly)
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _normalize_features(features_dict: dict, n: int) -> np.ndarray:
        """
        Build normalised feature matrix (N, 16) from raw feature arrays.

        Direction-neutral: Kalman, autocorr, OBI, TFI, OI use absolute values
        (the evolution Numba loop handles direction internally).
        """
        hurst = _safe_arr(features_dict, "hurst", n, 0.5)
        entropy = _safe_arr(features_dict, "entropy", n, 0.5)
        kalman_dev = _safe_arr(features_dict, "kalman_deviation", n, 0.0)
        dfa = _safe_arr(features_dict, "dfa_alpha", n, 0.5)
        vol = _safe_arr(features_dict, "vol_ratio", n, 1.0)
        stability = _safe_arr(features_dict, "regime_stability", n, 0.5)
        levy = _safe_arr(features_dict, "levy_tail", n, 3.0)
        tsallis = _safe_arr(features_dict, "tsallis_entropy", n, 0.5)
        lyapunov = _safe_arr(features_dict, "lyapunov_exponent", n, 0.0)
        psd = _safe_arr(features_dict, "psd_beta", n, 1.0)
        autocorr = _safe_arr(features_dict, "autocorrelation", n, 0.0)
        obi = _safe_arr(features_dict, "obi", n, 0.0)
        tfi = _safe_arr(features_dict, "tfi", n, 0.0)
        vpin = _safe_arr(features_dict, "vpin", n, 0.0)
        oi = _safe_arr(features_dict, "oi_change", n, 0.0)
        ising = _safe_arr(features_dict, "ising_susceptibility", n, 0.0)

        # Normalise — clip to [-1, 1] like scorer.py
        f_hurst = np.clip((hurst - 0.5) * 2.0, -1.0, 1.0)
        f_entropy = np.clip(-(entropy - 0.5) * 2.0, -1.0, 1.0)
        f_kalman = np.clip(np.abs(kalman_dev), 0.0, 1.0)  # abs for direction-neutral
        f_dfa = np.clip((dfa - 0.5) * 2.0, -1.0, 1.0)
        f_vol = np.clip(-(vol - 1.0), -1.0, 1.0)
        f_stability = np.clip(stability * 2.0 - 1.0, -1.0, 1.0)
        f_levy = np.clip((2.0 - levy) / 2.0, -1.0, 0.0)  # penalty only
        f_tsallis = np.clip(-(tsallis - 0.5) * 2.0, -1.0, 1.0)
        f_lyapunov = np.clip(-lyapunov, -1.0, 1.0)
        f_psd = np.clip((psd - 1.0) / 1.5, -1.0, 1.0)
        f_autocorr = np.clip(autocorr * 2.0, -1.0, 1.0)  # abs magnitude
        f_obi = np.clip(obi, -1.0, 1.0)
        f_tfi = np.clip(tfi, -1.0, 1.0)
        f_vpin = np.clip(-vpin, -1.0, 0.0)  # penalty only
        f_oi = np.clip(oi * 5.0, -1.0, 1.0)
        f_ising = np.clip(-ising * 2.0, -1.0, 0.0)  # penalty only

        # Stack into (N, 16)
        return np.column_stack([
            f_hurst, f_entropy, f_kalman, f_dfa, f_vol, f_stability,
            f_levy, f_tsallis, f_lyapunov, f_psd, f_autocorr,
            f_obi, f_tfi, f_vpin, f_oi, f_ising,
        ])

    @staticmethod
    def _normalize_features_directional(
        features_dict: dict, n: int, direction: np.ndarray,
    ) -> np.ndarray:
        """
        Build normalised feature matrix with direction-dependent features.

        ``direction`` is +1 (buy) or -1 (sell) for each bar.
        Matches scorer.py per-action logic exactly.
        """
        hurst = _safe_arr(features_dict, "hurst", n, 0.5)
        entropy = _safe_arr(features_dict, "entropy", n, 0.5)
        kalman_dev = _safe_arr(features_dict, "kalman_deviation", n, 0.0)
        dfa = _safe_arr(features_dict, "dfa_alpha", n, 0.5)
        vol = _safe_arr(features_dict, "vol_ratio", n, 1.0)
        stability = _safe_arr(features_dict, "regime_stability", n, 0.5)
        levy = _safe_arr(features_dict, "levy_tail", n, 3.0)
        tsallis = _safe_arr(features_dict, "tsallis_entropy", n, 0.5)
        lyapunov = _safe_arr(features_dict, "lyapunov_exponent", n, 0.0)
        psd = _safe_arr(features_dict, "psd_beta", n, 1.0)
        autocorr = _safe_arr(features_dict, "autocorrelation", n, 0.0)
        obi = _safe_arr(features_dict, "obi", n, 0.0)
        tfi = _safe_arr(features_dict, "tfi", n, 0.0)
        vpin = _safe_arr(features_dict, "vpin", n, 0.0)
        oi = _safe_arr(features_dict, "oi_change", n, 0.0)
        ising = _safe_arr(features_dict, "ising_susceptibility", n, 0.0)

        d = direction  # +1 or -1

        f_hurst = np.clip((hurst - 0.5) * 2.0, -1.0, 1.0)
        f_entropy = np.clip(-(entropy - 0.5) * 2.0, -1.0, 1.0)
        # Kalman: buy → negative deviation favours, sell → positive favours
        f_kalman = np.clip(-d * kalman_dev, -1.0, 1.0)
        f_dfa = np.clip((dfa - 0.5) * 2.0, -1.0, 1.0)
        f_vol = np.clip(-(vol - 1.0), -1.0, 1.0)
        f_stability = np.clip(stability * 2.0 - 1.0, -1.0, 1.0)
        f_levy = np.clip((2.0 - levy) / 2.0, -1.0, 0.0)
        f_tsallis = np.clip(-(tsallis - 0.5) * 2.0, -1.0, 1.0)
        f_lyapunov = np.clip(-lyapunov, -1.0, 1.0)
        f_psd = np.clip((psd - 1.0) / 1.5, -1.0, 1.0)
        # Autocorr: buy → positive momentum helps; sell → negative
        f_autocorr = np.clip(d * autocorr * 2.0, -1.0, 1.0)
        # OBI / TFI: buy → positive helps; sell → flip sign
        f_obi = np.clip(d * obi, -1.0, 1.0)
        f_tfi = np.clip(d * tfi, -1.0, 1.0)
        f_vpin = np.clip(-vpin, -1.0, 0.0)
        # OI confirms trend in both directions (scorer.py line 141)
        f_oi = np.clip(oi * 5.0, -1.0, 1.0)
        f_ising = np.clip(-ising * 2.0, -1.0, 0.0)

        return np.column_stack([
            f_hurst, f_entropy, f_kalman, f_dfa, f_vol, f_stability,
            f_levy, f_tsallis, f_lyapunov, f_psd, f_autocorr,
            f_obi, f_tfi, f_vpin, f_oi, f_ising,
        ])

    # ──────────────────────────────────────────────────────────────────────
    # Core scoring
    # ──────────────────────────────────────────────────────────────────────

    def score_batch(self, features_dict: dict) -> np.ndarray:
        """
        Score ALL bars at once (direction-neutral).

        Args:
            features_dict: dict of arrays from precompute_all_features().
                Keys: "hurst", "entropy", "kalman_deviation", "dfa_alpha",
                      "vol_ratio", "regime_stability", "levy_tail",
                      "tsallis_entropy", "lyapunov_exponent", "psd_beta",
                      "autocorrelation", "obi", "tfi", "vpin", "oi_change",
                      "ising_susceptibility"
                Each value is np.ndarray of shape (N,).

        Returns:
            p_wins: np.ndarray of shape (N,) — P(win) for each bar [0, 1].
        """
        # Infer N from the first available feature array
        n = self._infer_n(features_dict)
        if n == 0:
            return np.array([], dtype=np.float64)

        features_matrix = self._normalize_features(features_dict, n)  # (N, 16)

        # Replace any NaN with 0 to prevent propagation
        np.nan_to_num(features_matrix, copy=False, nan=0.0)

        logits = self._w0 + features_matrix @ self._weights_vec  # (N,)

        # Guard against non-finite logits
        logits = np.where(np.isfinite(logits), logits, 0.0)

        return _batch_sigmoid(logits)

    def score_batch_directional(
        self, features_dict: dict, direction: np.ndarray,
    ) -> np.ndarray:
        """
        Score ALL bars with direction-dependent features.

        Args:
            features_dict: same as score_batch.
            direction: np.ndarray of shape (N,) with +1 (buy) or -1 (sell).

        Returns:
            p_wins: np.ndarray of shape (N,) — P(win) for each bar.
        """
        n = self._infer_n(features_dict)
        if n == 0:
            return np.array([], dtype=np.float64)

        direction = np.asarray(direction, dtype=np.float64).ravel()
        if direction.shape[0] != n:
            raise ValueError(
                f"direction length {direction.shape[0]} != feature length {n}"
            )

        features_matrix = self._normalize_features_directional(
            features_dict, n, direction,
        )
        np.nan_to_num(features_matrix, copy=False, nan=0.0)

        logits = self._w0 + features_matrix @ self._weights_vec
        logits = np.where(np.isfinite(logits), logits, 0.0)

        return _batch_sigmoid(logits)

    # ──────────────────────────────────────────────────────────────────────
    # Signal generation
    # ──────────────────────────────────────────────────────────────────────

    def generate_signals(
        self,
        features_dict: dict,
        p_wins: np.ndarray,
        p_min_threshold: float,
        regime_arr: np.ndarray,
        closes: Optional[np.ndarray] = None,
        fast_ma: int = 10,
        slow_ma: int = 50,
        z_threshold: float = 1.5,
        hull_period: int = 30,
        use_hull: bool = False,
    ) -> np.ndarray:
        """
        Generate buy/sell/hold signals for ALL bars at once.

        Args:
            features_dict: pre-computed features.
            p_wins: from score_batch(), shape (N,).
            p_min_threshold: minimum P(win) to trade.
            regime_arr: np.ndarray of shape (N,) with values in
                        {"trending", "mean_reverting", "random"} or
                        numeric codes (1=trending, -1=mean_reverting, 0=random).
            closes: close prices, shape (N,). Required for MA / z-score signals.
            fast_ma: fast MA period for trending signal.
            slow_ma: slow MA period for trending signal.
            z_threshold: z-score threshold for mean-reversion signal.
            hull_period: Hull MA period (used if use_hull=True).
            use_hull: whether to use HMA instead of SMA crossover.

        Returns:
            signals: np.ndarray of shape (N,) — 1=buy, -1=sell, 0=hold.
        """
        n = len(p_wins)
        signals = np.zeros(n, dtype=np.int8)

        if closes is None or n == 0:
            return signals

        closes = np.asarray(closes, dtype=np.float64)

        # ── Convert string regime to numeric if needed ──
        regime_num = self._regime_to_numeric(regime_arr, n)

        # ── Probability gate ──
        prob_ok = p_wins > p_min_threshold

        # ── Trending signal: MA crossover or HMA direction ──
        if use_hull:
            hma = _hull_ma(closes, hull_period)
            trend_signal = np.zeros(n, dtype=np.int8)
            trend_signal[1:] = np.where(hma[1:] > hma[:-1], 1, -1)
        else:
            sma_fast = _rolling_mean(closes, fast_ma)
            sma_slow = _rolling_mean(closes, slow_ma)
            trend_signal = np.where(sma_fast > sma_slow, 1, -1).astype(np.int8)

        # ── Mean-reverting signal: z-score of price vs rolling mean ──
        roll_mean = _rolling_mean(closes, slow_ma)
        roll_std = _rolling_std(closes, slow_ma)
        # Avoid division by zero
        safe_std = np.where(roll_std > 1e-12, roll_std, 1.0)
        z_score = (closes - roll_mean) / safe_std
        mr_signal = np.zeros(n, dtype=np.int8)
        mr_signal[z_score < -z_threshold] = 1   # oversold → buy
        mr_signal[z_score > z_threshold] = -1    # overbought → sell

        # ── Combine by regime ──
        is_trending = regime_num == 1
        is_mean_rev = regime_num == -1
        # random regime → hold (signals stays 0)

        signals = np.where(is_trending, trend_signal, signals)
        signals = np.where(is_mean_rev, mr_signal, signals)

        # ── Gate by probability ──
        signals = np.where(prob_ok, signals, 0).astype(np.int8)

        return signals

    # ──────────────────────────────────────────────────────────────────────
    # GPU path (optional CuPy)
    # ──────────────────────────────────────────────────────────────────────

    def score_batch_gpu(self, features_dict: dict) -> np.ndarray:
        """
        Same as score_batch but attempts GPU acceleration via CuPy.

        Falls back to CPU if CuPy is not installed.
        """
        try:
            import cupy as cp  # type: ignore[import-untyped]
        except ImportError:
            return self.score_batch(features_dict)

        n = self._infer_n(features_dict)
        if n == 0:
            return np.array([], dtype=np.float64)

        features_matrix = self._normalize_features(features_dict, n)
        np.nan_to_num(features_matrix, copy=False, nan=0.0)

        # Transfer to GPU
        fm_gpu = cp.asarray(features_matrix)
        wv_gpu = cp.asarray(self._weights_vec)

        logits_gpu = float(self._w0) + fm_gpu @ wv_gpu
        logits_gpu = cp.clip(logits_gpu, -20.0, 20.0)
        p_wins_gpu = 1.0 / (1.0 + cp.exp(-logits_gpu))

        return cp.asnumpy(p_wins_gpu)

    # ──────────────────────────────────────────────────────────────────────
    # Population-level scoring
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def score_population(
        genomes: list, features_dict: dict,
    ) -> np.ndarray:
        """
        Score ALL genomes x ALL bars in one matrix operation.

        Args:
            genomes: list of genome dicts (each with weight keys).
            features_dict: pre-computed features (shared across all genomes).

        Returns:
            p_wins_matrix: np.ndarray of shape (n_genomes, N).
        """
        if not genomes:
            return np.array([], dtype=np.float64).reshape(0, 0)

        # Infer N
        n = 0
        for v in features_dict.values():
            arr = np.asarray(v)
            if arr.ndim >= 1 and arr.shape[0] > 0:
                n = arr.shape[0]
                break
        if n == 0:
            return np.zeros((len(genomes), 0), dtype=np.float64)

        features_matrix = TensorScorer._normalize_features(features_dict, n)  # (N, 16)
        np.nan_to_num(features_matrix, copy=False, nan=0.0)

        m = len(genomes)
        w0s = np.zeros(m, dtype=np.float64)
        weights_matrix = np.zeros((m, N_FEATURES), dtype=np.float64)

        for i, g in enumerate(genomes):
            w0s[i] = float(g.get("w0", 0.0))
            weights_matrix[i] = [
                float(g.get("w_hurst", 0.8)),
                float(g.get("w_entropy", -0.6)),
                float(g.get("w_kalman", 0.5)),
                float(g.get("w_dfa", 0.7)),
                float(g.get("w_vol", -0.4)),
                float(g.get("w_stability", 0.6)),
                1.0,  # levy — fixed
                float(g.get("w_tsallis", 0.4)),
                float(g.get("w_lyapunov", -0.5)),
                float(g.get("w_psd", 0.3)),
                float(g.get("w_autocorr", 0.0)),
                float(g.get("w_obi", 0.6)),
                float(g.get("w_tfi", 0.5)),
                float(g.get("w_vpin", -0.4)),
                float(g.get("w_oi", 0.3)),
                float(g.get("w_ising_chi", -0.3)),
            ]

        # (M, 16) @ (16, N) → (M, N)  then add bias column
        logits = w0s[:, np.newaxis] + weights_matrix @ features_matrix.T

        logits = np.where(np.isfinite(logits), logits, 0.0)
        return _batch_sigmoid(logits)

    @staticmethod
    def score_population_gpu(
        genomes: list, features_dict: dict,
    ) -> np.ndarray:
        """GPU-accelerated population scoring. Falls back to CPU."""
        try:
            import cupy as cp  # type: ignore[import-untyped]
        except ImportError:
            return TensorScorer.score_population(genomes, features_dict)

        if not genomes:
            return np.array([], dtype=np.float64).reshape(0, 0)

        n = 0
        for v in features_dict.values():
            arr = np.asarray(v)
            if arr.ndim >= 1 and arr.shape[0] > 0:
                n = arr.shape[0]
                break
        if n == 0:
            return np.zeros((len(genomes), 0), dtype=np.float64)

        features_matrix = TensorScorer._normalize_features(features_dict, n)
        np.nan_to_num(features_matrix, copy=False, nan=0.0)

        m = len(genomes)
        w0s = np.zeros(m, dtype=np.float64)
        weights_matrix = np.zeros((m, N_FEATURES), dtype=np.float64)

        for i, g in enumerate(genomes):
            w0s[i] = float(g.get("w0", 0.0))
            weights_matrix[i] = [
                float(g.get("w_hurst", 0.8)),
                float(g.get("w_entropy", -0.6)),
                float(g.get("w_kalman", 0.5)),
                float(g.get("w_dfa", 0.7)),
                float(g.get("w_vol", -0.4)),
                float(g.get("w_stability", 0.6)),
                1.0,
                float(g.get("w_tsallis", 0.4)),
                float(g.get("w_lyapunov", -0.5)),
                float(g.get("w_psd", 0.3)),
                float(g.get("w_autocorr", 0.0)),
                float(g.get("w_obi", 0.6)),
                float(g.get("w_tfi", 0.5)),
                float(g.get("w_vpin", -0.4)),
                float(g.get("w_oi", 0.3)),
                float(g.get("w_ising_chi", -0.3)),
            ]

        fm_gpu = cp.asarray(features_matrix)
        wm_gpu = cp.asarray(weights_matrix)
        w0_gpu = cp.asarray(w0s)

        logits_gpu = w0_gpu[:, cp.newaxis] + wm_gpu @ fm_gpu.T
        logits_gpu = cp.clip(logits_gpu, -20.0, 20.0)
        p_gpu = 1.0 / (1.0 + cp.exp(-logits_gpu))

        return cp.asnumpy(p_gpu)

    # ──────────────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _infer_n(features_dict: dict) -> int:
        """Infer bar count from the first non-empty feature array."""
        for v in features_dict.values():
            arr = np.asarray(v)
            if arr.ndim >= 1 and arr.shape[0] > 0:
                return arr.shape[0]
        return 0

    @staticmethod
    def _regime_to_numeric(regime_arr: np.ndarray, n: int) -> np.ndarray:
        """Convert regime array to numeric: 1=trending, -1=mean_reverting, 0=random."""
        regime_arr = np.asarray(regime_arr)
        if regime_arr.dtype.kind in ("i", "f"):
            return regime_arr.astype(np.int8)

        # String regime array
        result = np.zeros(n, dtype=np.int8)
        for i in range(n):
            val = str(regime_arr[i]).lower()
            if "trend" in val:
                result[i] = 1
            elif "mean" in val or "rev" in val:
                result[i] = -1
            # else: 0 (random)
        return result

    @staticmethod
    def from_genome(genome) -> "TensorScorer":
        """
        Create TensorScorer from a StrategyGenome instance or dict.

        Accepts both StrategyGenome objects and plain dicts.
        """
        if hasattr(genome, "to_dict"):
            d = genome.to_dict()
        else:
            d = dict(genome)
        return TensorScorer(d)


# ──────────────────────────────────────────────────────────────────────────
# Vectorised MA helpers (pure NumPy, no pandas dependency)
# ──────────────────────────────────────────────────────────────────────────

def _rolling_mean(arr: np.ndarray, window: int) -> np.ndarray:
    """Simple rolling mean. First ``window-1`` values use expanding window."""
    out = np.empty_like(arr)
    cumsum = np.cumsum(arr)
    out[window - 1:] = (cumsum[window - 1:] - np.concatenate([[0], cumsum[:-window]])[1:]) / window
    # Expanding window for leading bars
    for i in range(min(window - 1, len(arr))):
        out[i] = cumsum[i] / (i + 1)
    return out


def _rolling_std(arr: np.ndarray, window: int) -> np.ndarray:
    """Rolling standard deviation. First ``window-1`` values use expanding window."""
    n = len(arr)
    out = np.empty(n, dtype=np.float64)
    for i in range(n):
        start = max(0, i - window + 1)
        seg = arr[start:i + 1]
        out[i] = np.std(seg) if len(seg) > 1 else 0.0
    return out


def _wma(arr: np.ndarray, period: int) -> np.ndarray:
    """Weighted moving average (linear weights)."""
    weights = np.arange(1, period + 1, dtype=np.float64)
    w_sum = weights.sum()
    out = np.full_like(arr, np.nan)
    for i in range(period - 1, len(arr)):
        out[i] = np.dot(arr[i - period + 1: i + 1], weights) / w_sum
    # Fill leading NaNs with expanding WMA
    for i in range(period - 1):
        w = np.arange(1, i + 2, dtype=np.float64)
        out[i] = np.dot(arr[:i + 1], w) / w.sum()
    return out


def _hull_ma(arr: np.ndarray, period: int) -> np.ndarray:
    """
    Hull Moving Average: HMA = WMA(2*WMA(n/2) - WMA(n), sqrt(n)).

    Reduces lag while maintaining smoothness.
    """
    half = max(2, period // 2)
    sqrt_p = max(2, int(np.sqrt(period)))
    wma_half = _wma(arr, half)
    wma_full = _wma(arr, period)
    raw = 2.0 * wma_half - wma_full
    return _wma(raw, sqrt_p)
