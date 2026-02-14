"""
Evolution Module - Sistema Completo de Evolução Genética

Sistema completo para evolução genética com separação in-sample/out-of-sample,
múltiplas gerações, filtros e simulação de Monte Carlo.
"""

from .evolver import GeneticEvolver, EvolutionConfig
from .monte_carlo import MonteCarloSimulator
from .filters import FilterChain, FilterResult, FilterType

__all__ = [
    "GeneticEvolver",
    "EvolutionConfig",
    "MonteCarloSimulator",
    "FilterChain",
    "FilterResult",
    "FilterType",
]
