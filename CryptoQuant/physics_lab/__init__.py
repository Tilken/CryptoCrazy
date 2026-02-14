"""
Physics Lab Module

Laboratório de Econofísica: implementações de entropia, fractais e análise de regime de mercado.
"""

from .entropy import (
    calculate_shannon_entropy,
    detect_low_entropy_regime,
    calculate_rolling_entropy_polars
)
from .fractal import (
    calculate_hurst_exponent,
    calculate_rolling_hurst,
    classify_market_regime,
    is_strategy_compatible
)
from .regime_detection import RegimeDetector, RegimeFilter, infer_strategy_type

__all__ = [
    "calculate_shannon_entropy",
    "detect_low_entropy_regime",
    "calculate_rolling_entropy_polars",
    "calculate_hurst_exponent",
    "calculate_rolling_hurst",
    "classify_market_regime",
    "is_strategy_compatible",
    "RegimeDetector",
    "RegimeFilter",
    "infer_strategy_type",
]
