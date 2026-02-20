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
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.core.execution.bybit_client import public_client
from backend.core.data.central import download_base_5m, get_klines_central, central_status

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/data", tags=["data"])

POPULAR_SYMBOLS = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
    "ADAUSDT", "DOGEUSDT", "AVAXUSDT", "DOTUSDT", "MATICUSDT",
    "LINKUSDT", "LTCUSDT", "UNIUSDT", "ATOMUSDT", "NEARUSDT",
]

VALID_TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]


@router.get("/symbols")
async def get_symbols():
    """Retorna lista de símbolos populares disponíveis."""
    return {"symbols": POPULAR_SYMBOLS}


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

    df = await public_client.get_klines(
        symbol=symbol.upper(),
        interval=interval,
        limit=limit,
        start_ms=start_ms,
        end_ms=end_ms,
    )

    if df.empty:
        raise HTTPException(status_code=404, detail=f"Sem dados para {symbol} {interval}")

    # Converte para lista de dicts
    candles = []
    for ts, row in df.iterrows():
        candles.append({
            "timestamp": int(row["timestamp"]),
            "time": int(row["timestamp"] // 1000),  # segundos (para lightweight-charts)
            "open": row["open"],
            "high": row["high"],
            "low": row["low"],
            "close": row["close"],
            "volume": row["volume"],
        })

    return {
        "symbol": symbol.upper(),
        "interval": interval,
        "count": len(candles),
        "candles": candles,
    }


@router.get("/ticker")
async def get_ticker(symbol: str = Query(..., description="Ex: BTCUSDT")):
    """Retorna ticker atual (último preço, volume, variação 24h)."""
    ticker = await public_client.get_ticker(symbol.upper())
    if not ticker:
        raise HTTPException(status_code=404, detail=f"Ticker não encontrado para {symbol}")
    return ticker


@router.get("/price")
async def get_price(symbol: str = Query(...)):
    """Retorna apenas o último preço de um símbolo."""
    price = await public_client.get_current_price(symbol.upper())
    if price is None:
        raise HTTPException(status_code=404, detail=f"Preço não encontrado para {symbol}")
    return {"symbol": symbol.upper(), "price": price}


# ── Central de dados (base 5m) ─────────────────────────────────────────────────

class DownloadBaseRequest(BaseModel):
    symbol: str = Field("BTCUSDT", examples=["BTCUSDT"])
    days: int = Field(730, ge=7, le=730, description="Dias de histórico (ex: 730 = 2 anos)")


@router.post("/download-base")
async def download_base(body: DownloadBaseRequest = None):
    """
    Baixa a base de 5 minutos da Bybit e grava na central (SQLite).

    Body: { "symbol": "BTCUSDT", "days": 730 }.
    Use antes da Evolution com muitos dias. Leva alguns minutos para 2 anos.
    """
    if body is None:
        body = DownloadBaseRequest()
    symbol = body.symbol.upper()
    days = body.days
    result = await download_base_5m(symbol, days)
    return {
        "symbol": symbol,
        "days_requested": days,
        "downloaded_this_call": result["downloaded"],
        "total_candles_5m_in_db": result["total_in_db"],
        "days_approx": round(result["total_in_db"] / result["candles_per_day"], 1),
    }


@router.get("/central-status")
async def get_central_status(symbol: str = Query("BTCUSDT")):
    """Quantos candles 5m temos na central para o símbolo (útil antes de rodar Evolution)."""
    return await central_status(symbol.upper())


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
    candles = []
    for ts, row in df.iterrows():
        tms = int(row["timestamp"])  # central devolve em ms
        candles.append({
            "timestamp": tms,
            "time": tms // 1000,
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row.get("volume", 0)),
        })
    return {"symbol": symbol.upper(), "interval": interval, "count": len(candles), "candles": candles}
