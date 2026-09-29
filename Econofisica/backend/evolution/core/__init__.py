"""Core evolution primitives: optimization engine + 41-param genome.

Submodules:
- engine          : scipy DE optimizer + per-task cache + fitness sharing
- genome          : StrategyGenome dataclass + bounds + simplification presets
- vectorized_engine: turbo (vectorized batch eval) variant for population-level scoring
"""
