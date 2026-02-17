"""
Simulation Module - Backtesting Vetorizado (Fase 2)

Módulo para backtesting rápido usando VectorBT e integração com estratégias genéticas.
"""

from .backtester import (
    TransactionCostModel,
    VectorBTBacktester,
    evaluate_strategy_fitness,
)
from .fast_backtester import fast_backtest, fast_evaluate_fitness, FastMetrics

__all__ = [
    "TransactionCostModel",
    "VectorBTBacktester",
    "evaluate_strategy_fitness",
    "fast_backtest",
    "fast_evaluate_fitness",
    "FastMetrics",
]
