"""
src/strategy.py - A Inteligência: Regras por Categoria (Range, Hurst, Rebalanceamento).

STABLE: Range 0.1%, Sem Rebalanceamento.
CORRELATED: Range 0.5%, Sem Rebalanceamento (Long Only).
VOLATILE (Bluechip): Range Dinâmico (5–10%), Filtro Hurst > 0.6, Cooldown 24h.
"""

from dataclasses import dataclass
from typing import Optional

from config import (
    COOLDOWN_HOURS,
    HURST_THRESHOLD_STABLE_CORR,
    HURST_THRESHOLD_VOLATILE,
    RANGE_CORRELATED_PCT,
    RANGE_STABLE_PCT,
    RANGE_VOLATILE_PCT,
    REBALANCE_BUFFER_STABLE_CORR,
    REBALANCE_BUFFER_VOLATILE,
)


# Fee tiers por categoria (decimal: 0.0001 = 0.01%)
FEE_TIER_STABLE = 0.0001      # 0.01%
FEE_TIER_CORRELATED = 0.0005  # 0.05%
FEE_TIER_VOLATILE = 0.003     # 0.30% (BLUECHIP/VOLATILE)


@dataclass
class StrategyConfig:
    """Configuração da estratégia por categoria (range, Hurst, fee tier)."""

    category: str
    range_pct: float
    fee_tier: float
    use_hurst_for_rebalance: bool
    hurst_threshold: float
    rebalance_buffer: float
    cooldown_hours: int

    @property
    def is_stable(self) -> bool:
        return self.category.upper() == "STABLE"

    @property
    def is_correlated(self) -> bool:
        return self.category.upper() == "CORRELATED"

    @property
    def is_volatile(self) -> bool:
        return self.category.upper() in ("BLUECHIP", "VOLATILE")


def get_strategy_config(
    category: str,
    range_pct_override: Optional[float] = None,
) -> StrategyConfig:
    """
    Retorna StrategyConfig para a categoria.
    Se range_pct_override for informado (Parameter Sweep), usa esse range.
    """
    cat = (category or "").upper()
    if cat == "STABLE":
        return StrategyConfig(
            category=cat,
            range_pct=range_pct_override if range_pct_override is not None else RANGE_STABLE_PCT,
            fee_tier=FEE_TIER_STABLE,
            use_hurst_for_rebalance=False,
            hurst_threshold=HURST_THRESHOLD_STABLE_CORR,
            rebalance_buffer=REBALANCE_BUFFER_STABLE_CORR,
            cooldown_hours=COOLDOWN_HOURS,
        )
    if cat == "CORRELATED":
        return StrategyConfig(
            category=cat,
            range_pct=range_pct_override if range_pct_override is not None else RANGE_CORRELATED_PCT,
            fee_tier=FEE_TIER_CORRELATED,
            use_hurst_for_rebalance=False,
            hurst_threshold=HURST_THRESHOLD_STABLE_CORR,
            rebalance_buffer=REBALANCE_BUFFER_STABLE_CORR,
            cooldown_hours=COOLDOWN_HOURS,
        )
    # BLUECHIP / VOLATILE
    return StrategyConfig(
        category=cat,
        range_pct=range_pct_override if range_pct_override is not None else RANGE_VOLATILE_PCT,
        fee_tier=FEE_TIER_VOLATILE,
        use_hurst_for_rebalance=True,
        hurst_threshold=HURST_THRESHOLD_VOLATILE,
        rebalance_buffer=REBALANCE_BUFFER_VOLATILE,
        cooldown_hours=COOLDOWN_HOURS,
    )
