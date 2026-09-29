"""
Estratégia: Filtro de Regime (Hurst + Entropia)

Classifica o mercado em 3 regimes:
  - TRENDING (H > 0.6): mercado em tendência → seguir a tendência
  - MEAN_REVERTING (H < 0.4): mercado reversivo → operar contra o extremo
  - RANDOM (0.4 ≤ H ≤ 0.6): mercado aleatório → ficar de fora

Usa entropia de Shannon como filtro secundário:
  - Alta entropia reforça regime aleatório (sair do mercado)
  - Baixa entropia reforça regime estruturado (operar)
"""
import logging
from typing import Optional

import numpy as np
import pandas as pd
from .base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class RegimeFilterStrategy(BaseStrategy):
    """
    Estratégia baseada em detecção de regime de mercado.

    Parâmetros:
        hurst_window: Janela para calcular Hurst (default 100)
        entropy_window: Janela para calcular entropia (default 50)
        hurst_trend_threshold: H acima disso → trending (default 0.6)
        hurst_meanrev_threshold: H abaixo disso → mean-reverting (default 0.4)
        entropy_threshold: Entropia acima disso → mercado aleatório (default 0.8)
        trend_fast_ma: MA rápida para tendência (default 10)
        trend_slow_ma: MA lenta para tendência (default 30)
        meanrev_lookback: Janela para identificar extremos (default 20)
    """

    DEFAULT_PARAMS = {
        "hurst_window": 100,
        "entropy_window": 50,
        "hurst_trend_threshold": 0.60,
        "hurst_meanrev_threshold": 0.40,
        "entropy_threshold": 0.80,
        "trend_fast_ma": 10,
        "trend_slow_ma": 30,
        "meanrev_lookback": 20,
        "use_hull": False,     # Se True, usa HMA em vez de SMA crossover
        "hull_period": 30,     # Periodo do HMA (10-100)
    }

    def _classify_regime(self, H: float, entropy: float) -> str:
        """Classifica o regime atual."""
        if entropy > self.params["entropy_threshold"]:
            return "random"
        if H > self.params["hurst_trend_threshold"]:
            return "trending"
        if H < self.params["hurst_meanrev_threshold"]:
            return "mean_reverting"
        return "random"

    def compute(self, df: pd.DataFrame) -> Signal:
        # Defensive int casts (2026-05-15): genomes evolved by DE expose these
        # fields as floats. If a caller passes the raw genome dict as
        # strategy_params (instead of `StrategyGenome.get_strategy_params()`),
        # we'd otherwise crash on `prices[-188.0:]` etc.
        hurst_window = int(self.params["hurst_window"])
        entropy_window = int(self.params["entropy_window"])
        if not self.validate_df(df, hurst_window + 20):
            return Signal(action="hold", reason="Dados insuficientes para cálculo de Hurst")

        prices = df["close"].values.astype(float)
        returns = np.diff(np.log(prices + 1e-10))

        # Calcula Hurst e Entropia no ponto atual
        current_H = self.hurst_exponent(prices[-hurst_window:])
        current_entropy = self.shannon_entropy(returns[-entropy_window:])

        regime = self._classify_regime(current_H, current_entropy)

        indicators = {
            "hurst": round(current_H, 4),
            "entropy": round(current_entropy, 4),
            "regime": regime,
        }

        # ── Regime Aleatório: ficar de fora ──────────────────────────────────
        if regime == "random":
            return Signal(
                action="hold",
                confidence=0.0,
                reason=f"Regime aleatório (H={current_H:.3f}, Ent={current_entropy:.3f})",
                indicators=indicators,
            )

        # ── Regime Trending: seguir tendência via cruzamento de MAs ou HMA ──
        if regime == "trending":
            use_hull = self.params.get("use_hull", False)

            if use_hull:
                # Hull Moving Average: compara HMA atual vs anterior
                hull_period = int(self.params.get("hull_period", 30))
                min_len = hull_period + int(np.sqrt(hull_period)) + 2
                if len(prices) < min_len:
                    return Signal(action="hold", reason="Dados insuficientes para HMA", indicators=indicators)

                hma_now = self.hull_moving_average(prices, hull_period)
                hma_prev = self.hull_moving_average(prices[:-1], hull_period)
                current_price = float(prices[-1])

                indicators.update({
                    "hma": round(hma_now, 4),
                    "hma_prev": round(hma_prev, 4),
                    "hull_period": hull_period,
                })

                confidence = max(0.0, min(1.0, 0.7 * (current_H - self.params["hurst_trend_threshold"]) / 0.4))

                # HMA virou para cima e preco acima do HMA
                if hma_now > hma_prev and current_price > hma_now:
                    return Signal(
                        action="buy",
                        confidence=confidence,
                        reason=f"Tendencia de alta (H={current_H:.3f}) -- HMA({hull_period}) subindo",
                        indicators=indicators,
                    )
                # HMA virou para baixo e preco abaixo do HMA
                if hma_now < hma_prev and current_price < hma_now:
                    return Signal(
                        action="sell",
                        confidence=confidence,
                        reason=f"Tendencia de baixa (H={current_H:.3f}) -- HMA({hull_period}) descendo",
                        indicators=indicators,
                    )

                return Signal(
                    action="hold",
                    reason=f"Em tendencia, aguardando confirmacao HMA",
                    indicators=indicators,
                )
            else:
                # SMA crossover classico
                fast = int(self.params["trend_fast_ma"])
                slow = int(self.params["trend_slow_ma"])
                if len(prices) < slow + 2:
                    return Signal(action="hold", reason="Dados insuficientes para MAs", indicators=indicators)

                ma_fast = float(np.mean(prices[-fast:]))
                ma_slow = float(np.mean(prices[-slow:]))
                ma_fast_prev = float(np.mean(prices[-(fast + 1):-1]))
                ma_slow_prev = float(np.mean(prices[-(slow + 1):-1]))

                indicators.update({
                    "ma_fast": round(ma_fast, 4),
                    "ma_slow": round(ma_slow, 4),
                })

                # Cruzamento de alta
                if ma_fast > ma_slow and ma_fast_prev <= ma_slow_prev:
                    return Signal(
                        action="buy",
                        confidence=0.7 * (current_H - self.params["hurst_trend_threshold"]) / 0.4,
                        reason=f"Tendência de alta (H={current_H:.3f}) — cruzamento MA{fast}/MA{slow}",
                        indicators=indicators,
                    )
                # Cruzamento de baixa
                if ma_fast < ma_slow and ma_fast_prev >= ma_slow_prev:
                    return Signal(
                        action="sell",
                        confidence=0.7 * (current_H - self.params["hurst_trend_threshold"]) / 0.4,
                        reason=f"Tendência de baixa (H={current_H:.3f}) — cruzamento MA{fast}/MA{slow}",
                        indicators=indicators,
                    )

                return Signal(
                    action="hold",
                    reason=f"Em tendência, aguardando cruzamento MA",
                    indicators=indicators,
                )

        # ── Regime Mean-Reverting: operar nos extremos ───────────────────────
        if regime == "mean_reverting":
            lookback = int(self.params["meanrev_lookback"])
            window_prices = prices[-lookback:]
            mean_price = float(np.mean(window_prices))
            std_price = float(np.std(window_prices))
            current_price = float(prices[-1])

            if std_price == 0:
                return Signal(action="hold", reason="Volatilidade zero", indicators=indicators)

            z_score = (current_price - mean_price) / std_price

            indicators.update({
                "mean_price": round(mean_price, 4),
                "std_price": round(std_price, 4),
                "z_score": round(z_score, 3),
            })

            confidence = max(0.0, min(1.0, (self.params["hurst_meanrev_threshold"] - current_H) / 0.4))

            if z_score < -1.5:
                return Signal(
                    action="buy",
                    confidence=confidence,
                    reason=f"Reversão à média — preço {z_score:.2f}σ abaixo da média (H={current_H:.3f})",
                    indicators=indicators,
                )
            if z_score > 1.5:
                return Signal(
                    action="sell",
                    confidence=confidence,
                    reason=f"Reversão à média — preço {z_score:.2f}σ acima da média (H={current_H:.3f})",
                    indicators=indicators,
                )

            return Signal(
                action="hold",
                reason=f"Mean-reverting mas preço próximo à média (z={z_score:.2f})",
                indicators=indicators,
            )

        return Signal(action="hold", reason="Sem sinal", indicators=indicators)


# ══════════════════════════════════════════════════════════════════
# HMM Regime Detector — 3-state Hidden Markov Model
# ══════════════════════════════════════════════════════════════════

class HMMRegimeDetector:
    """
    Hidden Markov Model regime detector with 3 states:
      0 = Low Volatility / Mean Reverting
      1 = Normal / Trending
      2 = High Volatility / Crisis

    Uses hmmlearn GaussianHMM on returns + volatility features.
    Returns regime probabilities and a risk multiplier.
    """

    def __init__(self, n_states: int = 3, lookback: int = 252, refit_interval: int = 50):
        """
        MED-10: `refit_interval` controla quantos NOVOS bars sao necessarios entre
        refits completos. Em paper trading (tick a tick), refit completo do HMM
        com n_iter=200 era chamado todas as vezes — o fix cacheia o modelo e
        recalibra apenas a cada N bars.
        """
        self.n_states = n_states
        self.lookback = lookback
        self.refit_interval = max(1, int(refit_interval))
        self._model = None
        self._state_map = {}  # Maps HMM states to semantic labels
        self._state_to_risk: dict = {}
        self._scaler_mean: Optional[np.ndarray] = None
        self._scaler_std: Optional[np.ndarray] = None
        self._last_fit_len: int = 0   # length of close_arr at last full fit
        self._labels = ["low_vol", "normal", "high_vol"]

    def fit_and_predict(self, close_arr: np.ndarray, window: int = 20) -> dict:
        """
        Fit HMM on recent data and predict current regime.

        Returns:
            {
                "regime": "low_vol" | "normal" | "high_vol",
                "regime_id": 0 | 1 | 2,
                "probabilities": [p_low, p_normal, p_high],
                "risk_multiplier": 0.25 | 0.5 | 1.0,
                "fitted": True | False
            }
        """
        default = {
            "regime": "normal", "regime_id": 1,
            "probabilities": [0.0, 1.0, 0.0],
            "risk_multiplier": 1.0, "fitted": False
        }

        if len(close_arr) < max(self.lookback, 50):
            return default

        try:
            from hmmlearn.hmm import GaussianHMM
        except ImportError:
            logger.warning("hmmlearn not installed — using default regime")
            return default

        try:
            # Prepare features: returns + rolling vol
            prices = close_arr[-self.lookback:]
            returns = np.diff(np.log(np.maximum(prices, 1e-10)))

            if len(returns) < 30:
                return default

            # Rolling volatility (20-bar)
            vol = np.array([np.std(returns[max(0, i - window):i])
                           for i in range(1, len(returns) + 1)])

            # Stack features: [returns, vol]
            X = np.column_stack([returns, vol])

            labels = self._labels

            # MED-10 fix: refit only every `refit_interval` new bars. If we have
            # a cached model and the dataset hasn't grown much, reuse fit params.
            need_fit = (
                self._model is None
                or abs(len(close_arr) - self._last_fit_len) >= self.refit_interval
            )

            if need_fit:
                X_mean = X.mean(axis=0)
                X_std = X.std(axis=0)
                X_std[X_std < 1e-10] = 1.0
                X_scaled = (X - X_mean) / X_std

                model = GaussianHMM(
                    n_components=self.n_states,
                    covariance_type="diag",
                    n_iter=200,
                    random_state=42,
                    tol=1e-4,
                )
                model.fit(X_scaled)

                hidden_states = model.predict(X_scaled)

                # Map states to semantic labels by mean volatility
                state_vols = {}
                for s in range(self.n_states):
                    mask = hidden_states == s
                    state_vols[s] = float(np.mean(vol[mask])) if mask.sum() > 0 else 0.0

                sorted_states = sorted(state_vols.keys(), key=lambda s: state_vols[s])
                risk_mults = [1.0, 0.75, 0.25]
                state_to_label = {}
                state_to_risk = {}
                for i, s in enumerate(sorted_states):
                    idx = min(i, len(labels) - 1)
                    state_to_label[s] = labels[idx]
                    state_to_risk[s] = risk_mults[idx]

                # Cache everything for fast path on subsequent ticks
                self._model = model
                self._state_map = state_to_label
                self._state_to_risk = state_to_risk
                self._scaler_mean = X_mean
                self._scaler_std = X_std
                self._last_fit_len = len(close_arr)
            else:
                model = self._model
                state_to_label = self._state_map
                state_to_risk = self._state_to_risk
                X_mean = self._scaler_mean
                X_std = self._scaler_std
                X_scaled = (X - X_mean) / X_std

            # Predict current state probabilities only (no refit)
            state_probs = model.predict_proba(X_scaled[-1:].reshape(1, -1))[0]
            current_state = int(np.argmax(state_probs))

            # Reorder probabilities to [low_vol, normal, high_vol]
            ordered_probs = [0.0] * self.n_states
            for s in range(self.n_states):
                label = state_to_label[s]
                idx = labels.index(label)
                ordered_probs[idx] = float(state_probs[s])

            return {
                "regime": state_to_label[current_state],
                "regime_id": labels.index(state_to_label[current_state]),
                "probabilities": ordered_probs,
                "risk_multiplier": state_to_risk[current_state],
                "fitted": True,
            }
        except Exception as e:
            logger.warning(f"HMM fit failed: {e}")
            return default
