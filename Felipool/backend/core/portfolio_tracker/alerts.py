"""Detecta diffs entre snapshot prev e current e dispara alerts.

Regras:
- APY drop > 30 % em qualquer position → WARNING.
- Capital drop > 5 % em 24 h → CRITICAL ("kill" no spec).
- Posição "sumiu" (saldo zero inesperado, prev > 0 → curr == 0) → CRITICAL.
- Status flip HEALTHY→CRITICAL → CRITICAL.
- Out-of-range (Gamma) → WARNING.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

from core.portfolio_tracker.base import PositionState, PositionStatus

logger = logging.getLogger(__name__)


@dataclass
class Alert:
    wallet: str
    position_id: str
    kind: str         # "apy_drop" | "capital_drop_24h" | "position_disappeared" | "status_flip"
    severity: str     # "warning" | "critical"
    message: str
    details: dict


def compute_alerts(
    wallet: str,
    current: list[PositionState],
    prev_by_id: dict[str, dict],   # output de storage.get_latest_per_position
    prev_24h_by_id: Optional[dict[str, dict]] = None,
) -> list[Alert]:
    """Compara `current` vs `prev_by_id` (snapshot anterior — qualquer)
    e contra `prev_24h_by_id` (snapshot ~24h atrás, opcional)."""
    out: list[Alert] = []
    prev_24h_by_id = prev_24h_by_id or {}

    for s in current:
        prev = prev_by_id.get(s.position_id)
        prev_24h = prev_24h_by_id.get(s.position_id)

        # ── APY drop ──
        if prev and float(prev.get("apy_current") or 0) > 0:
            old_apy = float(prev["apy_current"])
            new_apy = s.apy_current
            if old_apy > 0:
                drop_pct = (old_apy - new_apy) / old_apy * 100
                if drop_pct >= 30:
                    out.append(Alert(
                        wallet=wallet, position_id=s.position_id,
                        kind="apy_drop", severity="warning",
                        message=f"APY caiu {drop_pct:.1f}% em {s.label}: "
                                f"{old_apy*100:.2f}% → {new_apy*100:.2f}%",
                        details={"old_apy": old_apy, "new_apy": new_apy, "drop_pct": drop_pct},
                    ))

        # ── Capital drop 24h ──
        if prev_24h:
            old_value = float(prev_24h.get("current_value_usd") or 0)
            if old_value > 0:
                drop_pct = (old_value - s.current_value_usd) / old_value * 100
                if drop_pct >= 5:
                    out.append(Alert(
                        wallet=wallet, position_id=s.position_id,
                        kind="capital_drop_24h", severity="critical",
                        message=f"Capital caiu {drop_pct:.2f}% em 24h: "
                                f"${old_value:.2f} → ${s.current_value_usd:.2f} ({s.label})",
                        details={"old_value": old_value, "new_value": s.current_value_usd,
                                 "drop_pct": drop_pct},
                    ))

        # ── Posição desapareceu ──
        if prev:
            old_value = float(prev.get("current_value_usd") or 0)
            if old_value > 1.0 and s.current_value_usd < 0.01 and s.status != PositionStatus.EXPIRED.value:
                out.append(Alert(
                    wallet=wallet, position_id=s.position_id,
                    kind="position_disappeared", severity="critical",
                    message=f"Posição sumiu inesperadamente em {s.label}: "
                            f"${old_value:.2f} → $0",
                    details={"old_value": old_value},
                ))

        # ── Status flip pra critical ──
        if prev:
            old_status = (prev.get("status") or "").lower()
            if old_status in (PositionStatus.HEALTHY.value, PositionStatus.WARNING.value) \
               and s.status == PositionStatus.CRITICAL.value:
                out.append(Alert(
                    wallet=wallet, position_id=s.position_id,
                    kind="status_flip", severity="critical",
                    message=f"Status flipou pra CRITICAL em {s.label} "
                            f"(P&L {s.unrealized_pnl_pct:.2f}%)",
                    details={"prev_status": old_status, "new_status": s.status,
                             "pnl_pct": s.unrealized_pnl_pct},
                ))

    return out


def format_alert_message_telegram(alerts: list[Alert]) -> str:
    if not alerts:
        return ""
    icon = {"critical": "🚨", "warning": "⚠️"}
    lines = ["*Alertas portfolio*\n"]
    for a in alerts[:10]:
        i = icon.get(a.severity, "•")
        lines.append(f"{i} *{a.kind}* — {a.message}")
    if len(alerts) > 10:
        lines.append(f"\n_({len(alerts) - 10} alertas adicionais omitidos)_")
    return "\n".join(lines)
