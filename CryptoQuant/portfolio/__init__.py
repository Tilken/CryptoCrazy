"""
Portfolio Module - Otimização de Portfólio (Fase 4)

Implementação de Hierarchical Risk Parity (HRP) e Random Matrix Theory (RMT)
para alocação de capital entre estratégias validadas.
"""

from .hrp import optimize_portfolio_hrp, compute_linkage_matrix, compute_recursive_bisection
from .rmt import (
    clean_correlation_matrix_rmt,
    calculate_correlation_matrix,
    calculate_distance_matrix,
    marchenko_pastur_distribution,
    filter_noise_eigenvalues
)
from .optimizer import optimize_strategies_portfolio, calculate_portfolio_metrics

__all__ = [
    "optimize_portfolio_hrp",
    "compute_linkage_matrix",
    "compute_recursive_bisection",
    "clean_correlation_matrix_rmt",
    "calculate_correlation_matrix",
    "calculate_distance_matrix",
    "marchenko_pastur_distribution",
    "filter_noise_eigenvalues",
    "optimize_strategies_portfolio",
    "calculate_portfolio_metrics",
]
