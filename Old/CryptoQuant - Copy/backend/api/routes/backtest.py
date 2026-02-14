"""
API Routes - Backtest

Endpoints para execução e métricas de backtest.
Supports database persistence and multiple strategy templates.
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
import json
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from database import get_db, crud, schemas

router = APIRouter()


class BacktestRequest(BaseModel):
    symbol: str = "BTCUSDT"
    interval: str = "1h"
    days: int = 180
    strategy: str = "sma_cross"  # sma_cross, rsi, macd, bollinger
    # SMA params
    fast_period: int = 10
    slow_period: int = 30
    # RSI params
    rsi_period: int = 14
    rsi_overbought: int = 70
    rsi_oversold: int = 30
    # MACD params
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    # Bollinger params
    bb_period: int = 20
    bb_std: float = 2.0
    fees: float = 0.001
    save_to_db: bool = False  # Save results to database
    strategy_id: Optional[int] = None  # Link to strategy (if evolved)


@router.post("/run")
async def run_backtest(req: BacktestRequest, db: AsyncSession = Depends(get_db)):
    """
    Executa backtest com dados em cache ou Bybit.
    Suporta múltiplas estratégias: SMA, RSI, MACD, Bollinger Bands.

    Returns:
        Backtest metrics and optionally saves to database
    """
    try:
        from CryptoQuant.data_engine import BybitDataFetcher
        from CryptoQuant.data_engine.data_cache import get_data_cache
        from CryptoQuant.simulation.fast_backtester import fast_backtest
        import numpy as np

        # Load data
        cache = get_data_cache()
        data, prices, timestamps = cache.load(req.symbol, req.interval, req.days)
        if data is None:
            fetcher = BybitDataFetcher()
            data, prices, timestamps = fetcher.fetch_data_for_mining(
                symbol=req.symbol, interval=req.interval, days=req.days
            )
            cache.save(req.symbol, req.interval, req.days, data, prices, timestamps)

        prices = np.asarray(prices, dtype=float)
        close = data["close"]

        # Generate signals based on strategy
        if req.strategy == "sma_cross":
            fast = req.fast_period
            slow = req.slow_period
            if len(close) < slow + 1:
                raise HTTPException(status_code=400, detail="Dados insuficientes para SMA")

            sma_fast = np.convolve(close, np.ones(fast) / fast, mode="same")
            sma_slow = np.convolve(close, np.ones(slow) / slow, mode="same")
            entries = (sma_fast > sma_slow).astype(bool)
            exits = np.roll(entries, 10)
            exits[:10] = False

        elif req.strategy == "rsi":
            period = req.rsi_period
            if len(close) < period + 1:
                raise HTTPException(status_code=400, detail="Dados insuficientes para RSI")

            # Calculate RSI
            delta = np.diff(close, prepend=close[0])
            gain = np.where(delta > 0, delta, 0)
            loss = np.where(delta < 0, -delta, 0)

            avg_gain = np.convolve(gain, np.ones(period) / period, mode="same")
            avg_loss = np.convolve(loss, np.ones(period) / period, mode="same")

            rs = avg_gain / (avg_loss + 1e-10)
            rsi = 100 - (100 / (1 + rs))

            # Generate signals
            entries = rsi < req.rsi_oversold
            exits = rsi > req.rsi_overbought

        elif req.strategy == "macd":
            fast = req.macd_fast
            slow = req.macd_slow
            signal = req.macd_signal

            if len(close) < slow + signal:
                raise HTTPException(status_code=400, detail="Dados insuficientes para MACD")

            # Calculate MACD
            ema_fast = pd.Series(close).ewm(span=fast, adjust=False).mean().values
            ema_slow = pd.Series(close).ewm(span=slow, adjust=False).mean().values
            macd_line = ema_fast - ema_slow
            signal_line = pd.Series(macd_line).ewm(span=signal, adjust=False).mean().values

            # Generate signals
            entries = (macd_line > signal_line).astype(bool)
            exits = (macd_line < signal_line).astype(bool)

        elif req.strategy == "bollinger":
            period = req.bb_period
            std_mult = req.bb_std

            if len(close) < period + 1:
                raise HTTPException(status_code=400, detail="Dados insuficientes para Bollinger")

            # Calculate Bollinger Bands
            sma = np.convolve(close, np.ones(period) / period, mode="same")
            rolling_std = pd.Series(close).rolling(period).std().fillna(0).values

            upper_band = sma + (rolling_std * std_mult)
            lower_band = sma - (rolling_std * std_mult)

            # Generate signals (mean reversion)
            entries = close < lower_band  # Buy at lower band
            exits = close > upper_band  # Sell at upper band

        else:
            raise HTTPException(status_code=400, detail=f"Unknown strategy: {req.strategy}")

        # Run backtest
        metrics = fast_backtest(prices, entries, exits, fees=req.fees)

        # Prepare result
        result = {
            "sharpe_ratio": float(metrics.sharpe_ratio),
            "total_return": float(metrics.total_return),
            "max_drawdown": float(metrics.max_drawdown),
            "win_rate": float(metrics.win_rate),
            "num_trades": int(metrics.num_trades),
            "symbol": req.symbol,
            "interval": req.interval,
            "strategy": req.strategy,
            "n_bars": len(prices),
        }

        # Save to database if requested
        if req.save_to_db:
            # Calculate date range
            start_date = datetime.fromtimestamp(timestamps[0])
            end_date = datetime.fromtimestamp(timestamps[-1])

            # Prepare backtest data
            backtest_create = schemas.BacktestCreate(
                strategy_id=req.strategy_id or 0,  # 0 for template strategies
                symbol=req.symbol,
                timeframe=req.interval,
                start_date=start_date,
                end_date=end_date,
                initial_capital=10000.0,
            )

            result_data = {
                "sharpe_ratio": metrics.sharpe_ratio,
                "total_return": metrics.total_return,
                "max_drawdown": metrics.max_drawdown,
                "win_rate": metrics.win_rate,
                "total_trades": metrics.num_trades,
                "equity_curve": [],  # TODO: Get from backtester
                "trade_log": [],  # TODO: Get from backtester
            }

            db_backtest = await crud.create_backtest(db, backtest_create, result_data)
            result["backtest_id"] = db_backtest.id
            result["saved_to_db"] = True

        return result

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/strategies")
async def list_strategy_presets():
    """
    Lista presets de estratégia disponíveis para backtest.

    Templates:
    - SMA Crossover: Classic moving average crossover
    - RSI: RSI overbought/oversold strategy
    - MACD: MACD crossover strategy
    - Bollinger Bands: Mean reversion strategy
    """
    return {
        "strategies": [
            {
                "id": "sma_cross",
                "name": "SMA Crossover",
                "description": "Buy when fast SMA crosses above slow SMA, sell on opposite",
                "params": ["fast_period", "slow_period"],
            },
            {
                "id": "rsi",
                "name": "RSI Strategy",
                "description": "Buy when RSI < oversold, sell when RSI > overbought",
                "params": ["rsi_period", "rsi_overbought", "rsi_oversold"],
            },
            {
                "id": "macd",
                "name": "MACD Crossover",
                "description": "Buy when MACD line crosses above signal line",
                "params": ["macd_fast", "macd_slow", "macd_signal"],
            },
            {
                "id": "bollinger",
                "name": "Bollinger Bands",
                "description": "Buy when price touches lower band, sell at upper band",
                "params": ["bb_period", "bb_std"],
            },
        ]
    }


@router.get("/backtests", response_model=List[schemas.Backtest])
async def list_backtests(
    strategy_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    """
    List saved backtests.

    Filters:
    - strategy_id: Filter by strategy
    """
    if strategy_id:
        backtests = await crud.get_backtests_by_strategy(db, strategy_id)
    else:
        backtests = await crud.get_backtests(db, skip, limit)

    return backtests


@router.get("/backtests/{backtest_id}", response_model=schemas.Backtest)
async def get_backtest(backtest_id: int, db: AsyncSession = Depends(get_db)):
    """Get a specific backtest by ID"""
    backtest = await crud.get_backtest(db, backtest_id)
    if not backtest:
        raise HTTPException(status_code=404, detail="Backtest not found")
    return backtest


@router.delete("/backtests/{backtest_id}")
async def delete_backtest(backtest_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a backtest"""
    from sqlalchemy import delete as sql_delete
    from database.models import Backtest

    result = await db.execute(sql_delete(Backtest).where(Backtest.id == backtest_id))
    await db.commit()

    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Backtest not found")

    return {"message": "Backtest deleted successfully"}
