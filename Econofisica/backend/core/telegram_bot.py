"""
Telegram bot — long-polling listener para comandos interativos.

Histórico: `alerts.py` já enviava notificações via Bot API HTTP. Este módulo
adiciona o caminho INVERSO: ler `/comando` do usuário e responder.

Comandos suportados:
  /status — resumo do portfólio (bots ativos, equity, P&L, DD agregado, kill-switch).
  /help — lista comandos.

Whitelist: só responde para `settings.telegram_chat_id`. Mensagens de outros
chats são silenciosamente ignoradas (e logadas em WARN).

Lifecycle: `start_polling()` é chamado no lifespan do FastAPI. Se não houver
token configurado, é um no-op (não bloqueia o startup).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx
from sqlalchemy import select

from backend.config.settings import settings

logger = logging.getLogger(__name__)

_POLL_TIMEOUT_S = 30      # long-polling timeout
_HTTP_TIMEOUT_S = 35      # httpx timeout (poll + folga)
_RETRY_SLEEP_S = 5        # após erro de rede, aguarda antes de reconectar

_polling_task: Optional[asyncio.Task] = None
_last_update_id: int = 0  # offset incremental do long-polling


# ── Formatação ────────────────────────────────────────────────────────────────


def _escape_md(s: str) -> str:
    """Escape Markdown V1 chars problemáticos em nomes/valores."""
    if s is None:
        return ""
    return str(s).replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")


def _fmt_pct(v: Optional[float]) -> str:
    if v is None:
        return "—"
    return f"{v:+.2f}%"


def _fmt_usd(v: Optional[float]) -> str:
    if v is None:
        return "—"
    return f"${v:,.2f}"


async def build_status_message() -> str:
    """Lê DB + runner state e devolve string Markdown pronta pra Telegram.

    Usa repositório direto (AsyncSessionLocal) — sem HTTP, sem JWT.
    """
    from backend.database.db import AsyncSessionLocal
    from backend.database.models import RobotModel
    from backend.core import robot_runner

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(RobotModel).order_by(RobotModel.created_at.desc()))
        robots = result.scalars().all()

    if not robots:
        return "Nenhum robô cadastrado."

    active_robots = [r for r in robots if r.status == "active"]
    n_running_in_runner = len([
        rid for rid, e in robot_runner._running_robots.items()
        if not e["task"].done()
    ])
    agg_peak = robot_runner._agg_equity_peak
    agg_peak_set = robot_runner._agg_equity_peak_set
    kill_armed = (
        agg_peak is not None
        and n_running_in_runner > 0
        and agg_peak_set is not None
        and len(agg_peak_set) > 0
    )

    # Sumário do portfólio
    total_initial = 0.0
    total_equity = 0.0
    total_unrealized = 0.0
    lines = []
    for r in robots:
        stats = robot_runner.get_robot_stats(r.id) if r.status == "active" else None
        equity = stats.get("capital_current") if stats else r.capital_current
        unrl = stats.get("unrealized_pnl") if stats else 0.0
        win_rate = stats.get("win_rate") if stats else None
        n_trades = stats.get("total_trades") if stats else None
        dd = stats.get("max_drawdown_pct") if stats else None
        total_initial += r.capital_initial
        if equity is not None:
            total_equity += equity
        if unrl is not None:
            total_unrealized += unrl

        pnl_abs = (equity or 0) - r.capital_initial if equity is not None else 0.0
        pnl_pct = (pnl_abs / r.capital_initial * 100.0) if r.capital_initial else 0.0
        status_emoji = "🟢" if r.status == "active" else ("⚪" if r.status == "stopped" else "🟡")

        line = (
            f"{status_emoji} *{_escape_md(r.name)}* `{_escape_md(r.symbol)}`\n"
            f"   eq {_fmt_usd(equity)} · P&L {_fmt_usd(pnl_abs)} ({_fmt_pct(pnl_pct)})"
        )
        extras = []
        if unrl is not None and abs(unrl) > 0.01:
            extras.append(f"unrl {_fmt_usd(unrl)}")
        if n_trades:
            wr = f" wr {win_rate:.0f}%" if win_rate else ""
            extras.append(f"{n_trades}t{wr}")
        if dd:
            extras.append(f"DD {dd:.1f}%")
        if extras:
            line += "\n   _" + " · ".join(extras) + "_"
        lines.append(line)

    agg_pnl = total_equity - total_initial
    agg_pnl_pct = (agg_pnl / total_initial * 100.0) if total_initial else 0.0
    agg_dd = 0.0
    if agg_peak and agg_peak > 0:
        agg_dd = max(0.0, (agg_peak - total_equity) / agg_peak * 100.0)

    header = (
        f"📊 *Status Econofisica* — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n"
        f"\n"
        f"🤖 Ativos: *{n_running_in_runner}/{len(robots)}*  ·  "
        f"💼 Cap inicial: {_fmt_usd(total_initial)}\n"
        f"💵 Equity: *{_fmt_usd(total_equity)}*  ·  "
        f"P&L: *{_fmt_usd(agg_pnl)}* ({_fmt_pct(agg_pnl_pct)})\n"
        f"📉 DD agregado: *{agg_dd:.2f}%* (limite {settings.max_global_drawdown_pct:.0f}%)"
    )
    if kill_armed:
        header += f"  🛡️ kill-switch armado"

    return header + "\n\n" + "\n\n".join(lines)


async def build_help_message() -> str:
    return (
        "*Econofisica Bot — comandos*\n\n"
        "/status — resumo dos robôs e portfólio\n"
        "/help — esta ajuda"
    )


# ── HTTP ──────────────────────────────────────────────────────────────────────


async def _telegram_get(client: httpx.AsyncClient, method: str, **params) -> dict:
    token = settings.telegram_bot_token
    url = f"https://api.telegram.org/bot{token}/{method}"
    resp = await client.get(url, params=params, timeout=_HTTP_TIMEOUT_S)
    return resp.json()


async def _send(client: httpx.AsyncClient, chat_id: str, text: str) -> bool:
    token = settings.telegram_bot_token
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = await client.post(url, json={
            "chat_id": chat_id, "text": text, "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }, timeout=_HTTP_TIMEOUT_S)
        if resp.status_code != 200:
            # Tenta sem Markdown se houve erro de parse
            logger.warning(f"telegram sendMessage MD falhou ({resp.status_code}): {resp.text[:200]} — tentando plain")
            resp = await client.post(url, json={
                "chat_id": chat_id, "text": text, "disable_web_page_preview": True,
            }, timeout=_HTTP_TIMEOUT_S)
        return resp.status_code == 200
    except Exception as e:
        logger.error(f"telegram sendMessage exception: {e}")
        return False


# ── Dispatcher ────────────────────────────────────────────────────────────────


async def handle_command(client: httpx.AsyncClient, chat_id: str, text: str) -> None:
    """Roteia o comando para o handler apropriado e envia a resposta."""
    cmd = text.strip().split()[0].lower()
    # Strip eventual @botname (ex: /status@meu_bot em grupos)
    if "@" in cmd:
        cmd = cmd.split("@", 1)[0]
    if cmd == "/status":
        msg = await build_status_message()
    elif cmd in ("/help", "/start"):
        msg = await build_help_message()
    else:
        msg = f"Comando desconhecido: `{_escape_md(cmd)}`\n\nUse /help."
    await _send(client, chat_id, msg)


# ── Polling loop ──────────────────────────────────────────────────────────────


async def _poll_loop():
    """Long-polling do Bot API. Roda até cancelamento.

    Whitelist: só responde para `settings.telegram_chat_id` (single-chat).
    Mensagens de outros chats são logadas em WARN e descartadas.
    """
    global _last_update_id
    allowed_chat = str(settings.telegram_chat_id).strip()
    if not allowed_chat:
        logger.warning("telegram_bot: TELEGRAM_CHAT_ID não configurado — bot sem whitelist NÃO inicia")
        return

    # Init offset: pega último update_id sem processar histórico antigo
    try:
        async with httpx.AsyncClient() as client:
            data = await _telegram_get(client, "getUpdates", offset=-1, timeout=0)
            if data.get("ok") and data.get("result"):
                _last_update_id = data["result"][-1]["update_id"]
                logger.info(f"telegram_bot: offset inicial = {_last_update_id}")
    except Exception as e:
        logger.warning(f"telegram_bot: init offset falhou: {e} — segue com 0")

    logger.info("telegram_bot: long-polling iniciado")
    async with httpx.AsyncClient() as client:
        while True:
            try:
                data = await _telegram_get(
                    client, "getUpdates",
                    offset=_last_update_id + 1,
                    timeout=_POLL_TIMEOUT_S,
                )
                if not data.get("ok"):
                    logger.warning(f"telegram_bot: getUpdates não-ok: {data}")
                    await asyncio.sleep(_RETRY_SLEEP_S)
                    continue
                for upd in data.get("result", []):
                    _last_update_id = max(_last_update_id, upd["update_id"])
                    msg = upd.get("message") or upd.get("edited_message")
                    if not msg:
                        continue
                    text = msg.get("text") or ""
                    chat = msg.get("chat") or {}
                    chat_id = str(chat.get("id", ""))
                    if chat_id != allowed_chat:
                        logger.warning(
                            f"telegram_bot: msg de chat NÃO autorizado {chat_id} "
                            f"(autor={msg.get('from',{}).get('username')}) — descartando"
                        )
                        continue
                    if not text.startswith("/"):
                        continue
                    logger.info(f"telegram_bot: cmd recebido '{text[:50]}' de {chat_id}")
                    try:
                        await handle_command(client, chat_id, text)
                    except Exception as e:
                        logger.error(f"telegram_bot: erro processando '{text[:50]}': {e}")
                        await _send(client, chat_id, f"Erro ao processar comando: `{_escape_md(str(e)[:200])}`")
            except asyncio.CancelledError:
                logger.info("telegram_bot: polling cancelado")
                break
            except httpx.ReadTimeout:
                # long-polling timeout normal — loop continua
                continue
            except Exception as e:
                logger.error(f"telegram_bot: erro no polling: {e} — reconectando em {_RETRY_SLEEP_S}s")
                await asyncio.sleep(_RETRY_SLEEP_S)


def start_polling() -> Optional[asyncio.Task]:
    """Inicia o polling se houver token + chat_id. No-op caso contrário.

    Idempotente: chamadas repetidas retornam a task existente.
    """
    global _polling_task
    if _polling_task is not None and not _polling_task.done():
        return _polling_task
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.info("telegram_bot: TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID não setados — polling desabilitado")
        return None
    _polling_task = asyncio.create_task(_poll_loop())
    return _polling_task


async def stop_polling():
    """Cancela a task de polling se ativa."""
    global _polling_task
    if _polling_task and not _polling_task.done():
        _polling_task.cancel()
        try:
            await _polling_task
        except asyncio.CancelledError:
            pass
    _polling_task = None
