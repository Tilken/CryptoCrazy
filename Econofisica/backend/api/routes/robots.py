"""
Rotas CRUD de robôs + controle (start/stop/pause).
"""
import asyncio
import logging
from typing import Dict, List, Optional
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from backend.database.db import get_db
from backend.database.models import RobotModel, TradeModel, RobotLogModel, TradeScoreHistory
from backend.core import robot_runner
from backend.config.settings import encrypt_api_key, decrypt_api_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/robots", tags=["robots"])

# SEC-03: per-robot asyncio locks to serialize start/stop/pause decisions.
# Without these, two concurrent POST /start requests for the same robot_id
# can both observe `status == "stopped"` and both call `robot_runner.start_robot`,
# creating ghost/duplicate tasks.
_control_locks: Dict[str, asyncio.Lock] = {}


def _get_control_lock(robot_id: str) -> asyncio.Lock:
    """Get or create a per-robot lock for start/stop/pause serialization."""
    lock = _control_locks.get(robot_id)
    if lock is None:
        lock = asyncio.Lock()
        _control_locks[robot_id] = lock
    return lock


# ── Schemas Pydantic ──────────────────────────────────────────────────────────

class RobotCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    symbol: str = Field(..., examples=["BTCUSDT"])
    timeframe: str = Field("15m", examples=["1m", "5m", "15m", "1h", "4h", "1d"])
    strategy: str = Field("combined", examples=["combined", "kalman_fair", "regime_filter"])
    strategy_params: dict = Field(default_factory=dict)

    position_size: float = Field(100.0, gt=0)
    position_size_type: str = Field("fixed", examples=["fixed", "percent"])
    stop_loss_pct: float = Field(2.0, ge=0, le=100)
    take_profit_pct: float = Field(4.0, ge=0, le=100)
    max_daily_drawdown_pct: float = Field(5.0, ge=0, le=100)
    max_drawdown_pct: float = Field(15.0, ge=0, le=100)

    mode: str = Field("paper", examples=["paper", "real"])
    capital_initial: float = Field(1000.0, gt=0)
    bybit_api_key: Optional[str] = None
    bybit_api_secret: Optional[str] = None
    
    # Ensemble
    ensemble_mode: bool = False
    ensemble_genomes: Optional[List[dict]] = None


class RobotUpdate(BaseModel):
    name: Optional[str] = None
    strategy_params: Optional[dict] = None
    position_size: Optional[float] = None
    position_size_type: Optional[str] = None
    stop_loss_pct: Optional[float] = None
    take_profit_pct: Optional[float] = None
    max_daily_drawdown_pct: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    bybit_api_key: Optional[str] = None
    bybit_api_secret: Optional[str] = None
    ensemble_mode: Optional[bool] = None
    ensemble_genomes: Optional[List[dict]] = None


class RobotResponse(BaseModel):
    id: str
    name: str
    symbol: str
    timeframe: str
    strategy: str
    strategy_params: dict
    position_size: float
    position_size_type: str
    stop_loss_pct: float
    take_profit_pct: float
    max_daily_drawdown_pct: float
    max_drawdown_pct: float
    mode: str
    status: str
    capital_initial: float
    capital_current: float
    ensemble_mode: bool
    ensemble_genomes: Optional[List[dict]] = None
    created_at: datetime

    # Dados em tempo real (injetados se robô estiver ativo)
    realtime_stats: Optional[dict] = None

    model_config = {"from_attributes": True}


# ── Helper para salvar trade no banco ────────────────────────────────────────

async def _db_save_trade(
    robot_id: str,
    trade: dict,
    capital_current: float,
    *,
    score_record: Optional[dict] = None,
    outcome_update: Optional[dict] = None,
):
    """
    Callback passado ao robot_runner para persistir trades e scores.

    score_record: ao abrir posição, dict com action, p_win, feature_json,
                  contributions_json, regime, regime_confidence, trade_id.
    outcome_update: ao fechar posição, dict com trade_id, outcome (0|1), pnl.
    """
    from backend.database.db import AsyncSessionLocal
    from backend.database.models import TradeModel, RobotModel, TradeScoreHistory
    from sqlalchemy import update

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
        robot = result.scalar_one_or_none()
        if not robot:
            # SEC-04: robot was deleted but the runner task is still alive.
            # Skip persistence — do not create orphan TradeModel rows with
            # empty symbol that would confuse downstream queries.
            logger.error(
                "[_db_save_trade] robot_id=%s not found in DB — runner task is stale. "
                "Skipping trade persistence (trade_id=%s).",
                robot_id, trade.get("id"),
            )
            return

        robot.capital_current = capital_current
        robot.updated_at = datetime.now(timezone.utc)

        # Salva trade se for fechamento (type != "open" e tem entry_price)
        if trade.get("type") != "open" and trade.get("entry_price"):
            db_trade = TradeModel(
                id=trade.get("id"),
                robot_id=robot_id,
                symbol=robot.symbol,
                direction=trade.get("direction", ""),
                entry_price=trade.get("entry_price", 0),
                exit_price=trade.get("exit_price"),
                quantity=trade.get("quantity", 0),
                entry_time=datetime.fromisoformat(trade["entry_time"]) if trade.get("entry_time") else None,
                exit_time=datetime.fromisoformat(trade["exit_time"]) if trade.get("exit_time") else None,
                pnl=trade.get("pnl", 0),
                pnl_pct=trade.get("pnl_pct", 0),
                status="closed",
                exit_reason=trade.get("exit_reason"),
            )
            db.add(db_trade)

        # Persiste score ao abrir posição (robot já garantido non-None pelo early-return acima)
        if score_record:
            row = TradeScoreHistory(
                robot_id=robot_id,
                symbol=robot.symbol,
                action=score_record.get("action", "buy"),
                p_win=score_record.get("p_win", 0.5),
                feature_json=score_record.get("feature_json") or {},
                contributions_json=score_record.get("contributions_json") or {},
                regime=score_record.get("regime"),
                regime_confidence=score_record.get("regime_confidence"),
                trade_id=score_record.get("trade_id"),
            )
            db.add(row)

        # Atualiza outcome ao fechar posição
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


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/", response_model=List[RobotResponse])
async def list_robots(db: AsyncSession = Depends(get_db)):
    """Lista todos os robôs."""
    result = await db.execute(select(RobotModel).order_by(RobotModel.created_at.desc()))
    robots = result.scalars().all()

    response = []
    for r in robots:
        data = RobotResponse.model_validate(r)
        # Injeta stats em tempo real se ativo
        if r.status == "active":
            stats = robot_runner.get_robot_stats(r.id)
            if stats:
                data.realtime_stats = stats
        response.append(data)
    return response


@router.post("/", response_model=RobotResponse, status_code=status.HTTP_201_CREATED)
async def create_robot(payload: RobotCreate, db: AsyncSession = Depends(get_db)):
    """Cria um novo robô (Single ou Ensemble)."""
    from backend.config.settings import encrypt_api_key
    robot = RobotModel(
        name=payload.name,
        symbol=payload.symbol.upper(),
        timeframe=payload.timeframe,
        strategy=payload.strategy,
        strategy_params=payload.strategy_params,
        position_size=payload.position_size,
        position_size_type=payload.position_size_type,
        stop_loss_pct=payload.stop_loss_pct,
        take_profit_pct=payload.take_profit_pct,
        max_daily_drawdown_pct=payload.max_daily_drawdown_pct,
        max_drawdown_pct=payload.max_drawdown_pct,
        mode=payload.mode,
        capital_initial=payload.capital_initial,
        capital_current=payload.capital_initial,
        bybit_api_key=encrypt_api_key(payload.bybit_api_key) if payload.bybit_api_key else None,
        bybit_api_secret=encrypt_api_key(payload.bybit_api_secret) if payload.bybit_api_secret else None,
        ensemble_mode=payload.ensemble_mode,
        ensemble_genomes=payload.ensemble_genomes,
        status="stopped",
    )
    db.add(robot)
    await db.commit()
    await db.refresh(robot)
    return RobotResponse.model_validate(robot)


@router.get("/{robot_id}", response_model=RobotResponse)
async def get_robot(robot_id: str, db: AsyncSession = Depends(get_db)):
    """Retorna detalhes de um robô."""
    result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
    robot = result.scalar_one_or_none()
    if not robot:
        raise HTTPException(status_code=404, detail="Robô não encontrado")

    data = RobotResponse.model_validate(robot)
    stats = robot_runner.get_robot_stats(robot_id)
    if stats:
        data.realtime_stats = stats
    return data


@router.put("/{robot_id}", response_model=RobotResponse)
async def update_robot(robot_id: str, payload: RobotUpdate, db: AsyncSession = Depends(get_db)):
    """Atualiza configuração de um robô (apenas quando parado)."""
    result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
    robot = result.scalar_one_or_none()
    if not robot:
        raise HTTPException(status_code=404, detail="Robô não encontrado")
    if robot.status == "active":
        raise HTTPException(status_code=400, detail="Pare o robô antes de editar")

    for field, value in payload.model_dump(exclude_none=True).items():
        if field in ("bybit_api_key", "bybit_api_secret") and value:
            value = encrypt_api_key(value)
        setattr(robot, field, value)
    robot.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(robot)
    return RobotResponse.model_validate(robot)


@router.delete("/{robot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_robot(robot_id: str, db: AsyncSession = Depends(get_db)):
    """Remove um robô e seus trades."""
    result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
    robot = result.scalar_one_or_none()
    if not robot:
        raise HTTPException(status_code=404, detail="Robô não encontrado")
    if robot.status == "active":
        robot_runner.stop_robot(robot_id)

    await db.execute(delete(TradeScoreHistory).where(TradeScoreHistory.robot_id == robot_id))
    await db.execute(delete(TradeModel).where(TradeModel.robot_id == robot_id))
    await db.execute(delete(RobotLogModel).where(RobotLogModel.robot_id == robot_id))
    await db.delete(robot)
    await db.commit()


# ── Controle de Execução ──────────────────────────────────────────────────────

@router.post("/{robot_id}/start")
async def start_robot(robot_id: str, db: AsyncSession = Depends(get_db)):
    """Inicia um robô. SEC-03: serializado por robot_id para evitar races."""
    async with _get_control_lock(robot_id):
        result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
        robot = result.scalar_one_or_none()
        if not robot:
            raise HTTPException(status_code=404, detail="Robô não encontrado")
        if robot.status == "active":
            return {"message": "Robô já está ativo"}

        # Double-check against runner state (belt-and-suspenders): if the task
        # is already registered there, our DB snapshot was stale.
        if robot_id in robot_runner._running_robots and not robot_runner._running_robots[robot_id]["task"].done():
            logger.warning("start_robot: robot %s already running in runner; syncing DB status", robot_id)
            robot.status = "active"
            robot.updated_at = datetime.now(timezone.utc)
            await db.commit()
            return {"message": "Robô já está ativo (sincronizado)"}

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
            "mode": robot.mode,
            "capital_initial": robot.capital_initial,
            "capital_current": robot.capital_current,
            "bybit_api_key": decrypt_api_key(robot.bybit_api_key) if robot.bybit_api_key else None,
            "bybit_api_secret": decrypt_api_key(robot.bybit_api_secret) if robot.bybit_api_secret else None,
            "ensemble_mode": robot.ensemble_mode or False,
            "ensemble_genomes": robot.ensemble_genomes or [],
        }

        started = robot_runner.start_robot(config, _db_save_trade)
        if not started:
            raise HTTPException(status_code=500, detail="Falha ao iniciar robô")

        robot.status = "active"
        robot.updated_at = datetime.now(timezone.utc)
        await db.commit()

        return {"message": f"Robô {robot.name} iniciado com sucesso"}


@router.post("/{robot_id}/stop")
async def stop_robot(robot_id: str, db: AsyncSession = Depends(get_db)):
    """Para um robô. SEC-03: serializado por robot_id."""
    async with _get_control_lock(robot_id):
        result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
        robot = result.scalar_one_or_none()
        if not robot:
            raise HTTPException(status_code=404, detail="Robô não encontrado")

        robot_runner.stop_robot(robot_id)
        robot.status = "stopped"
        robot.updated_at = datetime.now(timezone.utc)
        await db.commit()

        return {"message": f"Robô {robot.name} parado"}


@router.post("/{robot_id}/pause")
async def pause_robot(robot_id: str, db: AsyncSession = Depends(get_db)):
    """Pausa um robô (mantém posição aberta). SEC-03: serializado por robot_id."""
    async with _get_control_lock(robot_id):
        result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
        robot = result.scalar_one_or_none()
        if not robot:
            raise HTTPException(status_code=404, detail="Robô não encontrado")

        robot_runner.pause_robot(robot_id)
        robot.status = "paused"
        robot.updated_at = datetime.now(timezone.utc)
        await db.commit()

        return {"message": f"Robô {robot.name} pausado"}


# ── Kill-Switch Global ────────────────────────────────────────────────────────

@router.post("/kill-switch", status_code=200)
async def kill_switch(db: AsyncSession = Depends(get_db)):
    """
    KILL-SWITCH: para TODOS os robos imediatamente.

    Uso de emergencia — para todos os loops de trading ativos
    e atualiza status no banco para 'stopped'.
    """
    # stop_all_robots já sincroniza DB internamente (Fix C). Mantemos esta
    # rota como wrapper de API para chamadas manuais.
    stopped_ids = await robot_runner.stop_all_robots()
    logger.warning(f"KILL-SWITCH ativado: {len(stopped_ids)} robos parados")
    return {
        "message": f"Kill-switch ativado: {len(stopped_ids)} robôs parados",
        "stopped_robots": stopped_ids,
    }


# ── Circuit Breaker ───────────────────────────────────────────────────────────

@router.get("/{robot_id}/circuit-breaker")
async def get_circuit_breaker(robot_id: str, db: AsyncSession = Depends(get_db)):
    """Retorna o status atual do circuit breaker de um robo."""
    result = await db.execute(select(RobotModel).where(RobotModel.id == robot_id))
    robot = result.scalar_one_or_none()
    if not robot:
        raise HTTPException(status_code=404, detail="Robo nao encontrado")

    cb = robot_runner.get_robot_circuit_breaker(robot_id)
    if cb is None:
        # Robot not running — return NORMAL with static data
        return {
            "tier": "NORMAL",
            "position_scale": 1.0,
            "can_open_new": True,
            "must_close_all": False,
            "reason": "Robo inativo",
            "capital_initial": robot.capital_initial,
            "capital_current": robot.capital_current,
            "daily_pnl": 0.0,
        }
    return cb


# ── Strategy Health / Decay ───────────────────────────────────────────────────

@router.get("/{robot_id}/health")
async def get_robot_health(robot_id: str):
    """Returns strategy health/decay report."""
    state = robot_runner._running_robots.get(robot_id)
    if not state or "decay_detector" not in state:
        raise HTTPException(404, "Robot not found or no decay detector")

    report = state["decay_detector"].evaluate()
    return {
        "robot_id": robot_id,
        "status": report.status.value,
        "cusum": {
            "signal": report.cusum_signal,
            "value": round(report.cusum_value, 4),
            "threshold": report.cusum_threshold,
        },
        "sortino": {
            "rolling": round(report.rolling_sortino, 4),
            "baseline": round(report.sortino_baseline, 4),
            "zscore": round(report.sortino_zscore, 4),
        },
        "drawdown": {
            "current_pct": round(report.current_drawdown_pct, 2),
            "max_backtest_pct": round(report.max_backtest_dd_pct, 2),
            "breach": report.dd_breach,
        },
        "trade_frequency": {
            "current_per_day": round(report.trade_frequency, 2),
            "expected_per_day": round(report.expected_frequency, 2),
            "ratio": round(report.frequency_ratio, 2),
        },
        "time_to_decay": report.time_to_decay,
        "reason": report.reason,
        "recommendations": report.recommendations,
        "timestamp": report.timestamp.isoformat(),
    }


# ── Slippage Report ──────────────────────────────────────────────────────────

@router.get("/{robot_id}/slippage-report")
async def get_slippage_report(robot_id: str):
    """Returns execution quality metrics for a running robot."""
    state = robot_runner._running_robots.get(robot_id)
    if not state:
        raise HTTPException(404, "Robot not running")

    executor = state.get("executor")
    if not executor:
        raise HTTPException(404, "No executor found")

    report = executor.get_slippage_report()
    report["robot_id"] = robot_id
    return report


# ── Trades e Logs ─────────────────────────────────────────────────────────────

@router.get("/{robot_id}/trades")
async def get_robot_trades(robot_id: str, limit: int = 100, db: AsyncSession = Depends(get_db)):
    """Retorna o histórico de trades de um robô."""
    result = await db.execute(
        select(TradeModel)
        .where(TradeModel.robot_id == robot_id)
        .order_by(TradeModel.entry_time.desc())
        .limit(limit)
    )
    trades = result.scalars().all()
    return [
        {
            "id": t.id,
            "direction": t.direction,
            "entry_price": t.entry_price,
            "exit_price": t.exit_price,
            "quantity": t.quantity,
            "entry_time": t.entry_time.isoformat() if t.entry_time else None,
            "exit_time": t.exit_time.isoformat() if t.exit_time else None,
            "pnl": t.pnl,
            "pnl_pct": t.pnl_pct,
            "status": t.status,
            "exit_reason": t.exit_reason,
        }
        for t in trades
    ]


@router.get("/{robot_id}/logs")
async def get_robot_logs(robot_id: str, limit: int = 100, db: AsyncSession = Depends(get_db)):
    """Retorna logs recentes de um robô."""
    result = await db.execute(
        select(RobotLogModel)
        .where(RobotLogModel.robot_id == robot_id)
        .order_by(RobotLogModel.timestamp.desc())
        .limit(limit)
    )
    logs = result.scalars().all()
    return [
        {
            "id": l.id,
            "timestamp": l.timestamp.isoformat(),
            "level": l.level,
            "message": l.message,
        }
        for l in logs
    ]
