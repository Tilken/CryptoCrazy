"""
Endpoints relacionados a dados de mercado.
"""

import sys
from pathlib import Path

# Garante que o diretório PAI de `CryptoQuant/` esteja no sys.path
# Para este arquivo (backend/api/routes/data.py), parents[4] == "CryptoCrazy"
_root = Path(__file__).resolve().parents[4]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
import asyncio
import numpy as np

from CryptoQuant.data_engine import BybitDataFetcher
from CryptoQuant.physics_lab import calculate_hurst_exponent, calculate_shannon_entropy

router = APIRouter()


# Models
class DataRequest(BaseModel):
    symbol: str
    interval: str = "1h"
    days: int = 180


class DataResponse(BaseModel):
    symbol: str
    interval: str
    total_candles: int
    start_date: str
    end_date: str
    price_range: dict
    statistics: dict


class MarketRegime(BaseModel):
    regime_type: str
    hurst_exponent: float
    entropy: float
    confidence: float
    description: str


# Endpoints
@router.post("/fetch", response_model=DataResponse)
async def fetch_market_data(request: DataRequest):
    """
    Busca dados de mercado da Bybit.

    Returns:
        Metadados dos dados (não retorna arrays grandes via REST)
        Dados ficam em cache no backend
    """
    try:
        fetcher = BybitDataFetcher()
        loop = asyncio.get_event_loop()

        def _fetch():
            return fetcher.fetch_data_for_mining(
                symbol=request.symbol,
                interval=request.interval,
                days=request.days,
            )

        data, prices, timestamps = await loop.run_in_executor(None, _fetch)

        # Cache (opcional: use get_data_cache().save() para persistir)
        try:
            from CryptoQuant.data_engine.data_cache import get_data_cache
            cache = get_data_cache()
            cache.save(request.symbol, request.interval, request.days, data, prices, timestamps)
        except Exception:
            pass

        prices = np.asarray(prices, dtype=float)
        returns = np.diff(np.log(prices + 1e-12))
        std_ret = np.std(returns)
        sharpe_est = float(np.mean(returns) / std_ret * np.sqrt(252)) if std_ret > 0 else 0.0

        ts0 = timestamps[0]
        ts1 = timestamps[-1]
        start_date = str(ts0)
        end_date = str(ts1)

        return DataResponse(
            symbol=request.symbol,
            interval=request.interval,
            total_candles=len(prices),
            start_date=start_date,
            end_date=end_date,
            price_range={
                "min": float(np.min(prices)),
                "max": float(np.max(prices)),
                "current": float(prices[-1]),
            },
            statistics={
                "mean_return": float(np.mean(returns)),
                "volatility": float(np.std(returns)),
                "sharpe_estimate": sharpe_est,
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/regime/{symbol}", response_model=MarketRegime)
async def get_market_regime(
    symbol: str,
    interval: str = Query("1h", description="Timeframe"),
    lookback: int = Query(500, description="Lookback periods"),
):
    """
    Detecta regime de mercado atual.

    Usa:
    - Hurst Exponent
    - Shannon Entropy
    """
    try:
        fetcher = BybitDataFetcher()
        loop = asyncio.get_event_loop()

        days_approx = max(1, lookback // 24)

        def _fetch():
            return fetcher.fetch_data_for_mining(
                symbol=symbol,
                interval=interval,
                days=days_approx,
            )

        data, prices, _ = await loop.run_in_executor(None, _fetch)
        prices = np.asarray(prices, dtype=float)

        hurst = await loop.run_in_executor(
            None,
            lambda: calculate_hurst_exponent(prices),
        )

        returns = np.diff(np.log(prices + 1e-12))
        window = min(252, len(prices) // 2)
        if window < 10:
            window = min(10, len(returns))
        entropy_arr = await loop.run_in_executor(
            None,
            lambda: calculate_shannon_entropy(returns, window=window),
        )
        entropy_arr = np.asarray(entropy_arr)
        entropy_last = float(np.nanmean(entropy_arr)) if entropy_arr.size > 0 else 0.0

        if hurst > 0.6:
            regime = "trending"
            desc = "Mercado em tendência persistente. Favorece estratégias de momentum."
            confidence = min(1.0, (hurst - 0.5) * 2)
        elif hurst < 0.4:
            regime = "mean_reverting"
            desc = "Mercado em reversão à média. Favorece estratégias contrárias."
            confidence = min(1.0, (0.5 - hurst) * 2)
        else:
            regime = "random_walk"
            desc = "Mercado sem direção clara. Alta incerteza."
            confidence = max(0.0, 1 - abs(hurst - 0.5) * 2)

        return MarketRegime(
            regime_type=regime,
            hurst_exponent=float(hurst),
            entropy=entropy_last,
            confidence=float(confidence),
            description=desc,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/ohlcv/{symbol}")
async def get_ohlcv_data(
    symbol: str,
    interval: str = "1h",
    limit: int = Query(500, le=1000, description="Max 1000 candles"),
):
    """
    Retorna dados OHLCV para gráficos.

    Formato compatível com TradingView/Lightweight Charts.
    """
    try:
        fetcher = BybitDataFetcher()
        loop = asyncio.get_event_loop()
        days_approx = max(1, limit // 24)

        def _fetch():
            return fetcher.fetch_data_for_mining(
                symbol=symbol,
                interval=interval,
                days=days_approx,
            )

        data, prices, timestamps = await loop.run_in_executor(None, _fetch)

        ohlcv = []
        n = len(prices)
        for i in range(n):
            ts = timestamps[i]
            t = int(ts.timestamp()) if hasattr(ts, "timestamp") else int(i)
            ohlcv.append({
                "time": t,
                "open": float(data["open"][i]),
                "high": float(data["high"][i]),
                "low": float(data["low"][i]),
                "close": float(data["close"][i]),
                "volume": float(data["volume"][i]),
            })

        return {
            "symbol": symbol,
            "interval": interval,
            "data": ohlcv[-limit:],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/symbols")
async def list_symbols():
    """Lista símbolos disponíveis na Bybit."""
    try:
        fetcher = BybitDataFetcher()
        symbols = fetcher.get_symbols_list()
        return {"symbols": symbols[:50]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/cache/{symbol}/{interval}")
async def get_cached_meta(symbol: str, interval: str, days: int = 180):
    """Retorna metadados do cache (se existir)."""
    try:
        from CryptoQuant.data_engine.data_cache import get_data_cache
        cache = get_data_cache()
        loaded = cache.load(symbol, interval, days)
        if loaded is None:
            return {"cached": False}
        data, prices, timestamps = loaded
        return {"cached": True, "n_candles": len(prices)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
