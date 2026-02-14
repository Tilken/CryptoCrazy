"""
Live Trading API Routes

Endpoints for live trading sessions with paper/real mode toggle.
Similar to MetaTrader 5 demo/live account system.

Features:
- Create live trading sessions (paper or real)
- Start/stop/pause sessions
- Monitor active trades
- Performance tracking
- Risk management
"""

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
from datetime import datetime
import uuid
import logging
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from database import get_db, crud, schemas, models

logger = logging.getLogger(__name__)

router = APIRouter()


# ============================================================================
# LIVE SESSION ENDPOINTS
# ============================================================================

@router.post("/sessions", response_model=schemas.LiveSession)
async def create_live_session(
    session: schemas.LiveSessionCreate, db: AsyncSession = Depends(get_db)
):
    """
    Create a new live trading session.

    Modes:
    - PAPER: Simulated trading with virtual capital
    - REAL: Live trading with real exchange connection

    Similar to MT5: PAPER = Demo Account, REAL = Live Account
    """
    # Check if session name already exists
    existing = await crud.get_live_session_by_name(db, session.name)
    if existing:
        raise HTTPException(status_code=400, detail="Session name already exists")

    # Validate strategies exist
    for strategy_id in session.strategy_ids:
        strategy = await crud.get_strategy(db, strategy_id)
        if not strategy:
            raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")

    # If real mode, validate API credentials
    if session.trading_mode == models.TradingMode.REAL:
        if not session.api_key or not session.api_secret:
            raise HTTPException(
                status_code=400, detail="API credentials required for REAL trading mode"
            )
        # TODO: Validate credentials with exchange

    # Create session
    db_session = await crud.create_live_session(db, session)

    logger.info(
        f"Created live session: {db_session.name} (mode: {db_session.trading_mode})"
    )

    return db_session


@router.get("/sessions", response_model=List[schemas.LiveSession])
async def list_live_sessions(
    status: Optional[models.SessionStatus] = None,
    skip: int = 0,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    """
    List all live trading sessions.

    Filters:
    - status: ACTIVE, PAUSED, STOPPED
    """
    sessions = await crud.get_live_sessions(db, status=status, skip=skip, limit=limit)
    return sessions


@router.get("/sessions/{session_id}", response_model=schemas.LiveSession)
async def get_live_session(session_id: int, db: AsyncSession = Depends(get_db)):
    """Get live session details by ID"""
    session = await crud.get_live_session(db, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.patch("/sessions/{session_id}", response_model=schemas.LiveSession)
async def update_live_session(
    session_id: int,
    session_update: schemas.LiveSessionUpdate,
    db: AsyncSession = Depends(get_db),
):
    """
    Update live session.

    Can update:
    - status: ACTIVE, PAUSED, STOPPED
    - current_capital (manual adjustment)
    - end_time
    """
    updated_session = await crud.update_live_session(db, session_id, session_update)
    if not updated_session:
        raise HTTPException(status_code=404, detail="Session not found")

    logger.info(f"Updated session {session_id}: {session_update}")
    return updated_session


@router.post("/sessions/{session_id}/start")
async def start_session(session_id: int, db: AsyncSession = Depends(get_db)):
    """
    Start a paused or stopped session.

    Changes status to ACTIVE.
    """
    session = await crud.get_live_session(db, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if session.status == models.SessionStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="Session already active")

    update = schemas.LiveSessionUpdate(status=models.SessionStatus.ACTIVE)
    updated = await crud.update_live_session(db, session_id, update)

    logger.info(f"Started session {session_id}")
    return {"message": "Session started", "session": updated}


@router.post("/sessions/{session_id}/pause")
async def pause_session(session_id: int, db: AsyncSession = Depends(get_db)):
    """
    Pause an active session.

    Stops new trades but keeps existing positions open.
    """
    session = await crud.get_live_session(db, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if session.status != models.SessionStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="Session not active")

    update = schemas.LiveSessionUpdate(status=models.SessionStatus.PAUSED)
    updated = await crud.update_live_session(db, session_id, update)

    logger.info(f"Paused session {session_id}")
    return {"message": "Session paused", "session": updated}


@router.post("/sessions/{session_id}/stop")
async def stop_session(session_id: int, db: AsyncSession = Depends(get_db)):
    """
    Stop a session completely.

    Closes all open positions and ends the session.
    """
    session = await crud.get_live_session(db, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    # Close all open trades for this session
    open_trades = await crud.get_trades(
        db, session_id=session_id, status=models.TradeStatus.OPEN
    )

    # TODO: Close trades with current market prices
    # For now, just log
    logger.info(f"Closing {len(open_trades)} open trades for session {session_id}")

    update = schemas.LiveSessionUpdate(
        status=models.SessionStatus.STOPPED, end_time=datetime.utcnow()
    )
    updated = await crud.update_live_session(db, session_id, update)

    logger.info(f"Stopped session {session_id}")
    return {
        "message": "Session stopped",
        "session": updated,
        "closed_trades": len(open_trades),
    }


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: int, db: AsyncSession = Depends(get_db)):
    """
    Delete a live session.

    Warning: This will also delete all associated trades!
    """
    success = await crud.delete_live_session(db, session_id)
    if not success:
        raise HTTPException(status_code=404, detail="Session not found")

    logger.info(f"Deleted session {session_id}")
    return {"message": "Session deleted successfully"}


# ============================================================================
# TRADE EXECUTION ENDPOINTS
# ============================================================================

@router.post("/sessions/{session_id}/trades", response_model=schemas.Trade)
async def open_trade(
    session_id: int, trade: schemas.TradeCreate, db: AsyncSession = Depends(get_db)
):
    """
    Open a new trade in a live session.

    For PAPER mode: Simulates order execution
    For REAL mode: Submits order to exchange

    Similar to MT5: Place Market Order
    """
    # Validate session exists and is active
    session = await crud.get_live_session(db, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if session.status != models.SessionStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="Session not active")

    # Validate strategy
    strategy = await crud.get_strategy(db, trade.strategy_id)
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    # Check position size limits
    position_value = trade.entry_price * trade.entry_size
    position_percent = position_value / session.current_capital

    if position_percent > session.max_position_size:
        raise HTTPException(
            status_code=400,
            detail=f"Position size ({position_percent:.2%}) exceeds limit ({session.max_position_size:.2%})",
        )

    # Generate trade ID
    trade_id = str(uuid.uuid4())

    # Create trade with session reference
    trade_data = schemas.TradeCreate(
        **trade.model_dump(),
        session_id=session_id,
        trading_mode=session.trading_mode,
    )

    # For REAL mode, submit order to exchange
    if session.trading_mode == models.TradingMode.REAL:
        # TODO: Implement exchange order submission
        # exchange_order = await submit_order_to_exchange(session, trade)
        # trade_data.exchange_order_id = exchange_order.order_id
        logger.warning("REAL mode trading not yet implemented. Simulating order...")

    # Create trade in database
    db_trade = await crud.create_trade(db, trade_data, trade_id)

    logger.info(
        f"Opened {trade.direction} trade {trade_id} for {trade.symbol} @ {trade.entry_price}"
    )

    return db_trade


@router.get("/sessions/{session_id}/trades", response_model=List[schemas.Trade])
async def list_session_trades(
    session_id: int,
    status: Optional[models.TradeStatus] = None,
    skip: int = 0,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    """
    List all trades for a session.

    Filters:
    - status: OPEN, CLOSED, CANCELLED
    """
    # Validate session exists
    session = await crud.get_live_session(db, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    trades = await crud.get_trades(
        db, session_id=session_id, status=status, skip=skip, limit=limit
    )
    return trades


@router.patch("/trades/{trade_id}/close", response_model=schemas.Trade)
async def close_trade(
    trade_id: str,
    exit_price: float,
    exit_reason: str = "manual",
    db: AsyncSession = Depends(get_db),
):
    """
    Close an open trade.

    For PAPER mode: Simulates order execution
    For REAL mode: Submits close order to exchange

    Similar to MT5: Close Position
    """
    # Get trade
    trade = await crud.get_trade(db, trade_id)
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")

    if trade.status != models.TradeStatus.OPEN:
        raise HTTPException(status_code=400, detail="Trade not open")

    # Get session to check trading mode
    session = await crud.get_live_session(db, trade.session_id)

    # For REAL mode, submit close order to exchange
    if session and session.trading_mode == models.TradingMode.REAL:
        # TODO: Implement exchange order submission
        logger.warning("REAL mode trading not yet implemented. Simulating close...")

    # Close trade and calculate P&L
    # Assume 0.075% fees (Bybit maker fee)
    fees = abs(exit_price * trade.entry_size) * 0.00075

    closed_trade = await crud.close_trade(
        db,
        trade_id=trade_id,
        exit_price=exit_price,
        exit_time=datetime.utcnow(),
        exit_reason=exit_reason,
        fees=fees,
    )

    if not closed_trade:
        raise HTTPException(status_code=500, detail="Failed to close trade")

    # Update session performance
    if session:
        is_win = closed_trade.net_pnl > 0
        await crud.update_session_performance(
            db, session.id, closed_trade.net_pnl, fees, is_win
        )

    logger.info(
        f"Closed trade {trade_id} | P&L: ${closed_trade.net_pnl:.2f} ({closed_trade.pnl_percent:.2f}%)"
    )

    return closed_trade


# ============================================================================
# MONITORING ENDPOINTS
# ============================================================================

@router.get("/sessions/{session_id}/summary")
async def get_session_summary(session_id: int, db: AsyncSession = Depends(get_db)):
    """
    Get session performance summary.

    Returns:
    - Current capital
    - Total P&L
    - Win rate
    - Active trades
    - Performance metrics
    """
    session = await crud.get_live_session(db, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    # Get open trades
    open_trades = await crud.get_trades(
        db, session_id=session_id, status=models.TradeStatus.OPEN
    )

    # Calculate metrics
    win_rate = (
        (session.winning_trades / session.total_trades * 100)
        if session.total_trades > 0
        else 0.0
    )

    total_return = (
        (session.current_capital - session.initial_capital) / session.initial_capital * 100
    )

    return {
        "session_id": session.id,
        "name": session.name,
        "trading_mode": session.trading_mode,
        "status": session.status,
        "initial_capital": session.initial_capital,
        "current_capital": session.current_capital,
        "total_pnl": session.total_pnl,
        "total_return_pct": total_return,
        "total_trades": session.total_trades,
        "win_rate": win_rate,
        "winning_trades": session.winning_trades,
        "losing_trades": session.losing_trades,
        "total_fees": session.total_fees,
        "open_positions": len(open_trades),
        "open_positions_list": [
            {
                "trade_id": t.trade_id,
                "symbol": t.symbol,
                "direction": t.direction,
                "entry_price": t.entry_price,
                "entry_size": t.entry_size,
                "entry_time": t.entry_time,
            }
            for t in open_trades
        ],
        "start_time": session.start_time,
        "end_time": session.end_time,
    }


@router.get("/dashboard/summary")
async def get_dashboard_summary(db: AsyncSession = Depends(get_db)):
    """
    Get overall dashboard summary.

    Returns:
    - Active sessions count
    - Total strategies
    - Recent performance
    - Active trades across all sessions
    """
    # Get active sessions
    active_sessions = await crud.get_live_sessions(
        db, status=models.SessionStatus.ACTIVE
    )

    # Get all strategies
    all_strategies = await crud.get_strategies(db, limit=1000)
    active_strategies = [s for s in all_strategies if s.is_active]

    # Get all open trades
    all_open_trades = await crud.get_trades(db, status=models.TradeStatus.OPEN, limit=1000)

    # Calculate aggregate metrics
    total_capital = sum(s.current_capital for s in active_sessions)
    total_pnl = sum(s.total_pnl for s in active_sessions)

    return {
        "active_sessions": len(active_sessions),
        "paused_sessions": len(
            await crud.get_live_sessions(db, status=models.SessionStatus.PAUSED)
        ),
        "total_strategies": len(all_strategies),
        "active_strategies": len(active_strategies),
        "validated_strategies": len([s for s in all_strategies if s.is_validated]),
        "total_capital": total_capital,
        "total_pnl": total_pnl,
        "open_positions": len(all_open_trades),
        "sessions": [
            {
                "id": s.id,
                "name": s.name,
                "trading_mode": s.trading_mode,
                "current_capital": s.current_capital,
                "total_pnl": s.total_pnl,
                "win_rate": (
                    (s.winning_trades / s.total_trades * 100) if s.total_trades > 0 else 0.0
                ),
            }
            for s in active_sessions
        ],
    }
