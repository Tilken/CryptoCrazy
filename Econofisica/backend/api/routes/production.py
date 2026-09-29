"""
Alpha Factory — API routes for the production pipeline.

Endpoints:
  POST /production/factory/run      — Launch full pipeline (evolve → validate → portfolio)
  GET  /production/factory/status   — Poll pipeline progress
  POST /production/factory/deploy   — Deploy result as saved portfolio + optional shadow robots
"""
import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.database.db import get_db
from backend.database.models import RobotModel, SavedPortfolioModel
from backend.evolution.production_pipeline import (
    run_factory,
    get_factory_status,
    deploy_factory_result,
    _serialize_factory_status,
)
from backend.evolution.core.genome import StrategyGenome
from backend.core import robot_runner
from backend.config.settings import decrypt_api_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/production", tags=["production"])


# ── Schemas ──────────────────────────────────────────────────────────────────

class FactoryRunRequest(BaseModel):
    symbols: List[str] = Field(..., min_length=1)
    top_n: int = Field(5, ge=1, le=20)
    days: int = Field(360, ge=30, le=730)
    method: str = Field("risk_parity")
    capital: float = Field(1000.0, gt=0)
    min_sharpe: float = Field(2.0, ge=0)
    min_trades: int = Field(30, ge=5)
    corr_threshold: float = Field(0.90, ge=0.5, le=1.0)


class FactoryDeployRequest(BaseModel):
    task_id: str
    portfolio_name: str = Field(..., min_length=1)
    start_shadow: bool = True


# ── Helpers ──────────────────────────────────────────────────────────────────

def _serialize(obj):
    """Recursively convert non-JSON-serializable types to native Python."""
    import numpy as np

    if obj is None:
        return None
    if isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_serialize(v) for v in obj]
    # Fallback — try str()
    try:
        return str(obj)
    except Exception:
        return repr(obj)


async def _db_save_trade(
    robot_id: str,
    trade: dict,
    capital_current: float,
    *,
    score_record: Optional[dict] = None,
    outcome_update: Optional[dict] = None,
):
    """Callback passed to robot_runner for persisting trades (mirrors robots.py)."""
    from backend.database.db import AsyncSessionLocal
    from backend.database.models import TradeModel, RobotModel, TradeScoreHistory
    from sqlalchemy import update

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
        robot_row = result.scalar_one_or_none()
        if robot_row:
            robot_row.capital_current = capital_current
            robot_row.updated_at = datetime.now(timezone.utc)

        if trade.get("type") != "open" and trade.get("entry_price"):
            db_trade = TradeModel(
                id=trade.get("id"),
                robot_id=robot_id,
                symbol=robot_row.symbol if robot_row else "",
                direction=trade.get("direction", ""),
                entry_price=trade.get("entry_price", 0),
                exit_price=trade.get("exit_price"),
                quantity=trade.get("quantity", 0),
                entry_time=(
                    datetime.fromisoformat(trade["entry_time"])
                    if trade.get("entry_time")
                    else None
                ),
                exit_time=(
                    datetime.fromisoformat(trade["exit_time"])
                    if trade.get("exit_time")
                    else None
                ),
                pnl=trade.get("pnl", 0),
                pnl_pct=trade.get("pnl_pct", 0),
                status="closed",
                exit_reason=trade.get("exit_reason"),
            )
            db.add(db_trade)

        if score_record and robot_row:
            row = TradeScoreHistory(
                robot_id=robot_id,
                symbol=robot_row.symbol,
                action=score_record.get("action", "buy"),
                p_win=score_record.get("p_win", 0.5),
                feature_json=score_record.get("feature_json") or {},
                contributions_json=score_record.get("contributions_json") or {},
                regime=score_record.get("regime"),
                regime_confidence=score_record.get("regime_confidence"),
                trade_id=score_record.get("trade_id"),
            )
            db.add(row)

        if outcome_update and outcome_update.get("trade_id") is not None:
            await db.execute(
                update(TradeScoreHistory)
                .where(
                    TradeScoreHistory.robot_id == robot_id,
                    TradeScoreHistory.trade_id == outcome_update["trade_id"],
                )
                .values(
                    outcome=outcome_update.get("outcome"),
                    pnl=outcome_update.get("pnl"),
                )
            )

        await db.commit()


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/factory/run")
async def factory_run(req: FactoryRunRequest, background_tasks: BackgroundTasks):
    """Launch the Alpha Factory pipeline in the background."""
    task_id = str(uuid.uuid4())
    symbols = [s.upper() for s in req.symbols]

    logger.info(
        "Factory run started: task_id=%s symbols=%s top_n=%d days=%d method=%s",
        task_id, symbols, req.top_n, req.days, req.method,
    )

    background_tasks.add_task(
        run_factory,
        task_id=task_id,
        symbols=symbols,
        top_n=req.top_n,
        days=req.days,
        method=req.method,
        capital=req.capital,
        min_sharpe=req.min_sharpe,
        min_trades=req.min_trades,
        corr_threshold=req.corr_threshold,
    )

    return {"task_id": task_id, "status": "started", "symbols": symbols}


@router.get("/factory/status/{task_id}")
async def factory_status(task_id: str):
    """Poll current Alpha Factory pipeline progress."""
    raw = get_factory_status(task_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="Task not found")

    return _serialize_factory_status(raw)


@router.post("/factory/deploy")
async def factory_deploy(
    req: FactoryDeployRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Deploy a completed factory result as a SavedPortfolio.
    Optionally create shadow (paper-mode) robots for each genome.
    """
    # 1. Get factory result (returns FactoryStatus dataclass)
    factory_state = get_factory_status(req.task_id)
    if factory_state is None:
        raise HTTPException(status_code=404, detail="Task not found")

    if factory_state.status != "done":
        raise HTTPException(
            status_code=400,
            detail=f"Pipeline not finished yet (status={factory_state.status}, stage={factory_state.current_stage})",
        )

    # 2. Call pipeline deploy helper (creates SavedPortfolio in DB)
    try:
        deploy_result = await deploy_factory_result(req.task_id, req.portfolio_name)
    except Exception as exc:
        logger.exception("deploy_factory_result failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))

    if not deploy_result:
        raise HTTPException(status_code=500, detail="Deploy returned empty result")

    # 3. Optionally create shadow robots
    robot_ids: List[str] = []
    if req.start_shadow:
        genome_ids = deploy_result.get("genome_ids", [])
        weights = deploy_result.get("weights", {})
        symbols = deploy_result.get("symbols", [])
        capital_total = deploy_result.get("capital", 1000.0) if "capital" in deploy_result else 1000.0

        # Get survivor genomes from factory state
        for c in factory_state.survivors:
            if c.genome_id not in genome_ids:
                continue
            symbol = c.symbol

            weight = float(weights.get(c.genome_id, weights.get(symbol, 0.0)))
            capital_robot = capital_total * weight if weight > 0 else capital_total / max(len(genome_ids), 1)

            try:
                genome_obj = StrategyGenome.from_dict(c.genome_dict)
                strategy_params = genome_obj.get_strategy_params()
            except Exception:
                strategy_params = c.genome_dict

            robot = RobotModel(
                id=str(uuid.uuid4()),
                name=f"{req.portfolio_name}_{symbol}",
                symbol=symbol.upper(),
                timeframe="1h",
                strategy="combined",
                strategy_params=strategy_params,
                mode="paper",
                capital_initial=round(capital_robot, 2),
                capital_current=round(capital_robot, 2),
                status="stopped",
            )
            db.add(robot)
            await db.flush()  # get robot.id

            # Build config dict (mirrors robots.py start_robot pattern)
            config = {
                "id": robot.id,
                "name": robot.name,
                "symbol": robot.symbol,
                "timeframe": robot.timeframe,
                "strategy": robot.strategy,
                "strategy_params": robot.strategy_params or {},
                "position_size": robot.position_size,
                "position_size_type": robot.position_size_type,
                "stop_loss_pct": robot.stop_loss_pct,
                "take_profit_pct": robot.take_profit_pct,
                "max_daily_drawdown_pct": robot.max_daily_drawdown_pct,
                "max_drawdown_pct": robot.max_drawdown_pct,
                "mode": "paper",
                "capital_initial": robot.capital_initial,
                "capital_current": robot.capital_current,
                "bybit_api_key": None,
                "bybit_api_secret": None,
                "ensemble_mode": False,
                "ensemble_genomes": [],
            }

            started = robot_runner.start_robot(config, _db_save_trade)
            if started:
                robot.status = "active"
                robot.updated_at = datetime.now(timezone.utc)

            robot_ids.append(robot.id)

        await db.commit()

    return _serialize({
        "portfolio_id": deploy_result.get("portfolio_id"),
        "portfolio_name": deploy_result.get("portfolio_name"),
        "genome_count": len(deploy_result.get("genome_ids", [])),
        "weights": deploy_result.get("weights", {}),
        "portfolio_sharpe": deploy_result.get("portfolio_sharpe", 0.0),
        "max_drawdown": deploy_result.get("max_drawdown", 0.0),
        "shadow_robots": robot_ids,
        "shadow_started": len(robot_ids) if req.start_shadow else 0,
    })
