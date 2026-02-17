"""
Fitness Function with Full Validation

Função de fitness que integra validação completa (CPCV + DSR) para o algoritmo genético.
Esta função é mais rigorosa que evaluate_strategy_fitness, usando validação estatística completa.
"""

from typing import Callable, Dict, Any, Optional
import numpy as np

from CryptoQuant.validation import validate_strategy
from CryptoQuant.simulation.backtester import VectorBTBacktester


def evaluate_strategy_fitness_with_validation(
    strategy_func: Callable,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    timestamps: Optional[np.ndarray] = None,
    fees: float = 0.001,
    num_tests: int = 1,
    min_trades_per_week: float = 1.0,
    min_sharpe: float = 0.5,
    min_confidence: float = 0.95,
    apply_physics_filters: bool = True,
    use_full_validation: bool = False
) -> tuple:
    """
    Avalia fitness com validação completa (CPCV + DSR).
    
    Esta função é mais rigorosa que evaluate_strategy_fitness padrão.
    Use esta função para validação final de estratégias elite.
    
    Args:
        strategy_func: Função compilada da estratégia GP
        data: Dicionário com dados de mercado e indicadores
        prices: Array de preços (close)
        timestamps: Array de timestamps (para calcular trades por semana)
        fees: Taxa de comissão
        num_tests: Número total de estratégias testadas (para DSR)
        min_trades_per_week: Mínimo de trades por semana (padrão: 1.0)
        min_sharpe: Sharpe mínimo requerido
        min_confidence: Confiança mínima do DSR (padrão: 95%)
        apply_physics_filters: Se True, aplica filtros de física
        use_full_validation: Se True, usa validação completa (mais lento)
        
    Returns:
        Tupla com fitness (DSR se validação completa, senão Sharpe)
    """
    if use_full_validation:
        # Usa validação completa (CPCV + DSR)
        # NOTA: Isso é mais lento, use apenas para estratégias elite
        validation_results = validate_strategy(
            strategy_func=strategy_func,
            data=data,
            prices=prices,
            timestamps=timestamps,
            fees=fees,
            num_tests=num_tests,
            min_trades_per_week=min_trades_per_week,
            min_sharpe=min_sharpe,
            min_confidence=min_confidence,
            apply_physics_filters=apply_physics_filters
        )
        
        if validation_results['passed']:
            # Retorna DSR como fitness
            dsr = validation_results['dsr_results']['dsr']
            return (dsr,)
        else:
            # Falhou na validação
            return (-100.0,)
    else:
        # Usa validação rápida (backtest simples com filtro de trades por semana)
        from CryptoQuant.simulation.backtester import evaluate_strategy_fitness
        
        return evaluate_strategy_fitness(
            strategy_func=strategy_func,
            data=data,
            prices=prices,
            timestamps=timestamps,
            fees=fees,
            apply_physics_filters=apply_physics_filters,
            min_trades=10,
            min_trades_per_week=min_trades_per_week
        )
