"""Evolution package — DE optimizer + fitness eval + validation + portfolio.

Subpackages:
- core       : engine, genome, vectorized_engine
- validation : walk_forward, robustness, reality_check
- portfolio  : engine (multi-coin), optimizer (weights)

Top-level modules:
- fitness               : evaluate_genome + Numba trade kernel
- production_pipeline   : orchestrator (evolution -> validation -> portfolio)
"""
from backend.evolution.core.engine import (
    run_evolution,
    get_evolution_status,
    get_best_genomes,
    cancel_evolution,
    list_active_evolutions,
)
from backend.evolution.core.genome import StrategyGenome
