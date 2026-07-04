"""Simulador LP + hedge — engine reutilizável validada (2026-07-04).

Posicionamento do produto: calculadora/simulador. NÃO recomenda, NÃO toca
capital. Entrega números honestos (negativos inclusive) e o usuário decide.
"""
from core.simulator.engine import CostParams, run_lp_hedge, run_carry
from core.simulator.scenarios import scenario_table

__all__ = ["CostParams", "run_lp_hedge", "run_carry", "scenario_table"]
