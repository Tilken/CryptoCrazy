"""Anti-overfitting validation engine — the core of quant_core."""

from .carry_simulator import CarrySimulationResult, simulate_carry
from .causality import CausalityReport, CausalityViolation, check_signal_causality
from .cpcv import CPCVConfig, CPCVResult, run_cpcv
from .monte_carlo import MonteCarloResult, run_monte_carlo
from .pbo import PBOResult, align_return_series, compute_pbo
from .pipeline import ValidationPolicy, ValidationReport, validate_strategy
from .regimes import RegimeMetrics, classify_regimes, compute_regime_breakdown
from .simulator import (
    SimulationResult,
    TradeRecord,
    align_funding_to_bars,
    apply_rebalance_band,
    simulate_cross_sectional,
    simulate_directional,
)
from .stability import CostStressResult, ParameterStabilityResult, check_cost_stress, check_parameter_stability
from .stats import (
    BootstrapResult,
    TrialCounter,
    deflated_sharpe,
    expected_max_sharpe_annualized,
    expected_max_sharpe_h0,
    min_sharpe_to_pass,
    stationary_block_bootstrap,
)
from .walk_forward import WalkForwardConfig, WalkForwardFoldResult, WalkForwardResult, run_walk_forward

__all__ = [
    "CausalityReport",
    "CausalityViolation",
    "check_signal_causality",
    "RegimeMetrics",
    "classify_regimes",
    "compute_regime_breakdown",
    "SimulationResult",
    "align_funding_to_bars",
    "apply_rebalance_band",
    "simulate_directional",
    "simulate_cross_sectional",
    "CarrySimulationResult",
    "simulate_carry",
    "TrialCounter",
    "BootstrapResult",
    "expected_max_sharpe_h0",
    "expected_max_sharpe_annualized",
    "deflated_sharpe",
    "min_sharpe_to_pass",
    "stationary_block_bootstrap",
    "PBOResult",
    "align_return_series",
    "compute_pbo",
    "WalkForwardConfig",
    "WalkForwardFoldResult",
    "WalkForwardResult",
    "run_walk_forward",
    "CPCVConfig",
    "CPCVResult",
    "run_cpcv",
    "ParameterStabilityResult",
    "CostStressResult",
    "check_parameter_stability",
    "check_cost_stress",
    "ValidationPolicy",
    "ValidationReport",
    "validate_strategy",
]
