"""
Data Cache Management Endpoints
Gerencia dados históricos cached no SQLite
"""

from paths import setup_paths
setup_paths()

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
from sqlalchemy import select, func, distinct
from datetime import datetime
import asyncio
import logging
import numpy as np

from database.models import MarketData
from database.database import SessionLocal
from database.market_data_cache import (
    download_and_cache_historical_data,
    download_1m_and_build_timeframes,
)

router = APIRouter()
logger = logging.getLogger(__name__)


# Models
class CachedDataSummary(BaseModel):
    symbol: str
    interval: str
    exchange: str
    candle_count: int
    first_timestamp: int
    last_timestamp: int
    first_date: str
    last_date: str
    size_mb: float  # Estimativa


class CacheStats(BaseModel):
    total_symbols: int
    total_intervals: int
    total_candles: int
    total_size_mb: float
    symbols: List[str]
    intervals: List[str]


class DownloadRequest(BaseModel):
    symbol: str
    interval: str = "1h"
    days: int = 1460  # 4 anos
    exchange: str = "bybit"


class Download1mBuildRequest(BaseModel):
    """Baixa 1m e constrói 5m, 15m, 1h, 4h, 1d por resample."""
    symbol: str = "BTCUSDT"
    days: int = 1460
    exchange: str = "bybit"


# Endpoints
@router.get("/cached", response_model=List[CachedDataSummary])
async def list_cached_data():
    """
    Lista todos os dados históricos cached no SQLite
    Agrupa por (symbol, interval, exchange)
    """
    async with SessionLocal() as db:
        # Query para agrupar dados
        stmt = select(
            MarketData.symbol,
            MarketData.interval,
            MarketData.exchange,
            func.count(MarketData.id).label('candle_count'),
            func.min(MarketData.timestamp).label('first_timestamp'),
            func.max(MarketData.timestamp).label('last_timestamp'),
        ).group_by(
            MarketData.symbol,
            MarketData.interval,
            MarketData.exchange
        ).order_by(
            MarketData.symbol,
            MarketData.interval
        )

        result = await db.execute(stmt)
        rows = result.all()

        summaries = []
        for row in rows:
            # Estima tamanho (cada candle ~100 bytes)
            size_mb = (row.candle_count * 100) / (1024 * 1024)

            summaries.append(CachedDataSummary(
                symbol=row.symbol,
                interval=row.interval,
                exchange=row.exchange,
                candle_count=row.candle_count,
                first_timestamp=row.first_timestamp,
                last_timestamp=row.last_timestamp,
                first_date=datetime.fromtimestamp(row.first_timestamp).strftime('%Y-%m-%d %H:%M'),
                last_date=datetime.fromtimestamp(row.last_timestamp).strftime('%Y-%m-%d %H:%M'),
                size_mb=round(size_mb, 2)
            ))

        return summaries


@router.get("/stats", response_model=CacheStats)
async def get_cache_stats():
    """
    Retorna estatísticas gerais do cache
    """
    async with SessionLocal() as db:
        # Total de candles
        total_candles_stmt = select(func.count(MarketData.id))
        total_candles_result = await db.execute(total_candles_stmt)
        total_candles = total_candles_result.scalar() or 0

        # Símbolos únicos
        symbols_stmt = select(distinct(MarketData.symbol)).order_by(MarketData.symbol)
        symbols_result = await db.execute(symbols_stmt)
        symbols = [row[0] for row in symbols_result.all()]

        # Intervals únicos
        intervals_stmt = select(distinct(MarketData.interval)).order_by(MarketData.interval)
        intervals_result = await db.execute(intervals_stmt)
        intervals = [row[0] for row in intervals_result.all()]

        # Estima tamanho total
        total_size_mb = (total_candles * 100) / (1024 * 1024)

        return CacheStats(
            total_symbols=len(symbols),
            total_intervals=len(intervals),
            total_candles=total_candles,
            total_size_mb=round(total_size_mb, 2),
            symbols=symbols,
            intervals=intervals
        )


@router.get("/test")
async def test_endpoint():
    """Simple test endpoint"""
    return {"status": "ok", "message": "Cache router is working"}


@router.post("/get")
async def get_from_cache(request: DownloadRequest):
    """
    Busca dados do cache (sem download)
    Retorna 404 se não existir
    """
    logger.info(f"[DataCache] Get from cache: {request.symbol} {request.interval} ({request.days} days)")

    try:
        data, prices, timestamps, issues = await download_and_cache_historical_data(
            symbol=request.symbol,
            interval=request.interval,
            days=request.days,
            exchange=request.exchange,
            force_update=False,
        )

        if data is None or timestamps is None or len(timestamps) == 0:
            raise HTTPException(status_code=404, detail="Dados não encontrados no cache")

        # Safely convert all numpy types to native Python types
        prices_list = [float(p) for p in (prices.tolist() if hasattr(prices, 'tolist') else prices)]
        timestamps_list = [int(t) for t in (timestamps.tolist() if hasattr(timestamps, 'tolist') else timestamps)]

        # Convert OHLCV data to nested list of floats
        if isinstance(data, dict):
            ohlcv = []
            keys = ["open", "high", "low", "close", "volume"]
            n = len(timestamps_list)
            for i in range(n):
                row = [float(data[k][i]) for k in keys if k in data]
                ohlcv.append(row)
        elif isinstance(data, np.ndarray):
            ohlcv = [[float(v) for v in row] for row in data]
        else:
            ohlcv = [[float(v) for v in row] for row in data]

        return {
            "status": "success",
            "source": "cache",
            "symbol": request.symbol,
            "interval": request.interval,
            "candle_count": len(timestamps_list),
            "total_candles": len(timestamps_list),
            "timestamps": timestamps_list,
            "prices": prices_list,
            "data": ohlcv,
            "start_date": datetime.fromtimestamp(timestamps_list[0]).isoformat() if timestamps_list else None,
            "end_date": datetime.fromtimestamp(timestamps_list[-1]).isoformat() if timestamps_list else None,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[DataCache] Erro ao buscar do cache: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Erro ao buscar cache: {str(e)}")


@router.post("/download-1m-build")
async def trigger_download_1m_build(request: Download1mBuildRequest):
    """
    Baixa dados em 1m (Bybit) e constrói 5m, 15m, 1h, 4h, 1d por resample.
    Uma única base garante consistência entre timeframes. Pode demorar vários minutos para 4 anos.
    """
    try:
        summary = await download_1m_and_build_timeframes(
            symbol=request.symbol,
            days=request.days,
            exchange=request.exchange,
            force_update=True,
        )
        if summary.get("error"):
            raise HTTPException(status_code=500, detail=summary["error"])
        return {
            "status": "success",
            "message": f"1m + timeframes construídos para {request.symbol}",
            "summary": summary,
        }
    except Exception as e:
        logger.error(f"[DataCache] download-1m-build failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/download")
async def trigger_download(request: DownloadRequest):
    """
    Trigger de download de dados históricos
    Força download e cache
    """
    logger.info(f"[DataCache] Trigger download: {request.symbol} {request.interval} ({request.days} days)")

    try:
        data, prices, timestamps, issues = await download_and_cache_historical_data(
            symbol=request.symbol,
            interval=request.interval,
            days=request.days,
            exchange=request.exchange,
            force_update=True,
        )

        if data is None or timestamps is None or len(timestamps) == 0:
            raise HTTPException(status_code=500, detail="Download retornou dados vazios")

        # Safely convert all numpy types to native Python types
        prices_list = [float(p) for p in (prices.tolist() if hasattr(prices, 'tolist') else prices)]
        timestamps_list = [int(t) for t in (timestamps.tolist() if hasattr(timestamps, 'tolist') else timestamps)]

        # Convert OHLCV data
        if isinstance(data, dict):
            ohlcv = []
            keys = ["open", "high", "low", "close", "volume"]
            for i in range(len(timestamps_list)):
                row = [float(data[k][i]) for k in keys if k in data]
                ohlcv.append(row)
        elif isinstance(data, np.ndarray):
            ohlcv = [[float(v) for v in row] for row in data]
        else:
            ohlcv = [[float(v) for v in row] for row in data]

        return {
            "status": "success",
            "source": "download",
            "message": f"Download concluído: {len(timestamps_list)} candles",
            "symbol": request.symbol,
            "interval": request.interval,
            "candle_count": len(timestamps_list),
            "total_candles": len(timestamps_list),
            "issues": issues,
            "data": ohlcv,
            "prices": prices_list,
            "timestamps": timestamps_list,
            "start_date": datetime.fromtimestamp(timestamps_list[0]).isoformat() if timestamps_list else None,
            "end_date": datetime.fromtimestamp(timestamps_list[-1]).isoformat() if timestamps_list else None,
            "price_range": {
                "current": prices_list[-1] if prices_list else 0,
                "high": max(prices_list) if prices_list else 0,
                "low": min(prices_list) if prices_list else 0,
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[DataCache] Erro no download: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Erro no download: {str(e)}")


@router.delete("/delete/{symbol}/{interval}")
async def delete_cached_data(symbol: str, interval: str):
    """
    Deleta dados cached de um símbolo/interval específico
    """
    async with SessionLocal() as db:
        # Count antes de deletar
        count_stmt = select(func.count(MarketData.id)).where(
            MarketData.symbol == symbol,
            MarketData.interval == interval
        )
        count_result = await db.execute(count_stmt)
        count = count_result.scalar() or 0

        if count == 0:
            raise HTTPException(status_code=404, detail="Dados não encontrados")

        # Delete
        from sqlalchemy import delete as sql_delete
        delete_stmt = sql_delete(MarketData).where(
            MarketData.symbol == symbol,
            MarketData.interval == interval
        )
        await db.execute(delete_stmt)
        await db.commit()

        logger.info(f"[DataCache] Deletados {count} candles de {symbol} {interval}")

        return {
            "status": "success",
            "message": f"Deletados {count} candles",
            "symbol": symbol,
            "interval": interval,
            "deleted_count": count
        }


@router.get("/available-symbols")
async def get_available_symbols():
    """
    Retorna lista de símbolos disponíveis para download
    """
    # Lista de símbolos principais
    symbols = [
        "BTCUSDT",
        "ETHUSDT",
        "BNBUSDT",
        "SOLUSDT",
        "XRPUSDT",
        "ADAUSDT",
        "DOGEUSDT",
        "DOTUSDT",
        "MATICUSDT",
        "LINKUSDT",
        "AVAXUSDT",
        "UNIUSDT",
        "ATOMUSDT",
        "LTCUSDT",
        "NEARUSDT",
    ]

    intervals = ["1m", "5m", "15m", "1h", "4h", "1d"]

    return {
        "symbols": symbols,
        "intervals": intervals,
        "exchanges": ["bybit"]
    }
