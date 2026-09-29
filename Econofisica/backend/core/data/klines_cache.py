"""
Cache de candles OHLCV em SQLite.

Evita baixar os mesmos dados repetidas vezes (Evolution, backtest, etc.).
Conversão: dias → número de candles conforme o timeframe.
"""
import logging
from typing import Optional

import pandas as pd
from sqlalchemy import select, delete, and_
from sqlalchemy.dialects.sqlite import insert

from backend.database.db import AsyncSessionLocal
from backend.database.models import MarketDataCacheModel
from backend.core.execution.bybit_client import public_client

logger = logging.getLogger(__name__)

# Candles por dia por timeframe (1 dia = 24h)
CANDLES_PER_DAY = {
    "1m": 24 * 60,
    "5m": 24 * 12,
    "15m": 24 * 4,
    "30m": 24 * 2,
    "1h": 24,
    "4h": 6,
    "1d": 1,
}


def days_to_candle_limit(days: int, timeframe: str) -> int:
    """Converte dias em número de candles para o timeframe."""
    per_day = CANDLES_PER_DAY.get(timeframe, 24)
    return min(max(days * per_day, 1), 1000)  # Bybit máx 1000


async def get_klines_cached(
    symbol: str,
    timeframe: str,
    days: int,
    *,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """
    Obtém candles do cache ou da Bybit.

    - Se houver dados suficientes em cache (symbol + timeframe), retorna do cache.
    - Caso contrário, baixa da API, grava no cache e retorna.
    - Ordem: do mais antigo ao mais recente (como get_klines da Bybit).
    """
    symbol = symbol.upper()
    limit = days_to_candle_limit(days, timeframe)

    if not force_refresh:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(MarketDataCacheModel)
                .where(
                    and_(
                        MarketDataCacheModel.symbol == symbol,
                        MarketDataCacheModel.timeframe == timeframe,
                    )
                )
                .order_by(MarketDataCacheModel.timestamp.desc())
                .limit(limit)
            )
            rows = result.scalars().all()

        if len(rows) >= limit:
            # Cache hit: monta DataFrame do mais antigo ao mais recente
            rows_sorted = sorted(rows, key=lambda r: r.timestamp)
            df = pd.DataFrame(
                [
                    {
                        "timestamp": r.timestamp,
                        "open": r.open,
                        "high": r.high,
                        "low": r.low,
                        "close": r.close,
                        "volume": r.volume,
                    }
                    for r in rows_sorted
                ]
            )
            df["datetime"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
            df.set_index("datetime", inplace=True)
            logger.debug(f"Cache hit: {symbol} {timeframe} {len(df)} candles")
            return df

    # Cache miss ou insuficiente: busca da API
    df = await public_client.get_klines(
        symbol=symbol,
        interval=timeframe,
        limit=limit,
    )
    if df.empty:
        return df

    # Persiste no cache: substitui dados do par (symbol, timeframe)
    async with AsyncSessionLocal() as db:
        await db.execute(
            delete(MarketDataCacheModel).where(
                and_(
                    MarketDataCacheModel.symbol == symbol,
                    MarketDataCacheModel.timeframe == timeframe,
                )
            )
        )
        # Bulk insert with ON CONFLICT IGNORE (much faster than row-by-row)
        rows_data = [
            {
                "symbol": symbol,
                "timeframe": timeframe,
                "timestamp": int(row["timestamp"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row["volume"]),
            }
            for _, row in df.iterrows()
        ]
        if rows_data:
            stmt = insert(MarketDataCacheModel).values(rows_data).prefix_with("OR IGNORE")
            await db.execute(stmt)
        await db.commit()

    logger.debug(f"Cache atualizado: {symbol} {timeframe} {len(df)} candles")
    return df
