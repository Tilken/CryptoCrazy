"""
Sistema de alertas via Telegram.

Uso:
  from backend.core.alerts import send_alert
  await send_alert("Drawdown > 15%!", level="CRITICAL")

Requer TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no .env.
Se não configurado, loga o alerta mas não envia.
"""
import logging
from typing import Optional

import httpx

from backend.config.settings import settings

logger = logging.getLogger(__name__)

LEVEL_EMOJI = {
    "INFO": "ℹ️",
    "WARNING": "⚠️",
    "CRITICAL": "🚨",
    "ERROR": "❌",
}


async def send_alert(
    message: str,
    level: str = "WARNING",
    chat_id: Optional[str] = None,
) -> bool:
    """
    Envia alerta via Telegram Bot API.

    Returns:
        True se enviou com sucesso, False caso contrário.
    """
    token = settings.telegram_bot_token
    target_chat = chat_id or settings.telegram_chat_id

    if not token or not target_chat:
        logger.warning(f"[Alert {level}] {message} (Telegram não configurado)")
        return False

    emoji = LEVEL_EMOJI.get(level, "📢")
    text = f"{emoji} *{level}*\n\n{message}\n\n_Econofisica Trading System_"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={
                    "chat_id": target_chat,
                    "text": text,
                    "parse_mode": "Markdown",
                },
            )
            if resp.status_code == 200:
                logger.info(f"Alerta Telegram enviado: {level} - {message[:50]}")
                return True
            else:
                logger.error(f"Telegram API erro: {resp.status_code} {resp.text}")
                return False
    except Exception as e:
        logger.error(f"Falha ao enviar alerta Telegram: {e}")
        return False


async def alert_drawdown(robot_name: str, drawdown_pct: float):
    """Alerta de drawdown crítico."""
    await send_alert(
        f"Drawdown crítico no robô *{robot_name}*: {drawdown_pct:.2f}%",
        level="CRITICAL",
    )


async def alert_evolution_complete(task_id: str, symbol: str, best_fitness: float):
    """Alerta de evolução concluída."""
    await send_alert(
        f"Evolução concluída!\n"
        f"Task: `{task_id[:8]}`\n"
        f"Símbolo: {symbol}\n"
        f"Melhor fitness: {best_fitness:.4f}",
        level="INFO",
    )


async def alert_error(context: str, error: str):
    """Alerta de erro crítico."""
    await send_alert(
        f"Erro em *{context}*:\n`{error[:200]}`",
        level="ERROR",
    )
