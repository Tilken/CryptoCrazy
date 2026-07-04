"""Background scheduler: snapshot hourly + diff alerts + daily 8am summary.

asyncio-based — sem dependência de apscheduler. Start via FastAPI lifespan
event; tarefa cancelada no shutdown.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone, timedelta
from typing import Any, Callable, Optional

from core.portfolio_tracker.aggregator import scan_all_positions, compute_summary
from core.portfolio_tracker.alerts import compute_alerts, format_alert_message_telegram
from core.portfolio_tracker.positions_config import get_wallet_address
from core.portfolio_tracker.storage import (
    save_snapshot, save_alert, get_latest_per_position,
    get_conn, init_schema, has_recent_alert, purge_old_snapshots,
)

logger = logging.getLogger(__name__)


SNAPSHOT_INTERVAL_S = int(os.getenv("PORTFOLIO_SNAPSHOT_INTERVAL_S", "3600"))  # 1h default
DAILY_SUMMARY_HOUR_UTC = int(os.getenv("PORTFOLIO_DAILY_HOUR_UTC", "11"))  # 8h Brasilia = 11h UTC
RETENTION_DAYS = int(os.getenv("PORTFOLIO_RETENTION_DAYS", "400"))  # cobre curva 365d
ALERT_DEDUP_HOURS = int(os.getenv("PORTFOLIO_ALERT_DEDUP_HOURS", "24"))


async def _get_24h_ago_snapshot(wallet: str) -> dict[str, dict]:
    """Procura snapshots cuja idade é ~24h (±2h) para detecção de capital drop."""
    init_schema()
    cutoff_old = (datetime.now(timezone.utc) - timedelta(hours=26)).isoformat()
    cutoff_new = (datetime.now(timezone.utc) - timedelta(hours=22)).isoformat()
    with get_conn() as c:
        cur = c.execute(
            "SELECT s.* FROM snapshots s WHERE s.wallet = ? "
            "AND s.timestamp BETWEEN ? AND ? "
            "AND s.id = (SELECT MAX(id) FROM snapshots "
            "            WHERE position_id = s.position_id AND wallet = s.wallet "
            "            AND timestamp BETWEEN ? AND ?)",
            (wallet, cutoff_old, cutoff_new, cutoff_old, cutoff_new),
        )
        return {row["position_id"]: dict(row) for row in cur.fetchall()}


async def run_snapshot_cycle(
    wallet: str,
    send_alert_fn: Optional[Callable[..., Any]] = None,
) -> dict:
    """Executa um ciclo: scan + persist + compute alerts + send notifications.

    Returns: {n_positions, n_alerts, summary}.
    """
    prev_by_id = get_latest_per_position(wallet)
    prev_24h = await _get_24h_ago_snapshot(wallet)

    states = await scan_all_positions(wallet)
    save_snapshot(wallet, states)
    summary = compute_summary(wallet, states)

    alerts = compute_alerts(wallet, states, prev_by_id, prev_24h)
    # Dedup: mesmo (position, kind) não re-dispara dentro da janela —
    # sem isso, out_of_range/capital_drop spammaria a cada ciclo horário.
    fresh_alerts = [
        a for a in alerts
        if not has_recent_alert(a.wallet, a.position_id, a.kind, hours=ALERT_DEDUP_HOURS)
    ]
    for a in fresh_alerts:
        save_alert(a.wallet, a.position_id, a.kind, a.severity, a.message, a.details)

    if fresh_alerts and send_alert_fn:
        try:
            msg = format_alert_message_telegram(fresh_alerts)
            await send_alert_fn(msg, parse_mode="Markdown")
        except Exception as e:
            logger.warning(f"send_alert falhou: {e}")

    try:
        purge_old_snapshots(retention_days=RETENTION_DAYS)
    except Exception as e:
        logger.warning(f"purge falhou (não-fatal): {e}")

    logger.info(
        f"snapshot cycle wallet={wallet[:10]}... positions={len(states)} "
        f"alerts={len(fresh_alerts)} (deduped {len(alerts) - len(fresh_alerts)})"
    )
    return {"n_positions": len(states), "n_alerts": len(fresh_alerts),
            "summary": summary.to_dict()}


async def run_daily_summary(
    wallet: str,
    send_fn: Optional[Callable[..., Any]] = None,
) -> str:
    """Estado completo formatado para envio diário."""
    states = await scan_all_positions(wallet)
    summary = compute_summary(wallet, states)
    lines = [
        f"*Portfolio diário* — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"Capital: `${summary.capital_invested_usd:.2f}` → `${summary.current_value_usd:.2f}`",
        f"P&L: `${summary.total_pnl_usd:+.2f}` (`{summary.total_pnl_pct:+.2f}%`)",
        f"APR ponderado: `{summary.net_apr_weighted*100:.2f}%`",
        f"Positions: {summary.position_count} ({summary.healthy_count} ✓ / {summary.warning_count} ⚠️ / {summary.critical_count} 🚨 / {summary.unknown_count} ?)",
        "",
        "*Por posição*:",
    ]
    for s in sorted(states, key=lambda x: -x.current_value_usd):
        pnl_icon = "+" if s.unrealized_pnl_usd >= 0 else ""
        lines.append(
            f"• `{s.label[:30]:<30}` ${s.current_value_usd:7.2f} "
            f"({pnl_icon}{s.unrealized_pnl_pct:.1f}%) APR `{s.apy_current*100:.2f}%` [{s.status}]"
        )
    msg = "\n".join(lines)
    if send_fn:
        try:
            await send_fn(msg, parse_mode="Markdown")
        except Exception as e:
            logger.warning(f"daily summary send falhou: {e}")
    return msg


# ----------------------------------------------------------------------
# Background loop
# ----------------------------------------------------------------------

class PortfolioScheduler:
    def __init__(self, send_alert_fn: Optional[Callable[..., Any]] = None):
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self._send_alert = send_alert_fn

    async def _loop(self):
        last_daily_date = None
        while not self._stop.is_set():
            wallet = get_wallet_address()
            if wallet:
                try:
                    await run_snapshot_cycle(wallet, send_alert_fn=self._send_alert)
                except Exception as e:
                    logger.exception(f"snapshot cycle erro: {e}")

                # daily summary check
                now = datetime.now(timezone.utc)
                if now.hour == DAILY_SUMMARY_HOUR_UTC and last_daily_date != now.date():
                    try:
                        await run_daily_summary(wallet, send_fn=self._send_alert)
                        last_daily_date = now.date()
                    except Exception as e:
                        logger.warning(f"daily summary erro: {e}")
            else:
                logger.debug("PERSONAL_PORTFOLIO_WALLET não configurado, skip cycle")

            try:
                await asyncio.wait_for(self._stop.wait(), timeout=SNAPSHOT_INTERVAL_S)
            except asyncio.TimeoutError:
                pass

    def start(self):
        if self._task is None or self._task.done():
            self._stop.clear()
            self._task = asyncio.create_task(self._loop())
            logger.info(f"PortfolioScheduler iniciado (interval={SNAPSHOT_INTERVAL_S}s)")

    async def stop(self):
        if self._task and not self._task.done():
            self._stop.set()
            try:
                await asyncio.wait_for(self._task, timeout=5)
            except asyncio.TimeoutError:
                self._task.cancel()
        logger.info("PortfolioScheduler parado")
