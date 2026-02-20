"""
Estratégia: Preço Justo por Filtro de Kalman

Lógica:
  - Estima o "preço justo" usando filtro de Kalman 1D
  - Compra quando preço de mercado < preço_justo - k * sigma
  - Vende quando preço de mercado > preço_justo + k * sigma
  - Hold quando preço está dentro da banda de confiança
"""
import numpy as np
import pandas as pd
from .base import BaseStrategy, Signal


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

        # Roda o filtro de Kalman em toda a série
        fair_prices, covariances = self.kalman_filter(prices, Q, R)

        # Sigma como raiz da covariância do erro (medida de incerteza)
        sigmas = np.sqrt(covariances)

        current_price = prices[-1]
        fair_price = fair_prices[-1]
        sigma = sigmas[-1]

        upper_band = fair_price + k * sigma
        lower_band = fair_price - k * sigma

        deviation = (current_price - fair_price) / (sigma + 1e-10)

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
        """Retorna as séries para visualização no gráfico."""
        prices = df["close"].values.astype(float)
        Q = self.params["process_noise"]
        R = self.params["measurement_noise"]
        k = self.params["k_threshold"]

        fair_prices, covariances = self.kalman_filter(prices, Q, R)
        sigmas = np.sqrt(covariances)

        return {
            "fair_price": fair_prices.tolist(),
            "upper_band": (fair_prices + k * sigmas).tolist(),
            "lower_band": (fair_prices - k * sigmas).tolist(),
        }
