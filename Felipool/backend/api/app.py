"""Felipool API — personal portfolio tracker backend."""

import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Add backend root to path so imports work
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routes.mint import router as mint_router
from routes.portfolio import router as portfolio_router
from routes.range_stats import router as range_stats_router
from routes.simulate import router as simulate_router
from routes.strategy_lab import router as strategy_lab_router

logger = logging.getLogger(__name__)

_scheduler = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Snapshot horário + resumo diário + alertas Telegram, enquanto a API roda.

    Desligável com PORTFOLIO_SCHEDULER=0 (ex.: quando o Windows Task Scheduler
    já roda scripts/run_snapshot_once.py — o dedup de alertas torna a
    coexistência inofensiva, mas não faz sentido rodar os dois).
    """
    global _scheduler
    if os.getenv("PORTFOLIO_SCHEDULER", "1") != "0":
        from core.portfolio_tracker.scheduler import PortfolioScheduler
        from utils.telegram_sender import send_telegram, telegram_configured
        send_fn = send_telegram if telegram_configured() else None
        if send_fn is None:
            logger.warning("TELEGRAM_BOT_TOKEN/CHAT_ID não configurados — alertas só no SQLite/dashboard")
        _scheduler = PortfolioScheduler(send_alert_fn=send_fn)
        _scheduler.start()
    yield
    if _scheduler is not None:
        await _scheduler.stop()


app = FastAPI(
    title="Felipool API",
    description="Personal DeFi portfolio tracker (read-only)",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000", "http://127.0.0.1:3000",
        "http://localhost:3100", "http://127.0.0.1:3100",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(portfolio_router, prefix="/api/portfolio", tags=["Portfolio"])
app.include_router(simulate_router, prefix="/api/simulate", tags=["Simulator"])
app.include_router(range_stats_router, prefix="/api/range-stats", tags=["RangeStats"])
app.include_router(strategy_lab_router, prefix="/api/strategy-lab", tags=["StrategyLab"])
app.include_router(mint_router, prefix="/api/mint", tags=["Mint"])


@app.get("/health")
async def health_check():
    return {"status": "healthy", "version": "0.2.0", "service": "Felipool API"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8001, reload=True)
