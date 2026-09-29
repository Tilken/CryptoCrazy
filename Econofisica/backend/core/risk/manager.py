"""
Gerenciador de Risco.

Verifica limites de risco por robô antes de executar trades:
  - Drawdown diário máximo
  - Drawdown máximo total
  - Tamanho máximo de posição
  - Circuit Breaker multi-tier (NORMAL → TIER_1 → TIER_2 → TIER_3)
"""
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class CircuitBreakerTier(str, Enum):
    """Tier do circuit breaker — severidade crescente."""
    NORMAL = "NORMAL"
    TIER_1 = "TIER_1"   # Posição reduzida (50%)
    TIER_2 = "TIER_2"   # Novas posições bloqueadas
    TIER_3 = "TIER_3"   # Emergência — fecha tudo


@dataclass
class CircuitBreakerResult:
    """Resultado da avaliação do circuit breaker."""
    tier: CircuitBreakerTier
    position_scale: float       # Multiplicador de position sizing (1.0, 0.5, 0.0)
    can_open_new: bool          # Pode abrir novas posições?
    must_close_all: bool        # Deve fechar tudo imediatamente?
    reason: str                 # Explicação legível


class RiskManager:
    """
    Valida condições de risco antes de autorizar uma operação.

    CRIT-06+07 fix (2026-04-16):
      - Daily drawdown is now computed against `capital_day_start` (capital at the
        beginning of the trading day), not `capital_initial`. This avoids the
        risk window from drifting as the strategy compounds gains/losses.
      - Circuit breaker thresholds are derived from constructor parameters
        (`max_daily_drawdown_pct`, `max_drawdown_pct`) instead of hardcoded
        magic numbers (5/10/12/15). Defaults preserved.
    """

    def __init__(
        self,
        max_daily_drawdown_pct: float = 5.0,
        max_drawdown_pct: float = 15.0,
        max_position_pct: float = 100.0,
        # CRIT-07 — explicit tier thresholds, derived from max_* by default.
        # Pass explicit values to override; pass None to use derived defaults.
        tier1_daily_pct: Optional[float] = None,
        tier1_total_pct: Optional[float] = None,
        tier2_daily_pct: Optional[float] = None,
        tier2_total_pct: Optional[float] = None,
        tier3_total_pct: Optional[float] = None,
    ):
        self.max_daily_drawdown_pct = max_daily_drawdown_pct
        self.max_drawdown_pct = max_drawdown_pct
        self.max_position_pct = max_position_pct

        # Derived defaults preserve the legacy hardcoded values when constructor
        # is called with the default 5%/15% (5,10,10,12,15 — same as old code).
        self.tier1_daily_pct = (
            tier1_daily_pct if tier1_daily_pct is not None
            else max_daily_drawdown_pct
        )
        self.tier1_total_pct = (
            tier1_total_pct if tier1_total_pct is not None
            else max_drawdown_pct * (2.0 / 3.0)        # 10% if max=15
        )
        self.tier2_daily_pct = (
            tier2_daily_pct if tier2_daily_pct is not None
            else max_daily_drawdown_pct * 2.0           # 10% if max=5
        )
        self.tier2_total_pct = (
            tier2_total_pct if tier2_total_pct is not None
            else max_drawdown_pct * 0.8                 # 12% if max=15
        )
        self.tier3_total_pct = (
            tier3_total_pct if tier3_total_pct is not None
            else max_drawdown_pct                       # 15% if max=15
        )

    def can_open_position(
        self,
        capital_initial: float,
        capital_current: float,
        daily_pnl: float,
        position_size_pct: float = 100.0,
        capital_day_start: Optional[float] = None,
    ) -> tuple[bool, str]:
        """
        Verifica se é seguro abrir nova posição.

        Args:
            capital_initial: Capital do início da estratégia (para DD total)
            capital_current: Equity atual
            daily_pnl: P&L acumulado hoje (negativo = perda)
            position_size_pct: Tamanho proposto da posição (% do capital)
            capital_day_start: CRIT-06 — capital do início do dia. Se None,
                cai para `capital_initial` (legacy behavior). Para
                comportamento correto em produção, sempre passe o valor real.

        Returns:
            (autorizado: bool, motivo: str)
        """
        if capital_current <= 0:
            return False, "Capital zerado — robô suspenso"

        if capital_initial <= 0:
            return False, "Capital inicial inválido"

        # CRIT-06: daily basis = capital at start of day (not capital_initial)
        daily_basis = capital_day_start if capital_day_start is not None else capital_initial
        if daily_basis <= 0:
            daily_basis = capital_initial

        # Drawdown total (clamped to >= 0; profit yields dd=0, not negative)
        total_dd_pct = max(0.0, (capital_initial - capital_current) / capital_initial * 100)
        if total_dd_pct >= self.max_drawdown_pct:
            return False, (
                f"Drawdown total {total_dd_pct:.1f}% excede limite {self.max_drawdown_pct:.1f}%"
            )

        # Drawdown diário (relativo ao capital do início do dia)
        daily_dd_pct = (abs(daily_pnl) / daily_basis) * 100
        if daily_pnl < 0 and daily_dd_pct >= self.max_daily_drawdown_pct:
            return False, (
                f"Drawdown diário {daily_dd_pct:.1f}% excede limite {self.max_daily_drawdown_pct:.1f}%"
            )

        # Tamanho da posição
        if position_size_pct > self.max_position_pct:
            return False, (
                f"Tamanho de posição {position_size_pct:.1f}% excede limite {self.max_position_pct:.1f}%"
            )

        return True, "OK"

    def evaluate_circuit_breaker(
        self,
        capital_initial: float,
        capital_current: float,
        daily_pnl: float,
        capital_day_start: Optional[float] = None,
    ) -> CircuitBreakerResult:
        """
        Avalia o tier do circuit breaker baseado em drawdown diário e total.

        Tiers (severidade crescente, agora derivados do construtor):
          NORMAL:  daily DD < tier1_daily   AND total DD < tier1_total
          TIER_1:  daily DD >= tier1_daily  OR  total DD >= tier1_total
          TIER_2:  daily DD >= tier2_daily  OR  total DD >= tier2_total
          TIER_3:  total DD >= tier3_total  (KILL SWITCH)

        Default (max_daily=5%, max_total=15%):
          - tier1: 5% daily / 10% total
          - tier2: 10% daily / 12% total
          - tier3: 15% total

        Args:
            capital_initial: Capital do início da estratégia
            capital_current: Equity atual
            daily_pnl: P&L acumulado hoje
            capital_day_start: CRIT-06 — capital do início do dia.

        Returns:
            CircuitBreakerResult com tier, escala, permissões e motivo.
        """
        if capital_initial <= 0:
            return CircuitBreakerResult(
                tier=CircuitBreakerTier.TIER_3,
                position_scale=0.0,
                can_open_new=False,
                must_close_all=True,
                reason="Capital inicial invalido",
            )

        # CRIT-06: daily basis
        daily_basis = capital_day_start if capital_day_start is not None else capital_initial
        if daily_basis <= 0:
            daily_basis = capital_initial

        # Drawdown total (clamped >= 0)
        total_dd_pct = max(0.0, (capital_initial - capital_current) / capital_initial * 100)

        # Drawdown diario (so conta se negativo)
        daily_dd_pct = (abs(daily_pnl) / daily_basis * 100) if daily_pnl < 0 else 0.0

        # TIER 3: total DD >= tier3_total → KILL SWITCH
        if total_dd_pct >= self.tier3_total_pct:
            return CircuitBreakerResult(
                tier=CircuitBreakerTier.TIER_3,
                position_scale=0.0,
                can_open_new=False,
                must_close_all=True,
                reason=f"KILL SWITCH: DD total {total_dd_pct:.1f}% >= {self.tier3_total_pct:.1f}%",
            )

        # TIER 2: daily DD >= tier2_daily OR total DD >= tier2_total
        if daily_dd_pct >= self.tier2_daily_pct or total_dd_pct >= self.tier2_total_pct:
            reasons = []
            if daily_dd_pct >= self.tier2_daily_pct:
                reasons.append(f"DD diario {daily_dd_pct:.1f}% >= {self.tier2_daily_pct:.1f}%")
            if total_dd_pct >= self.tier2_total_pct:
                reasons.append(f"DD total {total_dd_pct:.1f}% >= {self.tier2_total_pct:.1f}%")
            return CircuitBreakerResult(
                tier=CircuitBreakerTier.TIER_2,
                position_scale=0.0,
                can_open_new=False,
                must_close_all=False,
                reason="PAUSA: " + " | ".join(reasons),
            )

        # TIER 1: daily DD >= tier1_daily OR total DD >= tier1_total
        if daily_dd_pct >= self.tier1_daily_pct or total_dd_pct >= self.tier1_total_pct:
            reasons = []
            if daily_dd_pct >= self.tier1_daily_pct:
                reasons.append(f"DD diario {daily_dd_pct:.1f}% >= {self.tier1_daily_pct:.1f}%")
            if total_dd_pct >= self.tier1_total_pct:
                reasons.append(f"DD total {total_dd_pct:.1f}% >= {self.tier1_total_pct:.1f}%")
            return CircuitBreakerResult(
                tier=CircuitBreakerTier.TIER_1,
                position_scale=0.5,
                can_open_new=True,
                must_close_all=False,
                reason="REDUCAO 50%: " + " | ".join(reasons),
            )

        # NORMAL
        return CircuitBreakerResult(
            tier=CircuitBreakerTier.NORMAL,
            position_scale=1.0,
            can_open_new=True,
            must_close_all=False,
            reason="OK",
        )

    def compute_position_size(
        self,
        capital: float,
        position_size: float,
        position_size_type: str,
        max_risk_pct: float = 100.0,
    ) -> float:
        """
        Calcula o tamanho real da posição respeitando os limites de risco.

        Returns:
            Valor em USDT a alocar na posição
        """
        if position_size_type == "percent":
            usdt_amount = capital * (position_size / 100.0)
        else:
            usdt_amount = position_size

        # Aplica limite máximo
        max_allowed = capital * (max_risk_pct / 100.0)
        return min(usdt_amount, max_allowed, capital)
