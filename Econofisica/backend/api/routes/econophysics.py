"""
Rotas de Econofísica Avançada.

Endpoints para os 3 módulos de física de sistemas complexos:
  - LPPLS: Detecção de bolhas (Log-Periodic Power Law Singularity)
  - Transfer Entropy: Fluxo de informação direcional entre ativos
  - Ising: Suscetibilidade magnética / Fragilidade Sistêmica
"""
import uuid
import asyncio
import logging
from typing import List
from dataclasses import asdict

import numpy as np
from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field

from backend.core.data.central import get_klines_central

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/econophysics", tags=["econophysics"])


# ══════════════════════════════════════════════════════════════════
# LPPLS — Bubble Detector
# ══════════════════════════════════════════════════════════════════

class LPPLSRequest(BaseModel):
    symbol: str = Field("BTCUSDT", examples=["BTCUSDT"])
    days: int = Field(365, ge=90, le=730)
    window_size: int = Field(120, ge=30, le=300)


@router.post("/lppls/start")
async def start_lppls_analysis(
    req: LPPLSRequest,
    background_tasks: BackgroundTasks,
):
    """Start LPPLS bubble detection analysis (background, 1-5 min)."""
    from backend.core.physics.crash_detector import run_lppls_analysis

    df = await get_klines_central(
        symbol=req.symbol.upper(),
        timeframe="4h",
        days=req.days,
        ensure_download=True,
    )
    if df is None or len(df) < 100:
        raise HTTPException(404, f"Dados insuficientes para {req.symbol}. Baixe a base 5m primeiro.")

    task_id = str(uuid.uuid4())
    prices = df["close"].values.astype(float)
    timestamps = df["timestamp"].values if "timestamp" in df.columns else \
        (df.index.astype("int64") // 10**6).values

    background_tasks.add_task(
        run_lppls_analysis,
        symbol=req.symbol.upper(),
        prices=prices,
        timestamps=timestamps,
        task_id=task_id,
        window_size=req.window_size,
    )

    return {"task_id": task_id, "status": "started", "symbol": req.symbol.upper()}


@router.get("/lppls/{task_id}/status")
async def get_lppls_status(task_id: str):
    """Check LPPLS analysis status."""
    from backend.core.physics.crash_detector import get_analysis_task_status
    info = get_analysis_task_status(task_id)
    return {"task_id": task_id, **info}


@router.get("/lppls/{symbol}/result")
async def get_lppls_result(symbol: str):
    """Get cached LPPLS bubble analysis result."""
    from backend.core.physics.crash_detector import get_bubble_status
    result = get_bubble_status(symbol.upper())
    if not result:
        raise HTTPException(404, f"Nenhuma analise LPPLS em cache para {symbol}")
    return asdict(result)


# ══════════════════════════════════════════════════════════════════
# Transfer Entropy — Causality Tracker
# ══════════════════════════════════════════════════════════════════

class TERequest(BaseModel):
    symbols: List[str] = Field(..., min_length=2, max_length=10,
                               examples=[["BTCUSDT", "ETHUSDT", "SOLUSDT"]])
    days: int = Field(90, ge=30, le=365)
    lag: int = Field(1, ge=1, le=5)


# In-memory cache
_te_cache: dict = {}
_te_tasks: dict = {}


@router.post("/transfer-entropy/compute")
async def compute_transfer_entropy(req: TERequest):
    """Compute TE matrix between multiple assets (background, ~30s-2min)."""
    task_id = str(uuid.uuid4())
    _te_tasks[task_id] = "running"

    async def _run_te():
        try:
            returns_dict = {}
            for symbol in req.symbols:
                df = await get_klines_central(
                    symbol=symbol.upper(), timeframe="1h",
                    days=req.days, ensure_download=True,
                )
                if df is not None and len(df) > 50:
                    closes = df["close"].values.astype(float)
                    returns_dict[symbol.upper()] = np.diff(np.log(closes + 1e-10))

            if len(returns_dict) < 2:
                _te_tasks[task_id] = "error"
                _te_cache[task_id] = {"error": "Dados insuficientes para 2+ simbolos"}
                return

            from backend.core.physics.transfer_entropy import compute_te_matrix
            result = compute_te_matrix(returns_dict, lag=req.lag)

            _te_cache[task_id] = asdict(result)
            _te_tasks[task_id] = "done"
        except Exception as e:
            logger.error(f"TE computation failed: {e}", exc_info=True)
            _te_tasks[task_id] = "error"
            _te_cache[task_id] = {"error": str(e)}

    asyncio.create_task(_run_te())
    return {"task_id": task_id, "status": "started", "symbols": req.symbols}


@router.get("/transfer-entropy/{task_id}/status")
async def get_te_status(task_id: str):
    """Check Transfer Entropy computation status."""
    status = _te_tasks.get(task_id, "not_found")
    return {"task_id": task_id, "status": status}


@router.get("/transfer-entropy/{task_id}/result")
async def get_te_result(task_id: str):
    """Get Transfer Entropy matrix result."""
    status = _te_tasks.get(task_id, "not_found")
    result = _te_cache.get(task_id)
    if status == "not_found":
        raise HTTPException(404, "Task nao encontrada")
    return {"task_id": task_id, "status": status, "result": result}


# ══════════════════════════════════════════════════════════════════
# Ising Model — Social Field / Fragility
# ══════════════════════════════════════════════════════════════════

class IsingRequest(BaseModel):
    symbol: str = Field("BTCUSDT", examples=["BTCUSDT"])
    days: int = Field(90, ge=30, le=365)


class IsingMultiRequest(BaseModel):
    symbols: List[str] = Field(..., min_length=2, max_length=10)
    days: int = Field(90, ge=30, le=365)


@router.post("/ising/compute")
async def compute_ising(req: IsingRequest):
    """Compute Ising fragility index for a single asset (fast, <1s)."""
    df = await get_klines_central(
        symbol=req.symbol.upper(), timeframe="1h",
        days=req.days, ensure_download=True,
    )
    if df is None or len(df) < 50:
        raise HTTPException(404, f"Dados insuficientes para {req.symbol}")

    from backend.core.physics.social_field import IsingModel

    closes = df["close"].values.astype(float)
    returns = np.diff(np.log(closes + 1e-10))
    result = IsingModel.compute_fragility(returns)

    return {"symbol": req.symbol.upper(), "result": asdict(result)}


@router.post("/ising/coupling-matrix")
async def compute_ising_coupling(req: IsingMultiRequest):
    """Compute pairwise Ising couplings between multiple assets."""
    multi_returns = {}
    for symbol in req.symbols:
        df = await get_klines_central(
            symbol=symbol.upper(), timeframe="1h",
            days=req.days, ensure_download=True,
        )
        if df is not None and len(df) > 50:
            closes = df["close"].values.astype(float)
            multi_returns[symbol.upper()] = np.diff(np.log(closes + 1e-10))

    if len(multi_returns) < 2:
        raise HTTPException(404, "Dados insuficientes para matrix de acoplamento")

    from backend.core.physics.social_field import IsingModel

    coupling = IsingModel.pairwise_coupling_matrix(multi_returns)

    # Per-symbol fragility
    fragility = {}
    for sym, rets in multi_returns.items():
        r = IsingModel.compute_fragility(rets)
        fragility[sym] = asdict(r)

    return {
        "symbols": list(multi_returns.keys()),
        "coupling_matrix": coupling,
        "fragility": fragility,
    }


# ══════════════════════════════════════════════════════════════════
# HMM Regime Detection + Yang-Zhang Volatility
# ══════════════════════════════════════════════════════════════════

@router.post("/hmm/regime")
async def compute_hmm_regime(symbol: str = "BTCUSDT", timeframe: str = "1h", lookback: int = 252):
    """Compute HMM regime detection for a symbol."""
    from backend.core.strategies.regime_filter import HMMRegimeDetector
    from backend.core.data.central import get_klines_central

    df = await get_klines_central(symbol, timeframe, days=max(lookback // 24 + 30, 60), ensure_download=True)
    if df.empty or len(df) < 50:
        raise HTTPException(400, "Insufficient data")

    detector = HMMRegimeDetector(lookback=lookback)
    result = detector.fit_and_predict(df["close"].values.astype(float))

    # Also compute Yang-Zhang vol
    from backend.core.physics.features import PhysicsFeatures
    yz_vol = PhysicsFeatures.yang_zhang_volatility(
        df["open"].values.astype(float),
        df["high"].values.astype(float),
        df["low"].values.astype(float),
        df["close"].values.astype(float),
        timeframe=timeframe,
    )
    result["yang_zhang_vol"] = round(yz_vol, 6)

    return {"result": result}
