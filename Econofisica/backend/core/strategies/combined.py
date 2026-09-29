"""
Estratégia Combinada: Filtro de Regime + Preço Justo (Kalman)

Lógica:
  - Usa o regime (Hurst + Entropia) como filtro de contexto
  - Em regime MEAN_REVERTING: usa Kalman Fair Price para operar reversões
  - Em regime TRENDING: usa cruzamento de MAs para seguir tendência
  - Em regime RANDOM: fica de fora
"""
from typing import Optional

import pandas as pd
from .base import BaseStrategy, Signal
from .kalman_fair import KalmanFairStrategy
from .regime_filter import RegimeFilterStrategy


class CombinedStrategy(BaseStrategy):
    """
    Estratégia combinada: Regime Filter + Kalman Fair Price.
    """

    DEFAULT_PARAMS = {
        # Parâmetros do Regime Filter
        "hurst_window": 100,
        "entropy_window": 50,
        "hurst_trend_threshold": 0.60,
        "hurst_meanrev_threshold": 0.40,
        "entropy_threshold": 0.80,
        "trend_fast_ma": 10,
        "trend_slow_ma": 30,
        # Parâmetros do Kalman
        "process_noise": 1e-3,
        "measurement_noise": 0.1,
        "k_threshold": 1.5,
        "warmup": 50,
    }

    def __init__(self, params: dict = None):
        super().__init__(params)
        # Instancia sub-estratégias com os mesmos params
        self._regime = RegimeFilterStrategy(self.params)
        self._kalman = KalmanFairStrategy(self.params)

    def compute(self, df: pd.DataFrame, macro_df: Optional[pd.DataFrame] = None) -> Signal:
        # 1. Classifica o regime no timeframe operacional
        regime_signal = self._regime.compute(df)
        regime = regime_signal.indicators.get("regime", "random")

        final_signal = Signal(action="hold", reason="[Combined] Sem sinal")

        if regime == "random":
            final_signal = Signal(
                action="hold",
                confidence=0.0,
                reason=f"[Combined] Regime aleatório — sem operação",
                indicators=regime_signal.indicators,
            )
        elif regime == "trending":
            # Em tendência: usa sinal de MA do regime filter
            regime_signal.reason = f"[Combined] {regime_signal.reason}"
            final_signal = regime_signal
        elif regime == "mean_reverting":
            # Em reversão: usa Kalman Fair Price para precisão
            kalman_signal = self._kalman.compute(df)
            merged_indicators = {**regime_signal.indicators, **kalman_signal.indicators}

            if kalman_signal.action == "hold":
                final_signal = Signal(
                    action="hold",
                    reason=f"[Combined] Regime reversivo mas Kalman sem sinal: {kalman_signal.reason}",
                    indicators=merged_indicators,
                )
            else:
                # Ambos concordam — sinal mais forte
                confidence = (regime_signal.confidence + kalman_signal.confidence) / 2.0
                final_signal = Signal(
                    action=kalman_signal.action,
                    confidence=confidence,
                    reason=f"[Combined] Regime reversivo + Kalman: {kalman_signal.reason}",
                    indicators=merged_indicators,
                )

        # 2. Aplica filtro Multi-Timeframe (se macro_df disponível)
        return self.apply_mtf_filter(final_signal, macro_df)
