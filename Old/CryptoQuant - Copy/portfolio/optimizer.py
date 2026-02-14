"""
Portfolio Optimizer - Integração HRP + RMT

Módulo principal que integra Hierarchical Risk Parity (HRP) com Random Matrix Theory (RMT)
para otimização de portfólio de estratégias validadas.
"""

import numpy as np
from typing import List, Dict, Any, Optional, Tuple
import warnings

from .hrp import optimize_portfolio_hrp
from .rmt import clean_correlation_matrix_rmt, calculate_distance_matrix


def optimize_strategies_portfolio(
    strategy_returns: List[np.ndarray],
    strategy_names: Optional[List[str]] = None,
    use_rmt: bool = True,
    rmt_confidence: float = 0.95,
    min_weight: float = 0.0,
    max_weight: float = 1.0,
    target_volatility: Optional[float] = None
) -> Dict[str, Any]:
    """
    Otimiza portfólio de estratégias usando HRP + RMT.
    
    Args:
        strategy_returns: Lista de arrays de retornos, um por estratégia
        strategy_names: Nomes das estratégias (opcional)
        use_rmt: Se True, usa RMT para limpar correlações
        rmt_confidence: Nível de confiança para RMT
        min_weight: Peso mínimo por estratégia (padrão: 0.0)
        max_weight: Peso máximo por estratégia (padrão: 1.0)
        target_volatility: Volatilidade alvo (se None, usa HRP padrão)
        
    Returns:
        Dicionário com pesos, estatísticas e informações de otimização
    """
    n_strategies = len(strategy_returns)
    
    if n_strategies == 0:
        raise ValueError("Deve haver pelo menos 1 estratégia")
    
    if strategy_names is None:
        strategy_names = [f"Strategy_{i+1}" for i in range(n_strategies)]
    
    # Alinha retornos (encontra período comum)
    min_length = min(len(ret) for ret in strategy_returns)
    if min_length < 2:
        raise ValueError("Cada estratégia deve ter pelo menos 2 períodos de retorno")
    
    # Trunca todos para o mesmo tamanho (últimos min_length períodos)
    aligned_returns = np.array([ret[-min_length:] for ret in strategy_returns])
    
    # Executa otimização HRP
    result = optimize_portfolio_hrp(
        returns=aligned_returns,
        use_rmt=use_rmt,
        rmt_confidence=rmt_confidence,
        linkage_method='ward'
    )
    
    weights = result['weights']
    
    # Aplica limites de peso
    weights = np.clip(weights, min_weight, max_weight)
    
    # Normaliza novamente após clipping
    total_weight = np.sum(weights)
    if total_weight > 0:
        weights = weights / total_weight
    else:
        # Se todos foram cortados, distribui igualmente
        weights = np.ones(n_strategies) / n_strategies
    
    # Ajusta para volatilidade alvo se solicitado
    if target_volatility is not None and target_volatility > 0:
        current_vol = result['stats']['portfolio_std']
        if current_vol > 0:
            # Ajusta pesos para atingir volatilidade alvo
            # Usa leverage: w_adj = w * (target_vol / current_vol)
            leverage = target_volatility / current_vol
            weights = weights * leverage
            
            # Re-normaliza se necessário (se leverage > 1, pode exceder 100%)
            if np.sum(weights) > 1.0:
                weights = weights / np.sum(weights)
    
    # Calcula estatísticas finais
    portfolio_return = weights @ np.mean(aligned_returns, axis=1)
    portfolio_std = np.sqrt(weights @ result['covariance'] @ weights)
    sharpe_ratio = portfolio_return / portfolio_std if portfolio_std > 0 else 0.0
    
    # Calcula contribuição de risco de cada estratégia
    # Contribuição marginal de risco: w_i * (C @ w)_i
    marginal_risk = result['covariance'] @ weights
    risk_contribution = weights * marginal_risk
    
    # Usa valor absoluto para evitar contribuições negativas (devido a correlações negativas)
    # E normaliza para percentual
    abs_risk_contrib = np.abs(risk_contribution)
    risk_contribution_pct = abs_risk_contrib / np.sum(abs_risk_contrib) if np.sum(abs_risk_contrib) > 0 else np.ones(n_strategies) / n_strategies
    
    # Prepara resultado
    strategy_allocations = {
        name: {
            'weight': float(weight),
            'risk_contribution': float(risk_contrib),
            'risk_contribution_pct': float(risk_contrib_pct * 100)
        }
        for name, weight, risk_contrib, risk_contrib_pct in zip(
            strategy_names, weights, risk_contribution, risk_contribution_pct
        )
    }
    
    final_stats = {
        **result['stats'],
        'portfolio_return': float(portfolio_return),
        'portfolio_std': float(portfolio_std),
        'sharpe_ratio': float(sharpe_ratio),
        'target_volatility': target_volatility,
        'n_strategies': n_strategies,
        'min_weight': min_weight,
        'max_weight': max_weight
    }
    
    return {
        'weights': weights,
        'strategy_allocations': strategy_allocations,
        'covariance': result['covariance'],
        'correlation': result['correlation'],
        'distance': result['distance'],
        'linkage_matrix': result['linkage_matrix'],
        'stats': final_stats,
        'rmt_used': use_rmt
    }


def calculate_portfolio_metrics(
    weights: np.ndarray,
    returns: np.ndarray,
    covariance: np.ndarray
) -> Dict[str, float]:
    """
    Calcula métricas do portfólio.
    
    Args:
        weights: Pesos do portfólio
        returns: Retornos dos ativos (n_assets, n_periods)
        covariance: Matriz de covariância
        
    Returns:
        Dicionário com métricas
    """
    portfolio_returns = weights @ returns
    portfolio_mean = np.mean(portfolio_returns)
    portfolio_std = np.std(portfolio_returns)
    portfolio_variance = weights @ covariance @ weights
    
    sharpe_ratio = portfolio_mean / portfolio_std if portfolio_std > 0 else 0.0
    
    # Drawdown máximo
    cumulative = np.cumprod(1 + portfolio_returns)
    running_max = np.maximum.accumulate(cumulative)
    drawdown = (cumulative - running_max) / running_max
    max_drawdown = np.min(drawdown) if len(drawdown) > 0 else 0.0
    
    # Win rate
    win_rate = np.sum(portfolio_returns > 0) / len(portfolio_returns) if len(portfolio_returns) > 0 else 0.0
    
    return {
        'mean_return': float(portfolio_mean),
        'std_return': float(portfolio_std),
        'variance': float(portfolio_variance),
        'sharpe_ratio': float(sharpe_ratio),
        'max_drawdown': float(max_drawdown),
        'win_rate': float(win_rate),
        'total_return': float(np.prod(1 + portfolio_returns) - 1) if len(portfolio_returns) > 0 else 0.0
    }
