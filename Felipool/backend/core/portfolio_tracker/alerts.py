"""Detecta diffs entre snapshot prev e current e dispara alerts.

Regras:
- APY drop >= 30% em qualquer position (APY live, não fallback) → WARNING.
- Capital drop >= 5% em 24h → CRITICAL.
- Posição "sumiu" (prev > $1 → curr < $0.01, não expirada) → CRITICAL.
- Status flip HEALTHY/WARNING → CRITICAL → CRITICAL.
- Out-of-range (Gamma LP) → WARNING.
- Maturity Pendle: < 14 dias → WARNING; < 3 dias → CRITICAL.

Posições untracked (status UNKNOWN / falha de leitura) NUNCA geram alerta
de capital — "API caiu" não pode virar "perdi dinheiro". A exceção é um
alerta informativo `read_failure` quando uma posição que TINHA leitura
passa a falhar.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Optional

from core.portfolio_tracker.base import PositionState, PositionStatus, is_untracked

logger = logging.getLogger(__name__)

MATURITY_WARNING_DAYS = 14
MATURITY_CRITICAL_DAYS = 3


@dataclass
class Alert:
    wallet: str
    position_id: str
    kind: str         # apy_drop | capital_drop_24h | position_disappeared | status_flip | out_of_range | maturity_near | read_failure
    severity: str     # "warning" | "critical"
    message: str
    details: dict


def _row_is_untracked(row: Optional[dict]) -> bool:
    """Linha de snapshot do SQLite sem leitura confiável."""
    if not row:
        return True
    if (row.get("status") or "").lower() == PositionStatus.UNKNOWN.value:
        return True
    try:
        raw = json.loads(row.get("raw_json") or "{}")
        return bool((raw.get("raw_data") or {}).get("untracked"))
    except Exception:
        return False


def _row_apy_source(row: dict) -> str:
    try:
        raw = json.loads(row.get("raw_json") or "{}")
        return (raw.get("raw_data") or {}).get("apy_source") or "live"
    except Exception:
        return "live"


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
        cur_untracked = is_untracked(s)

        # ── Leitura falhou numa posição que tinha leitura ──
        if cur_untracked:
            if prev and not _row_is_untracked(prev):
                out.append(Alert(
                    wallet=wallet, position_id=s.position_id,
                    kind="read_failure", severity="warning",
                    message=f"Sem leitura em {s.label}: "
                            f"{s.raw_data.get('reason', 'motivo desconhecido')} "
                            f"(último valor conhecido ${float(prev.get('current_value_usd') or 0):.2f})",
                    details={"reason": s.raw_data.get("reason"),
                             "last_known_value": prev.get("current_value_usd")},
                ))
            # Sem leitura → nenhuma regra de capital/APY se aplica
            continue

        # ── APY drop (só quando ambos os lados são leituras live) ──
        if prev and not _row_is_untracked(prev) and _row_apy_source(prev) == "live" \
           and s.raw_data.get("apy_source", "live") == "live" and s.apy_current > 0:
            old_apy = float(prev.get("apy_current") or 0)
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
        if prev_24h and not _row_is_untracked(prev_24h):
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
        if prev and not _row_is_untracked(prev):
            old_value = float(prev.get("current_value_usd") or 0)
            if old_value > 1.0 and s.current_value_usd < 0.01 \
               and s.status != PositionStatus.EXPIRED.value:
                out.append(Alert(
                    wallet=wallet, position_id=s.position_id,
                    kind="position_disappeared", severity="critical",
                    message=f"Posição sumiu inesperadamente em {s.label}: "
                            f"${old_value:.2f} → $0",
                    details={"old_value": old_value},
                ))

        # ── Status flip pra critical ──
        if prev and not _row_is_untracked(prev):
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

        # ── LP fora do range (Gamma) ──
        if s.raw_data.get("in_range") is False:
            out.append(Alert(
                wallet=wallet, position_id=s.position_id,
                kind="out_of_range", severity="warning",
                message=f"LP fora do range em {s.label}: preço "
                        f"${s.raw_data.get('current_price', 0):,.0f} fora de "
                        f"[${s.raw_data.get('base_lower_price', 0):,.0f} — "
                        f"${s.raw_data.get('base_upper_price', 0):,.0f}] — rebalancear",
                details={"current_price": s.raw_data.get("current_price"),
                         "base_lower_price": s.raw_data.get("base_lower_price"),
                         "base_upper_price": s.raw_data.get("base_upper_price")},
            ))

        # ── Maturity Pendle próxima ──
        days = s.raw_data.get("days_to_maturity")
        if days is not None and days >= 0:
            if days <= MATURITY_CRITICAL_DAYS:
                out.append(Alert(
                    wallet=wallet, position_id=s.position_id,
                    kind="maturity_near", severity="critical",
                    message=f"Maturity em {days:.0f} dia(s) em {s.label} — "
                            f"planejar resgate/rolagem AGORA",
                    details={"days_to_maturity": days,
                             "maturity_iso": s.raw_data.get("maturity_iso")},
                ))
            elif days <= MATURITY_WARNING_DAYS:
                out.append(Alert(
                    wallet=wallet, position_id=s.position_id,
                    kind="maturity_near", severity="warning",
                    message=f"Maturity em {days:.0f} dias em {s.label} — "
                            f"planejar resgate/rolagem",
                    details={"days_to_maturity": days,
                             "maturity_iso": s.raw_data.get("maturity_iso")},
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
