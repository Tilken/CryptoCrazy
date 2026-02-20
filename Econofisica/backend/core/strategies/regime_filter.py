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
import numpy as np
import pandas as pd
from .base import BaseStrategy, Signal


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
        hurst_window = self.params["hurst_window"]
        if not self.validate_df(df, hurst_window + 20):
            return Signal(action="hold", reason="Dados insuficientes para cálculo de Hurst")

        prices = df["close"].values.astype(float)
        returns = np.diff(np.log(prices + 1e-10))

        # Calcula Hurst e Entropia no ponto atual
        current_H = self.hurst_exponent(prices[-hurst_window:])
        current_entropy = self.shannon_entropy(returns[-self.params["entropy_window"]:])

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

                confidence = 0.7 * (current_H - self.params["hurst_trend_threshold"]) / 0.4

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
                fast = self.params["trend_fast_ma"]
                slow = self.params["trend_slow_ma"]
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
            lookback = self.params["meanrev_lookback"]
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

            confidence = min(1.0, (self.params["hurst_meanrev_threshold"] - current_H) / 0.4)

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
