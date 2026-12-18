"""Deterministic strategy contracts and optional future ContextOverlay (veto/scaling only).

Architectural invariant:
* Signal generation, risk sizing, and execution MUST be 100% deterministic with
  ZERO LLM calls on the critical path.
* The optional ``ContextOverlay`` interface is restricted by construction to
  ``exposure_multiplier in [0.0, 1.0]`` and symbol vetoes — it can NEVER
  increase exposure, invert signals, or create orders from scratch.
"""

from __future__ import annotations

import abc
import datetime as dt
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Protocol, Sequence

import pandas as pd


class StrategyKind(str, Enum):
    DIRECTIONAL = "directional"
    CROSS_SECTIONAL = "cross_sectional"
    CARRY = "carry"


@dataclass(frozen=True)
class StrategyMeta:
    """Explicit economic/statistical hypothesis metadata required for every strategy."""

    name: str
    family: str
    kind: StrategyKind
    hypothesis: str
    free_params: tuple[str, ...]
    target_regimes: tuple[str, ...] = ("bull", "bear", "sideways")
    version: str = "1.0.0"


class Strategy(Protocol):
    """Protocol for deterministic strategies (hand-written or AI-generated)."""

    meta: StrategyMeta

    def param_space(self) -> Mapping[str, Sequence[Any]]:
        """Enumerable bounded parameter grid for WFA/stability checks."""
        ...

    def generate_signals(
        self,
        data: pd.DataFrame | Mapping[str, pd.DataFrame],
        params: Mapping[str, Any],
    ) -> pd.Series | Mapping[str, pd.Series]:
        """Return causal target positions in [-1.0, +1.0] indexed by UTC timestamp."""
        ...


@dataclass(frozen=True)
class ContextAdjustment:
    """Output of an optional future context filter (strictly veto or exposure reduction)."""

    exposure_multiplier: float = 1.0
    vetoed_symbols: frozenset[str] = field(default_factory=frozenset)
    reason: str = "normal"
    expires_at_utc: dt.datetime | None = None

    def __post_init__(self) -> None:
        val = float(self.exposure_multiplier)
        if not (0.0 <= val <= 1.0):
            raise ValueError(
                f"ContextAdjustment.exposure_multiplier must be in [0.0, 1.0], got {val}. "
                "Context filters may only veto or reduce exposure, never amplify or reverse."
            )

    def is_expired(self, now_utc: dt.datetime | None = None) -> bool:
        if self.expires_at_utc is None:
            return False
        now = now_utc or dt.datetime.now(dt.timezone.utc)
        return now >= self.expires_at_utc

    def apply(self, target_weights: Mapping[str, float], now_utc: dt.datetime | None = None) -> dict[str, float]:
        """Apply reduction/veto to deterministic target weights without ever creating orders."""
        if self.is_expired(now_utc):
            return {k: float(v) for k, v in target_weights.items()}
        out: dict[str, float] = {}
        for sym, w in target_weights.items():
            if sym.upper() in self.vetoed_symbols:
                out[sym] = 0.0
            else:
                out[sym] = float(w) * float(self.exposure_multiplier)
        return out


class ContextOverlay(abc.ABC):
    """Optional future hook for extreme-event risk reduction (NEVER generates orders)."""

    @abc.abstractmethod
    def evaluate(self, as_of_utc: dt.datetime) -> ContextAdjustment:
        """Return current veto/scaling overlay. Must fail safe to deterministic rules."""


class NoOpContextOverlay(ContextOverlay):
    """Default Phase 1 overlay: 100% pass-through, zero external calls."""

    def evaluate(self, as_of_utc: dt.datetime) -> ContextAdjustment:
        return ContextAdjustment(exposure_multiplier=1.0, reason="noop_phase1")
