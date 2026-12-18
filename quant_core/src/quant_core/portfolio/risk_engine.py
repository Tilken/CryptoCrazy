"""Portfolio-Level Deterministic Risk Engine with High-Water Mark Drawdown & Optional ContextOverlay.

Fixes two critical flaws from Econofisica's legacy RiskManager:
1. Drawdown is measured strictly against **High-Water Mark (peak equity)**,
   not ``capital_initial``.
2. Enforces **portfolio-level** gross/net/per-symbol exposure limits and
   integrates the optional ``ContextOverlay`` (strictly veto/reduction [0, 1]).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping

from ..domain.strategy import ContextAdjustment, ContextOverlay, NoOpContextOverlay


class RiskTier(str, Enum):
    NORMAL = "NORMAL"
    REDUCE_50 = "REDUCE_50"
    HALT_NEW = "HALT_NEW"
    KILL_SWITCH = "KILL_SWITCH"


@dataclass(frozen=True)
class PortfolioRiskLimits:
    max_daily_dd_pct: float = 4.0
    tier1_hwm_dd_pct: float = 10.0
    tier2_hwm_dd_pct: float = 14.0
    kill_hwm_dd_pct: float = 18.0
    max_gross_exposure: float = 2.0
    max_net_exposure: float = 1.0
    max_single_symbol_weight: float = 0.35


@dataclass(frozen=True)
class PortfolioRiskDecision:
    tier: RiskTier
    hwm_dd_pct: float
    daily_dd_pct: float
    risk_scale: float
    context_scale: float
    adjusted_weights: dict[str, float]
    must_close_all: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)


class PortfolioRiskEngine:
    """100% deterministic portfolio-level risk controller."""

    def __init__(
        self,
        limits: PortfolioRiskLimits | None = None,
        *,
        context_overlay: ContextOverlay | None = None,
    ) -> None:
        self.limits = limits or PortfolioRiskLimits()
        self.context_overlay: ContextOverlay = context_overlay or NoOpContextOverlay()

    def evaluate(
        self,
        *,
        current_equity: float,
        peak_equity: float,
        day_start_equity: float,
        proposed_weights: Mapping[str, float],
        as_of_utc: dt.datetime | None = None,
    ) -> PortfolioRiskDecision:
        now = as_of_utc or dt.datetime.now(dt.timezone.utc)
        eff_peak = max(float(peak_equity), float(current_equity), 1e-12)
        hwm_dd = max(0.0, (eff_peak - float(current_equity)) / eff_peak * 100.0)

        day_basis = max(float(day_start_equity), 1e-12)
        daily_dd = max(0.0, (day_basis - float(current_equity)) / day_basis * 100.0)

        reasons: list[str] = []
        if current_equity <= 0.0 or hwm_dd >= self.limits.kill_hwm_dd_pct:
            tier = RiskTier.KILL_SWITCH
            scale = 0.0
            must_close = True
            reasons.append(f"HWM DD {hwm_dd:.2f}% >= kill threshold {self.limits.kill_hwm_dd_pct:.1f}%")
        elif hwm_dd >= self.limits.tier2_hwm_dd_pct or daily_dd >= self.limits.max_daily_dd_pct * 1.5:
            tier = RiskTier.HALT_NEW
            scale = 0.0
            must_close = False
            reasons.append(f"HWM DD {hwm_dd:.2f}% / Daily DD {daily_dd:.2f}% triggered HALT_NEW")
        elif hwm_dd >= self.limits.tier1_hwm_dd_pct or daily_dd >= self.limits.max_daily_dd_pct:
            tier = RiskTier.REDUCE_50
            scale = 0.5
            must_close = False
            reasons.append(f"HWM DD {hwm_dd:.2f}% / Daily DD {daily_dd:.2f}% triggered REDUCE_50")
        else:
            tier = RiskTier.NORMAL
            scale = 1.0
            must_close = False

        # Apply optional future ContextOverlay (strictly [0, 1] veto/reduction; fails safe to 1.0)
        try:
            ctx: ContextAdjustment = self.context_overlay.evaluate(now)
        except Exception:
            ctx = ContextAdjustment(exposure_multiplier=1.0, reason="context_overlay_error_failsafe")

        ctx_weights = ctx.apply(proposed_weights, now_utc=now)
        scaled = {k: float(v) * scale for k, v in ctx_weights.items()}

        # Enforce per-symbol concentration cap
        cap_s = self.limits.max_single_symbol_weight
        capped = {
            k: float(max(-cap_s, min(cap_s, v)))
            for k, v in scaled.items()
        }

        # Enforce portfolio gross exposure cap
        gross = sum(abs(v) for v in capped.values())
        if gross > self.limits.max_gross_exposure and gross > 1e-12:
            g_mult = self.limits.max_gross_exposure / gross
            capped = {k: v * g_mult for k, v in capped.items()}
            reasons.append(f"gross exposure {gross:.2f}x capped to {self.limits.max_gross_exposure:.2f}x")

        # Enforce portfolio net directional exposure cap
        net = sum(capped.values())
        if abs(net) > self.limits.max_net_exposure and abs(net) > 1e-12:
            n_mult = self.limits.max_net_exposure / abs(net)
            capped = {k: v * n_mult for k, v in capped.items()}
            reasons.append(f"net exposure {net:+.2f}x capped to ±{self.limits.max_net_exposure:.2f}x")

        return PortfolioRiskDecision(
            tier=tier,
            hwm_dd_pct=hwm_dd,
            daily_dd_pct=daily_dd,
            risk_scale=scale,
            context_scale=ctx.exposure_multiplier if not ctx.is_expired(now) else 1.0,
            adjusted_weights=capped,
            must_close_all=must_close,
            reasons=tuple(reasons),
        )
