"""Envio push de mensagens Telegram — sem polling, sem webhook.

Uso pessoal: só precisa de um bot token (@BotFather) e o chat_id do dono.

Env vars:
    TELEGRAM_BOT_TOKEN — token do bot
    TELEGRAM_CHAT_ID   — chat destino (o do Felipe)

`send_telegram(text)` é a função a injetar como `send_alert_fn` no
scheduler / run_snapshot_cycle. No-op (com warning) se env não configurada.
"""
from __future__ import annotations

import logging
import os

import aiohttp

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"


def telegram_configured() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
                and os.getenv("TELEGRAM_CHAT_ID", "").strip())


async def send_telegram(text: str, parse_mode: str = "Markdown") -> bool:
    """Envia mensagem pro chat configurado. Retorna True em sucesso."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        logger.warning("send_telegram: TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID não configurados — mensagem descartada")
        return False
    if not text:
        return False

    url = f"{TELEGRAM_API}/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text[:4096]}
    if parse_mode:
        payload["parse_mode"] = parse_mode
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
            async with s.post(url, json=payload) as r:
                if r.status == 200:
                    return True
                body = await r.text()
                # Markdown malformado é o erro clássico — retry sem parse_mode
                if parse_mode and r.status == 400:
                    logger.warning(f"send_telegram 400 ({body[:120]}) — retry sem parse_mode")
                    payload.pop("parse_mode", None)
                    async with s.post(url, json=payload) as r2:
                        return r2.status == 200
                logger.warning(f"send_telegram falhou: HTTP {r.status} {body[:200]}")
                return False
    except Exception as e:
        logger.warning(f"send_telegram erro: {e}")
        return False
