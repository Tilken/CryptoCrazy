"""
API Routes - Validation (Walk-Forward, etc.)
"""

import json
import pickle

from paths import setup_paths
setup_paths()

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional, List
import numpy as np

from database import get_db, crud
from database.market_data_cache import download_and_cache_historical_data

router = APIRouter()


class WalkForwardRequest(BaseModel):
    strategy_id: int
    symbol: Optional[str] = None
    interval: Optional[str] = None
    days: int = 180
    n_periods: int = 10
    is_ratio: float = 0.7
    anchored: bool = False
    fees: float = 0.001
    min_trades: int = 5


@router.post("/walk-forward")
async def run_walk_forward(req: WalkForwardRequest, db: AsyncSession = Depends(get_db)):
    """
    Executa validação Walk-Forward para uma estratégia salva.
    Divide o histórico em N janelas, roda backtest OOS em cada uma e retorna métricas agregadas.
    """
    try:
        strategy = await crud.get_strategy(db, req.strategy_id)
        if not strategy:
            raise HTTPException(status_code=404, detail=f"Strategy {req.strategy_id} not found")

        symbol = strategy.symbol or req.symbol or "BTCUSDT"
        interval = strategy.timeframe or req.interval or "1h"
        days = req.days

        # Use unified SQLite cache (same as evolution)
        data, prices, timestamps, _issues = await download_and_cache_historical_data(
            symbol=symbol, interval=interval, days=days
        )

        prices = np.asarray(prices, dtype=float)
        if isinstance(data, np.ndarray):
            data_dict = {
                "open": data[:, 0],
                "high": data[:, 1],
                "low": data[:, 2],
                "close": data[:, 3],
                "volume": data[:, 4] if data.shape[1] > 4 else np.ones(len(prices)),
            }
        else:
            data_dict = dict(data)

        # Indicators from strategy metadata (same as backtest)
        indicators_config = []
        if strategy.metadata:
            try:
                meta = json.loads(strategy.metadata)
                indicators_config = meta.get("indicators_config") or []
            except Exception:
                pass
        if indicators_config:
            try:
                from CryptoQuant.indicators import create_features_from_indicators
                data_dict = create_features_from_indicators(data_dict, indicators_config)
            except Exception:
                pass

        # Load genome and compile
        genome_bytes = bytes.fromhex(strategy.expression)
        genome = pickle.loads(genome_bytes)
        from CryptoQuant.genome import create_primitive_set, compile_to_numba
        pset = create_primitive_set(include_physics=True, include_technical=True)
        strategy_func = compile_to_numba(genome, pset)

        # Run walk-forward
        from CryptoQuant.validation.walk_forward import run_walk_forward_matrix

        wf_result = run_walk_forward_matrix(
            strategy_func=strategy_func,
            data=data_dict,
            prices=prices,
            n_periods=req.n_periods,
            is_ratio=req.is_ratio,
            anchored=req.anchored,
            fees=req.fees,
            min_trades=req.min_trades,
        )

        out = wf_result.to_dict()
        out["strategy_id"] = req.strategy_id
        out["symbol"] = symbol
        out["interval"] = interval
        out["n_bars"] = len(prices)

        # Cumulative OOS return (compound)
        oos_returns = [p.get("oos_return", 0) for p in out.get("periods", [])]
        if oos_returns:
            compound = float(np.prod([1 + r for r in oos_returns]) - 1.0)
            out["total_oos_return_compound"] = compound
        else:
            out["total_oos_return_compound"] = 0.0

        # Simple equity curve: [1, 1+r1, (1+r1)(1+r2), ...]
        equity = 1.0
        equity_curve = [1.0]
        for r in oos_returns:
            equity *= 1 + r
            equity_curve.append(equity)
        out["equity_curve_oos"] = equity_curve

        return out

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
