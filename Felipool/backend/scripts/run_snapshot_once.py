"""Ciclo one-shot do portfolio tracker — para Windows Task Scheduler.

Roda UM ciclo (scan + persist + alertas + Telegram) e sai. Não precisa de
uvicorn 24/7.

Uso:
    python scripts/run_snapshot_once.py            # ciclo de snapshot
    python scripts/run_snapshot_once.py --daily    # + resumo diário no Telegram

Env vars necessárias:
    PERSONAL_PORTFOLIO_WALLET   (obrigatória)
    TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID  (opcionais — sem elas, alertas só no SQLite)
    PORTFOLIO_TRACKER_DB        (opcional — default %LOCALAPPDATA%\\Felipool\\)

Setup do Task Scheduler (PowerShell admin, ajuste paths):
    $py = "C:\\...\\Felipool\\backend\\.venv\\Scripts\\python.exe"
    $script = "C:\\...\\Felipool\\backend\\scripts\\run_snapshot_once.py"
    schtasks /Create /TN "Felipool Snapshot" /SC HOURLY /TR "$py $script" /F
    schtasks /Create /TN "Felipool Daily" /SC DAILY /ST 08:00 /TR "$py $script --daily" /F
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("run_snapshot_once")


def _load_dotenv() -> None:
    """Carrega backend/.env se existir (sem dependência de python-dotenv)."""
    import os
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


async def _main(daily: bool) -> int:
    from core.portfolio_tracker.positions_config import get_wallet_address
    from core.portfolio_tracker.scheduler import run_snapshot_cycle, run_daily_summary
    from utils.telegram_sender import send_telegram, telegram_configured

    wallet = get_wallet_address()
    if not wallet:
        logger.error("PERSONAL_PORTFOLIO_WALLET não configurada — abortando")
        return 1

    send_fn = send_telegram if telegram_configured() else None
    if send_fn is None:
        logger.warning("Telegram não configurado — alertas ficam só no SQLite")

    result = await run_snapshot_cycle(wallet, send_alert_fn=send_fn)
    summary = result.get("summary", {})
    logger.info(
        f"ciclo ok: {result['n_positions']} posições, {result['n_alerts']} alertas novos, "
        f"valor ${summary.get('current_value_usd', 0):.2f} "
        f"(${summary.get('untracked_capital_usd', 0):.2f} sem leitura)"
    )

    if daily:
        await run_daily_summary(wallet, send_fn=send_fn)
        logger.info("resumo diário enviado")

    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", action="store_true", help="também envia o resumo diário")
    args = parser.parse_args()
    _load_dotenv()
    raise SystemExit(asyncio.run(_main(args.daily)))
