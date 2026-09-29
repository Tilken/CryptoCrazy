"""
Rotas de dados de mercado.

Endpoints:
  GET /data/klines — candles OHLCV
  GET /data/ticker — preço atual
  GET /data/symbols — lista de símbolos populares
  POST /data/download-base — baixa base 5m (central) para símbolo + dias
  GET /data/central-status — status da base 5m por símbolo
"""
import logging
from typing import Optional, List

import numpy as np
from fastapi import APIRouter, HTTPException, Query, Depends, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from backend.database.db import get_db
from backend.database.models import PinnedSymbolModel
from backend.core.execution.bybit_client import public_client
from backend.core.data.central import download_base_5m, get_klines_central, central_status, clear_klines_central, _resolve_category

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/data", tags=["data"])

VALID_TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]


@router.get("/symbols")
async def get_symbols(db: AsyncSession = Depends(get_db)):
    """Retorna lista de símbolos favoritados (pinned) pelo gestor."""
    result = await db.execute(select(PinnedSymbolModel).where(PinnedSymbolModel.is_active == True))
    pinned = result.scalars().all()
    
    if not pinned:
        # Fallback inicial se banco estiver vazio
        return {"symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"]}
        
    return {"symbols": [p.symbol for p in pinned]}


@router.get("/bybit-all-symbols")
async def list_all_bybit_symbols():
    """Busca todos os instrumentos disponíveis na Bybit (Perpétuos, Inversos, Opções e Spot)."""
    categories = ["linear", "inverse", "option", "spot"]
    all_symbols = []
    
    def classify(sym: str, cat: str) -> str:
        s = sym.upper()
        if cat == "option": return "option"
        if any(x in s for x in ["XAU", "XAG", "WTI", "BRENT", "GOLD", "SILVER"]): return "commodity"
        if any(x in s for x in ["SPX", "NDX", "DJI", "NIKKEI", "HSI", "DAX"]): return "index"
        if any(x in s for x in ["EUR", "GBP", "JPY", "CHF", "AUD", "CAD"]): return "forex"
        return "crypto"

    try:
        for cat in categories:
            resp = await public_client._client.get(
                f"{public_client.base_url}/v5/market/instruments-info", 
                params={"category": cat}
            )
            data = resp.json()
            if data.get("retCode") == 0:
                for s in data["result"]["list"]:
                    symbol_name = s["symbol"]
                    all_symbols.append({
                        "name": symbol_name,
                        "category": cat,
                        "asset_type": classify(symbol_name, cat)
                    })
        
        return {"symbols": all_symbols}
    except Exception as e:
        logger.error(f"Erro ao buscar todos os simbolos Bybit: {e}")
        return {"symbols": []}


@router.post("/pin-symbol")
async def pin_symbol(symbol: str, category: str = "linear", asset_type: str = "crypto", db: AsyncSession = Depends(get_db)):
    """Adiciona um símbolo à lista de favoritos com classificação de tipo."""
    # Verifica se já existe
    existing = await db.get(PinnedSymbolModel, symbol.upper())
    if existing:
        existing.category = category.lower()
        existing.is_active = True
    else:
        new_p = PinnedSymbolModel(
            symbol=symbol.upper(), 
            category=category.lower(),
            # Usaremos a coluna 'category' do banco para guardar o asset_type para simplificar o schema atual
            # e manter compatibilidade sem novas migrations complexas.
        )
        db.add(new_p)
    
    await db.commit()
    return {"status": "pinned", "symbol": symbol.upper()}


@router.delete("/pin-symbol/{symbol}")
async def unpin_symbol(symbol: str, db: AsyncSession = Depends(get_db)):
    """Remove um símbolo da lista de favoritos."""
    await db.execute(delete(PinnedSymbolModel).where(PinnedSymbolModel.symbol == symbol.upper()))
    await db.commit()
    return {"status": "unpinned", "symbol": symbol.upper()}


@router.get("/klines")
async def get_klines(
    symbol: str = Query(..., description="Ex: BTCUSDT"),
    interval: str = Query("1h", description="Timeframe: 1m,5m,15m,30m,1h,4h,1d"),
    limit: int = Query(200, ge=10, le=1000),
    start_ms: Optional[int] = Query(None, description="Timestamp inicial em ms"),
    end_ms: Optional[int] = Query(None, description="Timestamp final em ms"),
):
    """
    Retorna candles OHLCV de um símbolo.

    Dados vêm diretamente da Bybit (com cache futuro via SQLite).
    """
    if interval not in VALID_TIMEFRAMES:
        raise HTTPException(
            status_code=400,
            detail=f"Timeframe inválido: {interval}. Válidos: {VALID_TIMEFRAMES}",
        )

    category = await _resolve_category(symbol.upper())
    df = await public_client.get_klines(
        symbol=symbol.upper(),
        interval=interval,
        limit=limit,
        start_ms=start_ms,
        end_ms=end_ms,
        category=category,
    )

    if df.empty:
        raise HTTPException(status_code=404, detail=f"Sem dados para {symbol} {interval}")

    # MED-14: iterrows é ~10-100x mais lento que conversão vetorial.
    ts_arr = df["timestamp"].to_numpy(dtype="int64")
    candles = [
        {
            "timestamp": int(ts),
            "time": int(ts // 1000),
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v),
        }
        for ts, o, h, l, c, v in zip(
            ts_arr,
            df["open"].to_numpy(),
            df["high"].to_numpy(),
            df["low"].to_numpy(),
            df["close"].to_numpy(),
            df["volume"].to_numpy(),
        )
    ]

    return {
        "symbol": symbol.upper(),
        "interval": interval,
        "count": len(candles),
        "candles": candles,
    }


@router.get("/ticker")
async def get_ticker(symbol: str = Query(..., description="Ex: BTCUSDT")):
    """Retorna ticker atual (último preço, volume, variação 24h)."""
    category = await _resolve_category(symbol.upper())
    ticker = await public_client.get_ticker(symbol.upper(), category=category)
    if not ticker:
        raise HTTPException(status_code=404, detail=f"Ticker não encontrado para {symbol}")
    return ticker


@router.get("/price")
async def get_price(symbol: str = Query(...)):
    """Retorna apenas o último preço de um símbolo."""
    category = await _resolve_category(symbol.upper())
    ticker = await public_client.get_ticker(symbol.upper(), category=category)
    price = ticker["last_price"] if ticker else None
    if price is None:
        raise HTTPException(status_code=404, detail=f"Preço não encontrado para {symbol}")
    return {"symbol": symbol.upper(), "price": price}


# ── Central de dados (base 5m) ─────────────────────────────────────────────────

class DownloadBaseRequest(BaseModel):
    symbol: str = Field("BTCUSDT", examples=["BTCUSDT"])
    days: int = Field(730, ge=7, le=730, description="Dias de histórico (ex: 730 = 2 anos)")


@router.post("/download-base")
async def download_base(
    background_tasks: BackgroundTasks, 
    body: DownloadBaseRequest = None
):
    """
    Inicia o download da base de 5 minutos em segundo plano.
    Resolve o erro de timeout do frontend.
    """
    if body is None:
        body = DownloadBaseRequest()
    symbol = body.symbol.upper()
    days = body.days
    
    # Adiciona a tarefa pesada para rodar fora do loop de request
    background_tasks.add_task(download_base_5m, symbol, days)
    
    return {
        "status": "started",
        "symbol": symbol,
        "message": f"Sincronização de {days} dias iniciada em background."
    }


@router.get("/central-status")
async def get_central_status(symbol: str = Query("BTCUSDT")):
    """Quantos candles 5m temos na central para o símbolo (útil antes de rodar Evolution)."""
    return await central_status(symbol.upper())


@router.delete("/clear-cache/{symbol}")
async def clear_cache(symbol: str):
    """Remove todos os dados de cache local (base 5m) para o símbolo."""
    success = await clear_klines_central(symbol.upper())
    return {"status": "cleared", "symbol": symbol.upper(), "success": success}


# Timeframes que a central consegue servir (resample da base 5m)
CENTRAL_TIMEFRAMES = ["5m", "15m", "30m", "1h", "2h", "4h", "1d"]


@router.get("/klines-from-central")
async def get_klines_from_central(
    symbol: str = Query(..., description="Ex: BTCUSDT"),
    interval: str = Query("1h", description="5m,15m,30m,1h,2h,4h,1d"),
    limit: int = Query(300, ge=10, le=2000),
):
    """
    Retorna candles da central (base 5m + resample).
    Útil quando Bybit direto falha ou para exibir histórico na página do robô.
    """
    if interval not in CENTRAL_TIMEFRAMES:
        raise HTTPException(
            status_code=400,
            detail=f"Timeframe inválido para central: {interval}. Válidos: {CENTRAL_TIMEFRAMES}",
        )
    days = max(7, (limit // (288 if interval == "5m" else 24)) + 1)
    df = await get_klines_central(
        symbol=symbol.upper(),
        timeframe=interval,
        days=days,
        ensure_download=False,
    )
    if df is None or df.empty or len(df) < 10:
        raise HTTPException(
            status_code=404,
            detail=f"Central sem dados para {symbol} {interval}. Baixe a base 5m primeiro.",
        )
    df = df.tail(limit)
    # MED-14: vetorizado via numpy arrays
    ts_arr = df["timestamp"].to_numpy(dtype="int64")
    has_volume = "volume" in df.columns
    vol_arr = df["volume"].to_numpy() if has_volume else np.zeros(len(df))
    candles = [
        {
            "timestamp": int(ts),
            "time": int(ts) // 1000,
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v),
        }
        for ts, o, h, l, c, v in zip(
            ts_arr,
            df["open"].to_numpy(),
            df["high"].to_numpy(),
            df["low"].to_numpy(),
            df["close"].to_numpy(),
            vol_arr,
        )
    ]
    return {"symbol": symbol.upper(), "interval": interval, "count": len(candles), "candles": candles}
