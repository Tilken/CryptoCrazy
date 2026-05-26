"""Handler /portfolio para Telegram bot.

Standalone — quando o bot Felipool for portado pra main, plugar via:

    from utils.telegram_portfolio_handler import handle_portfolio_command, build_portfolio_keyboard
    bot.on_command("portfolio")(handle_portfolio_command)
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from core.portfolio_tracker.aggregator import compute_summary, scan_all_positions
from core.portfolio_tracker.positions_config import get_wallet_address
from core.portfolio_tracker.storage import get_recent_alerts

logger = logging.getLogger(__name__)


def format_portfolio_message(
    summary_dict: dict, positions: list, alerts: list,
) -> str:
    """Constrói mensagem Markdown compacta para Telegram."""
    if not positions:
        return "_Portfolio vazio ou wallet não configurada._"

    s = summary_dict
    icon_total = "📈" if s["total_pnl_usd"] >= 0 else "📉"
    lines = [
        f"{icon_total} *Portfolio* — {s['timestamp'][:10]}",
        f"Capital `${s['capital_invested_usd']:.2f}` → `${s['current_value_usd']:.2f}`",
        f"P&L `${s['total_pnl_usd']:+.2f}` (`{s['total_pnl_pct']:+.2f}%`)",
        f"APR ponderado `{s['net_apr_weighted']*100:.2f}%`",
        f"Status: {s['healthy_count']}✓ {s['warning_count']}⚠️ {s['critical_count']}🚨 {s['unknown_count']}?",
        "",
        "*Posições*:",
    ]
    sorted_pos = sorted(positions, key=lambda p: -(p.current_value_usd if not isinstance(p, dict) else p["current_value_usd"]))
    for p in sorted_pos:
        if isinstance(p, dict):
            label = p["label"]; cur = p["current_value_usd"]; pct = p["unrealized_pnl_pct"]
            apr = p["apy_current"]; status = p["status"]
        else:
            label = p.label; cur = p.current_value_usd; pct = p.unrealized_pnl_pct
            apr = p.apy_current; status = p.status
        s_icon = {"healthy": "✓", "warning": "⚠️", "critical": "🚨", "expired": "⌛", "unknown": "?"}.get(status, "•")
        lines.append(f"{s_icon} `{label[:30]:<30}` `${cur:7.2f}` ({pct:+.2f}%) APR `{apr*100:.2f}%`")

    if alerts:
        recent_critical = [a for a in alerts if a.get("severity") == "critical"][:3]
        if recent_critical:
            lines.append("")
            lines.append("🚨 *Alertas críticos (24h)*:")
            for a in recent_critical:
                lines.append(f"  · {a['message']}")

    return "\n".join(lines)


def build_portfolio_keyboard() -> list:
    """Inline keyboard sugerido: refresh + daily summary toggle + open dashboard."""
    base_url = "http://localhost:3100/portfolio"
    return [
        [
            {"text": "🔄 Refresh", "callback_data": "portfolio:refresh"},
            {"text": "🔔 Alerts on/off", "callback_data": "portfolio:toggle_alerts"},
        ],
        [
            {"text": "📊 Open dashboard", "url": base_url},
        ],
    ]


async def handle_portfolio_command(
    chat_id: Any,
    send_func: Callable[..., Any],
    wallet: Optional[str] = None,
    scan_fn=None,
    alerts_fn=None,
) -> None:
    """Executa /portfolio: scan + format + send com inline keyboard."""
    if wallet is None:
        wallet = get_wallet_address()
    if not wallet:
        await send_func(chat_id, "_Set env `PERSONAL_PORTFOLIO_WALLET` primeiro._", parse_mode="Markdown")
        return

    if scan_fn is None:
        scan_fn = scan_all_positions
    if alerts_fn is None:
        alerts_fn = get_recent_alerts

    try:
        states = await scan_fn(wallet)
        summary = compute_summary(wallet, states)
        alerts = alerts_fn(wallet, hours=24)
        msg = format_portfolio_message(summary.to_dict(), states, alerts)
        await send_func(
            chat_id, msg, parse_mode="Markdown",
            reply_markup={"inline_keyboard": build_portfolio_keyboard()},
        )
    except Exception as e:
        logger.exception("/portfolio handler falhou")
        await send_func(chat_id, f"Erro: {type(e).__name__}: {e}", parse_mode=None)
