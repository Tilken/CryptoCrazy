"""
Genome Module - Programação Genética (Fase 2)

Módulo para evolução de estratégias usando DEAP (Strongly Typed Genetic Programming).

Versão 2.0: Inclui indicadores técnicos completos como building blocks.
"""

from .toolbox import create_toolbox, create_primitive_set
from .compiler import compile_to_numba, compile_to_lambda, validate_tree
from .primitives import get_primitive_set
from .terminals import get_terminal_set
from .indicators import (
    # Médias Móveis
    sma, ema, wma, dema, tema,
    # Momentum
    rsi, stochastic_k, stochastic_d, cci, williams_r, roc, momentum,
    # Tendência
    macd_line, macd_signal, macd_histogram, adx, aroon_up, aroon_down, aroon_oscillator,
    # Volatilidade
    atr, bollinger_upper, bollinger_lower, bollinger_width, bollinger_pctb,
    keltner_upper, keltner_lower,
    # Volume
    obv, mfi, vwap, ad_line,
    # Price Action
    highest_high, lowest_low, is_higher_high, is_lower_low,
    is_bullish_candle, is_bearish_candle, is_doji, is_hammer,
    # Série Temporal
    shift, diff, pct_change,
    # Dicionário
    get_indicator_functions,
)

__all__ = [
    # Toolbox
    "create_toolbox",
    "create_primitive_set",
    "compile_to_numba",
    "compile_to_lambda",
    "validate_tree",
    "get_primitive_set",
    "get_terminal_set",
    # Indicadores - Médias Móveis
    "sma", "ema", "wma", "dema", "tema",
    # Indicadores - Momentum
    "rsi", "stochastic_k", "stochastic_d", "cci", "williams_r", "roc", "momentum",
    # Indicadores - Tendência
    "macd_line", "macd_signal", "macd_histogram", "adx", 
    "aroon_up", "aroon_down", "aroon_oscillator",
    # Indicadores - Volatilidade
    "atr", "bollinger_upper", "bollinger_lower", "bollinger_width", "bollinger_pctb",
    "keltner_upper", "keltner_lower",
    # Indicadores - Volume
    "obv", "mfi", "vwap", "ad_line",
    # Indicadores - Price Action
    "highest_high", "lowest_low", "is_higher_high", "is_lower_low",
    "is_bullish_candle", "is_bearish_candle", "is_doji", "is_hammer",
    # Indicadores - Série Temporal
    "shift", "diff", "pct_change",
    # Dicionário
    "get_indicator_functions",
]
