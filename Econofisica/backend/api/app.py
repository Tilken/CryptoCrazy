"""
Aplicação principal FastAPI — Econofísica Trading System.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.database.db import init_db
from backend.api.routes import robots, data, backtest, ws, evolution

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Inicializa banco de dados na startup."""
    logger.info("Inicializando banco de dados...")
    await init_db()
    logger.info("Sistema pronto!")
    yield
    logger.info("Encerrando servidor...")


app = FastAPI(
    title="Econofísica Trading API",
    description="Sistema de robôs de trading com estratégias baseadas em econofísica (Hurst, Kalman, Entropia)",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS — permite o frontend React em localhost:3000 e Vite em localhost:5173
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000", "http://127.0.0.1:3000",
        "http://localhost:5173", "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Rotas
app.include_router(robots.router, prefix="/api")
app.include_router(data.router, prefix="/api")
app.include_router(backtest.router, prefix="/api")
app.include_router(evolution.router, prefix="/api")
app.include_router(ws.router)  # WebSocket sem /api prefix


@app.get("/")
async def root():
    return {
        "app": "Econofísica Trading System",
        "version": "2.0.0",
        "docs": "/docs",
        "status": "online",
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/health")
async def api_health():
    """Health sob /api para o frontend testar conectividade (proxy em dev)."""
    return {"status": "ok"}
