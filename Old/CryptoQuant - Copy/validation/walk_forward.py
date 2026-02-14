"""
Walk-Forward Matrix - Validação Avançada Multi-Período

Implementa Walk-Forward Matrix conforme usado no StrategyQuant:
- Divide dados em múltiplos períodos sequenciais
- Testa estratégia em cada combinação IS/OOS
- Detecta overfitting através de degradação IS→OOS
- Produz matriz de resultados para análise visual

Referência: 
- Pardo, R. (2008). The Evaluation and Optimization of Trading Strategies
- StrategyQuant Walk-Forward Matrix documentation
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Tuple, Callable, Any, Optional
from dataclasses import dataclass
from datetime import datetime
import logging

from CryptoQuant.simulation.fast_backtester import fast_backtest


@dataclass
class WalkForwardPeriod:
    """Representa um período de Walk-Forward."""
    period_id: int
    is_start: int      # Índice início In-Sample
    is_end: int        # Índice fim In-Sample
    oos_start: int     # Índice início Out-of-Sample
    oos_end: int       # Índice fim Out-of-Sample
    is_sharpe: float   # Sharpe In-Sample
    oos_sharpe: float  # Sharpe Out-of-Sample
    is_return: float   # Retorno In-Sample
    oos_return: float  # Retorno Out-of-Sample
    is_trades: int     # Número de trades In-Sample
    oos_trades: int    # Número de trades Out-of-Sample
    degradation: float # Degradação IS→OOS (OOS/IS ratio)


@dataclass
class WalkForwardResult:
    """Resultado completo do Walk-Forward Matrix."""
    periods: List[WalkForwardPeriod]
    n_periods: int
    
    # Estatísticas agregadas
    avg_is_sharpe: float
    avg_oos_sharpe: float
    std_oos_sharpe: float
    min_oos_sharpe: float
    max_oos_sharpe: float
    
    avg_is_return: float
    avg_oos_return: float
    
    avg_degradation: float      # Média de OOS/IS (ideal ~1.0)
    consistency: float          # % de períodos OOS positivos
    robustness_score: float     # Score composto de robustez
    
    # Diagnóstico de overfitting
    is_overfit: bool
    overfit_score: float        # 0-100, maior = mais overfit
    overfit_reasons: List[str]
    
    # Matriz de resultados (para visualização)
    matrix_sharpe: np.ndarray   # Matrix de Sharpe por período
    matrix_return: np.ndarray   # Matrix de retornos por período
    
    def to_dict(self) -> Dict[str, Any]:
        """Converte para dicionário serializável."""
        return {
            'n_periods': self.n_periods,
            'avg_is_sharpe': self.avg_is_sharpe,
            'avg_oos_sharpe': self.avg_oos_sharpe,
            'std_oos_sharpe': self.std_oos_sharpe,
            'min_oos_sharpe': self.min_oos_sharpe,
            'max_oos_sharpe': self.max_oos_sharpe,
            'avg_is_return': self.avg_is_return,
            'avg_oos_return': self.avg_oos_return,
            'avg_degradation': self.avg_degradation,
            'consistency': self.consistency,
            'robustness_score': self.robustness_score,
            'is_overfit': self.is_overfit,
            'overfit_score': self.overfit_score,
            'overfit_reasons': self.overfit_reasons,
            'periods': [
                {
                    'period_id': p.period_id,
                    'is_sharpe': p.is_sharpe,
                    'oos_sharpe': p.oos_sharpe,
                    'is_return': p.is_return,
                    'oos_return': p.oos_return,
                    'degradation': p.degradation,
                }
                for p in self.periods
            ]
        }


def to_scalar(val):
    """Converte para escalar Python."""
    if val is None:
        return 0.0
    if isinstance(val, (np.ndarray, np.generic)):
        try:
            return float(val.item())
        except (ValueError, AttributeError):
            if val.size == 0:
                return 0.0
            return float(np.nanmean(val))
    if isinstance(val, (list, tuple)):
        if len(val) == 0:
            return 0.0
        return float(val[0]) if not np.isnan(val[0]) else 0.0
    try:
        result = float(val)
        return result if not np.isnan(result) else 0.0
    except (ValueError, TypeError):
        return 0.0


def generate_walk_forward_periods(
    n_samples: int,
    n_periods: int = 10,
    is_ratio: float = 0.7,
    anchored: bool = False
) -> List[Tuple[int, int, int, int]]:
    """
    Gera períodos para Walk-Forward.
    
    Args:
        n_samples: Número total de amostras
        n_periods: Número de períodos de teste
        is_ratio: Proporção In-Sample / Total (0.7 = 70% treino)
        anchored: Se True, IS sempre começa do início (Anchored WF)
        
    Returns:
        Lista de tuplas (is_start, is_end, oos_start, oos_end)
    """
    periods = []
    
    # Tamanho de cada "janela" completa (IS + OOS)
    window_size = n_samples // n_periods
    is_size = int(window_size * is_ratio)
    oos_size = window_size - is_size
    
    if oos_size < 10:
        # Muito poucos dados para OOS, ajusta
        oos_size = 10
        is_size = window_size - oos_size
    
    for i in range(n_periods):
        if anchored:
            # Anchored: IS sempre começa do 0
            is_start = 0
            is_end = (i + 1) * is_size
            oos_start = is_end
            oos_end = min(oos_start + oos_size, n_samples)
        else:
            # Rolling: janela desliza
            is_start = i * oos_size  # Desliza por oos_size a cada período
            is_end = is_start + is_size
            oos_start = is_end
            oos_end = min(oos_start + oos_size, n_samples)
        
        # Verifica se há dados suficientes
        if oos_end <= n_samples and is_end > is_start and oos_end > oos_start:
            periods.append((is_start, is_end, oos_start, oos_end))
    
    return periods


def run_walk_forward_matrix(
    strategy_func: Callable,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    n_periods: int = 10,
    is_ratio: float = 0.7,
    anchored: bool = False,
    fees: float = 0.001,
    min_trades: int = 5,
    logger: Optional[logging.Logger] = None
) -> WalkForwardResult:
    """
    Executa Walk-Forward Matrix completo.
    
    Args:
        strategy_func: Função compilada da estratégia
        data: Dicionário com dados de mercado
        prices: Array de preços
        n_periods: Número de períodos de teste
        is_ratio: Proporção In-Sample
        anchored: Se True, usa Anchored Walk-Forward
        fees: Taxa de transação
        min_trades: Número mínimo de trades para considerar válido
        logger: Logger opcional
        
    Returns:
        WalkForwardResult com análise completa
    """
    if logger is None:
        logger = logging.getLogger(__name__)
    
    n_samples = len(prices)
    periods_config = generate_walk_forward_periods(n_samples, n_periods, is_ratio, anchored)
    
    if len(periods_config) == 0:
        logger.warning("Não foi possível gerar períodos Walk-Forward")
        return _create_empty_result()
    
    periods_results: List[WalkForwardPeriod] = []
    
    for period_idx, (is_start, is_end, oos_start, oos_end) in enumerate(periods_config):
        logger.debug(f"Walk-Forward período {period_idx + 1}: IS[{is_start}:{is_end}], OOS[{oos_start}:{oos_end}]")
        
        # Prepara dados In-Sample
        is_data = {}
        for key, values in data.items():
            is_data[key] = values[is_start:is_end]
        is_prices = prices[is_start:is_end]
        
        # Prepara dados Out-of-Sample
        oos_data = {}
        for key, values in data.items():
            oos_data[key] = values[oos_start:oos_end]
        oos_prices = prices[oos_start:oos_end]
        
        # Avalia In-Sample
        is_metrics = _evaluate_strategy(strategy_func, is_data, is_prices, fees)
        
        # Avalia Out-of-Sample
        oos_metrics = _evaluate_strategy(strategy_func, oos_data, oos_prices, fees)
        
        # Calcula degradação
        is_sharpe = to_scalar(is_metrics.get('sharpe_ratio', 0.0))
        oos_sharpe = to_scalar(oos_metrics.get('oos_sharpe', oos_metrics.get('sharpe_ratio', 0.0)))
        
        if is_sharpe != 0:
            degradation = oos_sharpe / is_sharpe if is_sharpe > 0 else -1.0
        else:
            degradation = 0.0 if oos_sharpe == 0 else float('inf')
        
        period_result = WalkForwardPeriod(
            period_id=period_idx + 1,
            is_start=is_start,
            is_end=is_end,
            oos_start=oos_start,
            oos_end=oos_end,
            is_sharpe=is_sharpe,
            oos_sharpe=oos_sharpe,
            is_return=to_scalar(is_metrics.get('total_return', 0.0)),
            oos_return=to_scalar(oos_metrics.get('total_return', 0.0)),
            is_trades=int(to_scalar(is_metrics.get('num_trades', 0))),
            oos_trades=int(to_scalar(oos_metrics.get('num_trades', 0))),
            degradation=degradation
        )
        
        periods_results.append(period_result)
    
    # Calcula estatísticas agregadas
    return _aggregate_results(periods_results, n_periods, min_trades)


def _evaluate_strategy(
    strategy_func: Callable,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    fees: float = 0.001
) -> Dict[str, Any]:
    """
    Avalia estratégia em um período específico.
    
    Returns:
        Dicionário com métricas
    """
    try:
        # Gera sinais
        entries = strategy_func(data)
        
        if len(entries) != len(prices):
            entries = np.resize(entries, len(prices))
        entries = entries.astype(bool)
        
        # Cria exits (holding adaptativo)
        signal_ratio = np.sum(entries) / len(prices) if len(prices) > 0 else 0
        holding = 5 if signal_ratio > 0.10 else (20 if signal_ratio > 0.02 else 50)
        exits = np.roll(entries, holding)
        exits[:holding] = False
        
        # Backtest usando fast_backtest
        fast_metrics = fast_backtest(prices, entries, exits, fees=fees)
        
        # Converte para dict para compatibilidade
        metrics = {
            'sharpe_ratio': fast_metrics.sharpe_ratio,
            'total_return': fast_metrics.total_return,
            'num_trades': fast_metrics.num_trades,
            'max_drawdown': fast_metrics.max_drawdown,
            'win_rate': fast_metrics.win_rate
        }
        
        return metrics
        
    except Exception as e:
        return {
            'sharpe_ratio': 0.0,
            'total_return': 0.0,
            'num_trades': 0,
            'max_drawdown': 0.0,
            'win_rate': 0.0,
            'error': str(e)
        }


def _aggregate_results(
    periods: List[WalkForwardPeriod],
    n_periods: int,
    min_trades: int = 5
) -> WalkForwardResult:
    """
    Agrega resultados dos períodos e calcula estatísticas.
    """
    if len(periods) == 0:
        return _create_empty_result()
    
    # Filtra períodos válidos (com trades suficientes)
    valid_periods = [p for p in periods if p.oos_trades >= min_trades]
    
    if len(valid_periods) == 0:
        valid_periods = periods  # Usa todos se nenhum atender critério
    
    # Extrai métricas
    is_sharpes = [p.is_sharpe for p in valid_periods]
    oos_sharpes = [p.oos_sharpe for p in valid_periods]
    is_returns = [p.is_return for p in valid_periods]
    oos_returns = [p.oos_return for p in valid_periods]
    degradations = [p.degradation for p in valid_periods if p.degradation != float('inf')]
    
    # Estatísticas
    avg_is_sharpe = float(np.mean(is_sharpes)) if is_sharpes else 0.0
    avg_oos_sharpe = float(np.mean(oos_sharpes)) if oos_sharpes else 0.0
    std_oos_sharpe = float(np.std(oos_sharpes)) if len(oos_sharpes) > 1 else 0.0
    min_oos_sharpe = float(np.min(oos_sharpes)) if oos_sharpes else 0.0
    max_oos_sharpe = float(np.max(oos_sharpes)) if oos_sharpes else 0.0
    
    avg_is_return = float(np.mean(is_returns)) if is_returns else 0.0
    avg_oos_return = float(np.mean(oos_returns)) if oos_returns else 0.0
    
    avg_degradation = float(np.mean(degradations)) if degradations else 0.0
    
    # Consistência: % de períodos OOS com Sharpe positivo
    positive_oos = sum(1 for s in oos_sharpes if s > 0)
    consistency = positive_oos / len(oos_sharpes) if oos_sharpes else 0.0
    
    # Diagnóstico de overfitting
    is_overfit, overfit_score, overfit_reasons = _diagnose_overfitting(
        avg_is_sharpe, avg_oos_sharpe, avg_degradation, consistency, std_oos_sharpe
    )
    
    # Robustness score (0-100)
    robustness_score = _calculate_robustness_score(
        avg_oos_sharpe, consistency, avg_degradation, std_oos_sharpe, min_oos_sharpe
    )
    
    # Matrizes para visualização
    matrix_sharpe = np.array([[p.is_sharpe, p.oos_sharpe] for p in periods])
    matrix_return = np.array([[p.is_return, p.oos_return] for p in periods])
    
    return WalkForwardResult(
        periods=periods,
        n_periods=len(periods),
        avg_is_sharpe=avg_is_sharpe,
        avg_oos_sharpe=avg_oos_sharpe,
        std_oos_sharpe=std_oos_sharpe,
        min_oos_sharpe=min_oos_sharpe,
        max_oos_sharpe=max_oos_sharpe,
        avg_is_return=avg_is_return,
        avg_oos_return=avg_oos_return,
        avg_degradation=avg_degradation,
        consistency=consistency,
        robustness_score=robustness_score,
        is_overfit=is_overfit,
        overfit_score=overfit_score,
        overfit_reasons=overfit_reasons,
        matrix_sharpe=matrix_sharpe,
        matrix_return=matrix_return
    )


def _diagnose_overfitting(
    avg_is_sharpe: float,
    avg_oos_sharpe: float,
    avg_degradation: float,
    consistency: float,
    std_oos_sharpe: float
) -> Tuple[bool, float, List[str]]:
    """
    Diagnostica overfitting baseado em múltiplos indicadores.
    
    Returns:
        (is_overfit, overfit_score 0-100, reasons)
    """
    overfit_score = 0.0
    reasons = []
    
    # 1. Grande diferença IS vs OOS
    if avg_is_sharpe > 0 and avg_oos_sharpe > 0:
        is_oos_ratio = avg_oos_sharpe / avg_is_sharpe
        if is_oos_ratio < 0.5:
            overfit_score += 30
            reasons.append(f"OOS Sharpe é apenas {is_oos_ratio:.1%} do IS Sharpe")
    elif avg_is_sharpe > 0 and avg_oos_sharpe <= 0:
        overfit_score += 40
        reasons.append("OOS Sharpe negativo enquanto IS positivo")
    
    # 2. Baixa consistência
    if consistency < 0.5:
        overfit_score += 20
        reasons.append(f"Apenas {consistency:.1%} dos períodos OOS são positivos")
    elif consistency < 0.7:
        overfit_score += 10
        reasons.append(f"Consistência moderada: {consistency:.1%}")
    
    # 3. Alta variância no OOS
    if avg_oos_sharpe != 0:
        cv = abs(std_oos_sharpe / avg_oos_sharpe) if avg_oos_sharpe != 0 else float('inf')
        if cv > 1.5:
            overfit_score += 15
            reasons.append(f"Alta variabilidade OOS (CV={cv:.2f})")
        elif cv > 1.0:
            overfit_score += 8
            reasons.append(f"Variabilidade moderada OOS (CV={cv:.2f})")
    
    # 4. Degradação excessiva
    if avg_degradation < 0.5 and avg_degradation != 0:
        overfit_score += 15
        reasons.append(f"Degradação severa IS→OOS ({avg_degradation:.1%})")
    elif avg_degradation < 0.7:
        overfit_score += 8
        reasons.append(f"Degradação moderada IS→OOS ({avg_degradation:.1%})")
    
    # Limita a 100
    overfit_score = min(overfit_score, 100.0)
    
    # Determina se é overfit
    is_overfit = overfit_score >= 40 or avg_oos_sharpe < 0
    
    if not reasons:
        reasons.append("Nenhum sinal claro de overfitting detectado")
    
    return is_overfit, overfit_score, reasons


def _calculate_robustness_score(
    avg_oos_sharpe: float,
    consistency: float,
    avg_degradation: float,
    std_oos_sharpe: float,
    min_oos_sharpe: float
) -> float:
    """
    Calcula score de robustez (0-100).
    
    Componentes:
    - OOS Sharpe positivo e significativo
    - Alta consistência (muitos períodos positivos)
    - Baixa degradação IS→OOS
    - Baixa variância
    - Cauda inferior não catastrófica
    """
    score = 0.0
    
    # 1. OOS Sharpe (0-30 pontos)
    if avg_oos_sharpe > 0:
        sharpe_score = min(avg_oos_sharpe * 15, 30)  # Max 30 pts para Sharpe >= 2
        score += sharpe_score
    
    # 2. Consistência (0-25 pontos)
    score += consistency * 25
    
    # 3. Degradação (0-20 pontos)
    # Ideal é degradação ~1.0 (OOS = IS)
    if 0 < avg_degradation <= 1.0:
        deg_score = avg_degradation * 20  # 100% = 20 pts
        score += deg_score
    elif avg_degradation > 1.0:
        score += 20  # OOS melhor que IS (raro, mas bom)
    
    # 4. Estabilidade (0-15 pontos)
    if avg_oos_sharpe != 0 and std_oos_sharpe >= 0:
        cv = abs(std_oos_sharpe / avg_oos_sharpe) if avg_oos_sharpe != 0 else 1.0
        if cv < 0.5:
            score += 15
        elif cv < 1.0:
            score += 10
        elif cv < 1.5:
            score += 5
    
    # 5. Cauda inferior (0-10 pontos)
    if min_oos_sharpe > 0:
        score += 10
    elif min_oos_sharpe > -0.5:
        score += 5
    
    return min(score, 100.0)


def _create_empty_result() -> WalkForwardResult:
    """Cria resultado vazio para casos de erro."""
    return WalkForwardResult(
        periods=[],
        n_periods=0,
        avg_is_sharpe=0.0,
        avg_oos_sharpe=0.0,
        std_oos_sharpe=0.0,
        min_oos_sharpe=0.0,
        max_oos_sharpe=0.0,
        avg_is_return=0.0,
        avg_oos_return=0.0,
        avg_degradation=0.0,
        consistency=0.0,
        robustness_score=0.0,
        is_overfit=True,
        overfit_score=100.0,
        overfit_reasons=["Dados insuficientes para Walk-Forward"],
        matrix_sharpe=np.array([]),
        matrix_return=np.array([])
    )


# ============================================================================
# FUNÇÕES DE CONVENIÊNCIA
# ============================================================================

def quick_walk_forward(
    strategy_func: Callable,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    n_periods: int = 5
) -> Dict[str, Any]:
    """
    Walk-Forward rápido para uso durante mineração.
    
    Args:
        strategy_func: Função da estratégia
        data: Dados de mercado
        prices: Preços
        n_periods: Número de períodos (padrão: 5 para rapidez)
        
    Returns:
        Dicionário com métricas essenciais
    """
    result = run_walk_forward_matrix(
        strategy_func=strategy_func,
        data=data,
        prices=prices,
        n_periods=n_periods,
        is_ratio=0.7,
        anchored=False,
        fees=0.001,
        min_trades=3
    )
    
    return {
        'avg_oos_sharpe': result.avg_oos_sharpe,
        'consistency': result.consistency,
        'robustness_score': result.robustness_score,
        'is_overfit': result.is_overfit,
        'overfit_score': result.overfit_score,
        'n_periods': result.n_periods
    }


def validate_with_walk_forward(
    strategy_func: Callable,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    min_oos_sharpe: float = 0.0,
    min_consistency: float = 0.5,
    max_overfit_score: float = 50.0
) -> Tuple[bool, Dict[str, Any]]:
    """
    Valida estratégia usando Walk-Forward.
    
    Args:
        strategy_func: Função da estratégia
        data: Dados de mercado
        prices: Preços
        min_oos_sharpe: Sharpe OOS mínimo
        min_consistency: Consistência mínima
        max_overfit_score: Score máximo de overfitting
        
    Returns:
        (passed, details)
    """
    result = run_walk_forward_matrix(
        strategy_func=strategy_func,
        data=data,
        prices=prices,
        n_periods=8,
        is_ratio=0.7
    )
    
    passed = (
        result.avg_oos_sharpe >= min_oos_sharpe and
        result.consistency >= min_consistency and
        result.overfit_score <= max_overfit_score
    )
    
    return passed, result.to_dict()
