"""
Estratégia: Preço Justo por Filtro de Kalman

Lógica:
  - Estima o "preço justo" usando filtro de Kalman 1D
  - Compra quando preço de mercado < preço_justo - k * sigma
  - Vende quando preço de mercado > preço_justo + k * sigma
  - Hold quando preço está dentro da banda de confiança

CRIT-10 fix (2026-04-16):
  Sigma is now computed as the rolling standard deviation of prices over
  the last 20 candles, matching the formula used in the evolution engine
  (`backend/evolution/fitness.py`) and in the runtime feature builder
  (`backend/core/robot_runner._compute_physics_features`). The previous
  implementation used `sqrt(P[-1])` (Kalman state covariance), which is
  orders of magnitude smaller than realized price volatility — meaning
  evolved genomes (calibrated against rolling-std deviations) would never
  produce the same signal characteristics in production.
"""
import numpy as np
import pandas as pd
from .base import BaseStrategy, Signal


# Window for the rolling-std sigma. Matches the 20-bar window used in
# fitness.py (`np.std(prices[max(0, i-20):i+1])`) and robot_runner
# (`np.std(close_arr[-20:])`).
_SIGMA_WINDOW = 20


def _rolling_std_sigma(prices: np.ndarray, window: int = _SIGMA_WINDOW) -> float:
    """Single-point sigma: std of the last `window` prices, floored to 1e-10."""
    if len(prices) == 0:
        return 1e-10
    sub = prices[-window:] if len(prices) >= window else prices
    return max(float(np.std(sub)), 1e-10)


class KalmanFairStrategy(BaseStrategy):
    """
    Estratégia de reversão à média via Filtro de Kalman.

    Parâmetros:
        process_noise (Q): Variância do ruído do processo (ajusta velocidade de adaptação)
        measurement_noise (R): Variância do ruído da medição
        k_threshold: Multiplicador do desvio padrão para gerar sinal
        warmup: Número mínimo de candles antes de operar
    """

    DEFAULT_PARAMS = {
        "process_noise": 1e-3,
        "measurement_noise": 0.1,
        "k_threshold": 1.5,
        "warmup": 50,
    }

    def compute(self, df: pd.DataFrame) -> Signal:
        if not self.validate_df(df, self.params["warmup"]):
            return Signal(action="hold", reason="Dados insuficientes para Kalman")

        prices = df["close"].values.astype(float)
        Q = self.params["process_noise"]
        R = self.params["measurement_noise"]
        k = self.params["k_threshold"]

        # Roda o filtro de Kalman para estimar o preço justo
        fair_prices, _ = self.kalman_filter(prices, Q, R)

        current_price = prices[-1]
        fair_price = fair_prices[-1]

        # CRIT-10: sigma = rolling std of recent prices (NOT sqrt(P) which is
        # the Kalman state covariance, several orders of magnitude smaller).
        sigma = _rolling_std_sigma(prices)

        upper_band = fair_price + k * sigma
        lower_band = fair_price - k * sigma

        deviation = (current_price - fair_price) / sigma  # in std units; |dev| > k → signal

        indicators = {
            "fair_price": round(float(fair_price), 4),
            "current_price": round(float(current_price), 4),
            "sigma": round(float(sigma), 6),
            "upper_band": round(float(upper_band), 4),
            "lower_band": round(float(lower_band), 4),
            "deviation_sigma": round(float(deviation), 3),
        }

        if current_price < lower_band:
            confidence = min(1.0, abs(deviation) / (k * 2))
            return Signal(
                action="buy",
                confidence=confidence,
                reason=f"Preço {deviation:.2f}σ abaixo do preço justo ({fair_price:.2f})",
                indicators=indicators,
            )
        elif current_price > upper_band:
            confidence = min(1.0, abs(deviation) / (k * 2))
            return Signal(
                action="sell",
                confidence=confidence,
                reason=f"Preço {deviation:.2f}σ acima do preço justo ({fair_price:.2f})",
                indicators=indicators,
            )
        else:
            return Signal(
                action="hold",
                confidence=0.0,
                reason=f"Preço dentro da banda ({lower_band:.2f} – {upper_band:.2f})",
                indicators=indicators,
            )

    def get_series(self, df: pd.DataFrame) -> dict:
        """Retorna as séries para visualização no gráfico.

        CRIT-10: bands now use rolling std (same as `compute()`), so the chart
        matches what the strategy is actually using to generate signals.
        """
        prices = df["close"].values.astype(float)
        Q = self.params["process_noise"]
        R = self.params["measurement_noise"]
        k = self.params["k_threshold"]

        fair_prices, _ = self.kalman_filter(prices, Q, R)

        # Rolling std for each point (same window as compute())
        n = len(prices)
        sigmas = np.empty(n)
        for i in range(n):
            start = max(0, i - _SIGMA_WINDOW + 1)
            sub = prices[start:i + 1]
            sigmas[i] = max(float(np.std(sub)), 1e-10)

        return {
            "fair_price": fair_prices.tolist(),
            "upper_band": (fair_prices + k * sigmas).tolist(),
            "lower_band": (fair_prices - k * sigmas).tolist(),
        }
