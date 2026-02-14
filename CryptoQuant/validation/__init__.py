"""
Validation Module - Validação Estatística Avançada (Fase 3)

Implementação de:
- Combinatorial Purged Cross-Validation (CPCV)
- Deflated Sharpe Ratio (DSR)
- Walk-Forward Matrix (WF)

Versão 2.0: Inclui Walk-Forward Matrix para detecção robusta de overfitting.
"""

from .cpcv import run_cpcv_validation, generate_cpcv_splits
from .dsr import calculate_dsr, calculate_dsr_from_returns, validate_strategy_with_dsr
from .validator import validate_strategy
from .walk_forward import (
    run_walk_forward_matrix,
    generate_walk_forward_periods,
    quick_walk_forward,
    validate_with_walk_forward,
    WalkForwardResult,
    WalkForwardPeriod,
)
from .post_mining_validator import PostMiningValidator, ValidationResult
from .stress_testing import StressTester, StressScenario

__all__ = [
    # CPCV
    "run_cpcv_validation",
    "generate_cpcv_splits",
    # DSR
    "calculate_dsr",
    "calculate_dsr_from_returns",
    "validate_strategy_with_dsr",
    # Validator
    "validate_strategy",
    # Walk-Forward Matrix
    "run_walk_forward_matrix",
    "generate_walk_forward_periods",
    "quick_walk_forward",
    "validate_with_walk_forward",
    "WalkForwardResult",
    "WalkForwardPeriod",
    # Post-Mining Validator
    "PostMiningValidator",
    "ValidationResult",
    # Stress Testing
    "StressTester",
    "StressScenario",
]
