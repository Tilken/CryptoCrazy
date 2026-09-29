"""
Aplicação principal FastAPI — Econofísica Trading System.
"""
import time
import uuid
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
import structlog

from backend.config.settings import settings
from backend.database.db import init_db
from backend.api.routes import robots, data, backtest, ws, evolution, portfolio, econophysics, production
from backend.api.auth import router as auth_router, verify_token
from backend.api.metrics import router as metrics_router, metrics_middleware
from backend.core.logging_config import setup_logging, get_logger

# Inicializa logging estruturado
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Inicializa banco de dados, recupera robôs e starta o bot Telegram."""
    logger.info("database_init_started")
    await init_db()
    logger.info("database_init_completed", status="online")

    # Auto-recovery de robôs ativos
    from backend.core.robot_runner import auto_recovery
    from backend.api.routes.robots import _db_save_trade
    await auto_recovery(_db_save_trade)

    # Telegram bot polling (no-op se token/chat_id não configurados)
    from backend.core.telegram_bot import start_polling, stop_polling
    start_polling()

    yield
    logger.info("server_shutdown_started")
    await stop_polling()


app = FastAPI(
    title="Econofísica Trading API",
    description="Sistema de robôs de trading com estratégias baseadas em econofísica (Hurst, Kalman, Entropia)",
    version="2.1.0",
    lifespan=lifespan,
)

# --- Middleware: Correlation ID e Logging de Request ---
@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next):
    """Middleware que injeta correlation_id em cada request e loga ciclo de vida."""
    correlation_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
    
    # Adiciona ao contexto do structlog (contextvars)
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
    
    start_time = time.time()
    logger.info("http_request_received", 
                method=request.method, 
                path=request.url.path,
                client=request.client.host if request.client else None)
    
    response = await call_next(request)
    
    duration = time.time() - start_time
    response.headers["X-Correlation-ID"] = correlation_id
    
    logger.info("http_request_finished", 
                status=response.status_code, 
                duration_ms=round(duration * 1000, 2))
    
    return response


# CORS — usa settings do .env
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Middleware de métricas
app.middleware("http")(metrics_middleware)

# Rotas
app.include_router(metrics_router)
app.include_router(auth_router, prefix="/api")
app.include_router(robots.router, prefix="/api", dependencies=[Depends(verify_token)])
app.include_router(data.router, prefix="/api", dependencies=[Depends(verify_token)])
app.include_router(backtest.router, prefix="/api", dependencies=[Depends(verify_token)])
app.include_router(evolution.router, prefix="/api", dependencies=[Depends(verify_token)])
app.include_router(portfolio.router, prefix="/api", dependencies=[Depends(verify_token)])
app.include_router(econophysics.router, prefix="/api", dependencies=[Depends(verify_token)])
app.include_router(production.router, prefix="/api", dependencies=[Depends(verify_token)])
app.include_router(ws.router)  # WebSocket sem /api prefix


@app.get("/")
async def root():
    return {
        "app": "Econofísica Trading System",
        "version": "2.1.0",
        "docs": "/docs",
        "status": "online",
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/health")
async def api_health():
    """Health sob /api para o frontend testar conectividade (proxy em dev).

    UX-02: includes summary fields so the Sidebar health widget can display
    backend uptime, active robots, active evolutions and the dev-bypass flag
    without additional round trips.
    """
    from backend.core import robot_runner
    from backend.config.settings import settings as _settings
    from backend.api.auth import _DEV_SECRET_KEY
    try:
        active_robots = len(robot_runner.list_active_robots())
    except Exception:
        active_robots = None
    auth_bypass = _settings.secret_key == _DEV_SECRET_KEY
    return {
        "status": "ok",
        "active_robots": active_robots,
        "auth_bypass": auth_bypass,   # true ⇒ dev SECRET_KEY — never in prod
        "version": "2.1.0",
    }
