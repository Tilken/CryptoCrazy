"""
Simulation Module - Backtesting Vetorizado (Fase 2)

Módulo para backtesting rápido usando VectorBT e integração com estratégias genéticas.
"""

from .backtester import (
    TransactionCostModel,
    VectorBTBacktester,
    evaluate_strategy_fitness,
)
from .fitness_with_validation import evaluate_strategy_fitness_with_validation
from .fast_backtester import fast_backtest, fast_evaluate_fitness, FastMetrics

__all__ = [
    "TransactionCostModel",
    "VectorBTBacktester",
    "evaluate_strategy_fitness",
    "evaluate_strategy_fitness_with_validation",
    "fast_backtest",
    "fast_evaluate_fitness",
    "FastMetrics",
]
