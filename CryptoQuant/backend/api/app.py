"""
CryptoQuant API - Backend FastAPI

Features:
- REST endpoints para todas as operações
- WebSocket para updates em tempo real
- BackgroundTasks para evolução genética (Celery opcional)
- SQLite database para persistência
"""

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging
import sys
from pathlib import Path

# Add parent directory to path to import database and add current dir for local imports
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from routes import data, evolution, backtest, portfolio, data_cache, analytics, validation
from websocket.events import ws_manager
from database import init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle events."""
    logger.info("CryptoQuant API starting...")

    # Initialize database
    logger.info("Initializing database...")
    await init_db()
    logger.info("Database initialized successfully")

    yield

    logger.info("CryptoQuant API shutting down...")


app = FastAPI(
    title="CryptoQuant API",
    description="Professional Algorithmic Trading System",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(data.router, prefix="/api/v1/data", tags=["Data"])
app.include_router(data_cache.router, prefix="/api/v1/cache", tags=["Data Cache"])
app.include_router(evolution.router, prefix="/api/v1/evolution", tags=["Evolution"])
app.include_router(backtest.router, prefix="/api/v1/backtest", tags=["Backtest"])
app.include_router(portfolio.router, prefix="/api/v1/portfolio", tags=["Portfolio"])
app.include_router(validation.router, prefix="/api/v1/validation", tags=["Validation"])
app.include_router(analytics.router, prefix="/api/v1", tags=["Analytics"])

# Import live router after app is created to avoid circular imports
try:
    from routes import live
    app.include_router(live.router, prefix="/api/v1/live", tags=["Live Trading"])
except ImportError:
    logger.warning("Live trading router not found. Will be available after implementation.")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "version": "0.2.0",
        "service": "CryptoQuant API",
    }


@app.websocket("/ws/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    """
    WebSocket para updates em tempo real.
    Uso: progresso de evolução, preços, alertas.
    """
    await ws_manager.connect(websocket, client_id)
    try:
        while True:
            data = await websocket.receive_text()
            await ws_manager.send_personal_message(f"Received: {data}", client_id)
    except WebSocketDisconnect:
        ws_manager.disconnect(client_id)
        logger.info("Client %s disconnected", client_id)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
