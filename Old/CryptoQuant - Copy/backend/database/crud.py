"""
CRUD Operations for CryptoQuant Database

Async database operations using SQLAlchemy 2.0+
"""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete, and_
from typing import List, Optional
from datetime import datetime
import json

from . import models, schemas


# ============================================================================
# STRATEGY CRUD
# ============================================================================

async def create_strategy(db: AsyncSession, strategy: schemas.StrategyCreate) -> models.Strategy:
    """Create a new strategy"""
    db_strategy = models.Strategy(**strategy.model_dump())
    db.add(db_strategy)
    await db.commit()
    await db.refresh(db_strategy)
    return db_strategy


async def get_strategy(db: AsyncSession, strategy_id: int) -> Optional[models.Strategy]:
    """Get strategy by ID"""
    result = await db.execute(select(models.Strategy).where(models.Strategy.id == strategy_id))
    return result.scalar_one_or_none()


async def get_strategy_by_name(db: AsyncSession, name: str) -> Optional[models.Strategy]:
    """Get strategy by name"""
    result = await db.execute(select(models.Strategy).where(models.Strategy.name == name))
    return result.scalar_one_or_none()


async def get_strategies(
    db: AsyncSession,
    skip: int = 0,
    limit: int = 100,
    active_only: bool = False,
    validated_only: bool = False,
) -> List[models.Strategy]:
    """Get list of strategies with filters"""
    query = select(models.Strategy)

    if active_only:
        query = query.where(models.Strategy.is_active == True)
    if validated_only:
        query = query.where(models.Strategy.is_validated == True)

    query = query.offset(skip).limit(limit).order_by(models.Strategy.created_at.desc())

    result = await db.execute(query)
    return result.scalars().all()


async def update_strategy(
    db: AsyncSession, strategy_id: int, strategy_update: schemas.StrategyUpdate
) -> Optional[models.Strategy]:
    """Update strategy"""
    db_strategy = await get_strategy(db, strategy_id)
    if not db_strategy:
        return None

    update_data = strategy_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_strategy, key, value)

    db_strategy.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(db_strategy)
    return db_strategy


async def delete_strategy(db: AsyncSession, strategy_id: int) -> bool:
    """Delete strategy"""
    result = await db.execute(delete(models.Strategy).where(models.Strategy.id == strategy_id))
    await db.commit()
    return result.rowcount > 0


# ============================================================================
# BACKTEST CRUD
# ============================================================================

async def create_backtest(db: AsyncSession, backtest: schemas.BacktestCreate, result_data: dict) -> models.Backtest:
    """
    Create a new backtest result

    Args:
        backtest: Backtest configuration
        result_data: Dict with performance metrics and data
    """
    db_backtest = models.Backtest(
        **backtest.model_dump(),
        sharpe_ratio=result_data.get("sharpe_ratio"),
        sortino_ratio=result_data.get("sortino_ratio"),
        total_return=result_data.get("total_return"),
        annual_return=result_data.get("annual_return"),
        max_drawdown=result_data.get("max_drawdown"),
        max_drawdown_duration=result_data.get("max_drawdown_duration"),
        total_trades=result_data.get("total_trades"),
        win_rate=result_data.get("win_rate"),
        profit_factor=result_data.get("profit_factor"),
        avg_win=result_data.get("avg_win"),
        avg_loss=result_data.get("avg_loss"),
        avg_trade_duration=result_data.get("avg_trade_duration"),
        var_95=result_data.get("var_95"),
        cvar_95=result_data.get("cvar_95"),
        max_consecutive_losses=result_data.get("max_consecutive_losses"),
        equity_curve=json.dumps(result_data.get("equity_curve", [])),
        trade_log=json.dumps(result_data.get("trade_log", [])),
        is_walk_forward=result_data.get("is_walk_forward", False),
        is_monte_carlo=result_data.get("is_monte_carlo", False),
    )

    db.add(db_backtest)
    await db.commit()
    await db.refresh(db_backtest)
    return db_backtest


async def get_backtest(db: AsyncSession, backtest_id: int) -> Optional[models.Backtest]:
    """Get backtest by ID"""
    result = await db.execute(select(models.Backtest).where(models.Backtest.id == backtest_id))
    return result.scalar_one_or_none()


async def get_backtests_by_strategy(db: AsyncSession, strategy_id: int) -> List[models.Backtest]:
    """Get all backtests for a strategy"""
    result = await db.execute(
        select(models.Backtest)
        .where(models.Backtest.strategy_id == strategy_id)
        .order_by(models.Backtest.created_at.desc())
    )
    return result.scalars().all()


async def get_backtests(db: AsyncSession, skip: int = 0, limit: int = 100) -> List[models.Backtest]:
    """Get list of backtests"""
    result = await db.execute(
        select(models.Backtest).offset(skip).limit(limit).order_by(models.Backtest.created_at.desc())
    )
    return result.scalars().all()


# ============================================================================
# TRADE CRUD
# ============================================================================

async def create_trade(db: AsyncSession, trade: schemas.TradeCreate, trade_id: str) -> models.Trade:
    """Create a new trade"""
    db_trade = models.Trade(**trade.model_dump(), trade_id=trade_id)
    db.add(db_trade)
    await db.commit()
    await db.refresh(db_trade)
    return db_trade


async def get_trade(db: AsyncSession, trade_id: str) -> Optional[models.Trade]:
    """Get trade by trade_id"""
    result = await db.execute(select(models.Trade).where(models.Trade.trade_id == trade_id))
    return result.scalar_one_or_none()


async def get_trade_by_id(db: AsyncSession, id: int) -> Optional[models.Trade]:
    """Get trade by database ID"""
    result = await db.execute(select(models.Trade).where(models.Trade.id == id))
    return result.scalar_one_or_none()


async def get_trades(
    db: AsyncSession,
    strategy_id: Optional[int] = None,
    session_id: Optional[int] = None,
    status: Optional[models.TradeStatus] = None,
    skip: int = 0,
    limit: int = 100,
) -> List[models.Trade]:
    """Get trades with filters"""
    query = select(models.Trade)

    if strategy_id:
        query = query.where(models.Trade.strategy_id == strategy_id)
    if session_id:
        query = query.where(models.Trade.session_id == session_id)
    if status:
        query = query.where(models.Trade.status == status)

    query = query.offset(skip).limit(limit).order_by(models.Trade.entry_time.desc())

    result = await db.execute(query)
    return result.scalars().all()


async def update_trade(db: AsyncSession, trade_id: str, trade_update: schemas.TradeUpdate) -> Optional[models.Trade]:
    """Update trade (typically for closing)"""
    db_trade = await get_trade(db, trade_id)
    if not db_trade:
        return None

    update_data = trade_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_trade, key, value)

    db_trade.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(db_trade)
    return db_trade


async def close_trade(
    db: AsyncSession,
    trade_id: str,
    exit_price: float,
    exit_time: datetime,
    exit_reason: str = "signal",
    fees: float = 0.0,
) -> Optional[models.Trade]:
    """
    Close a trade and calculate P&L

    Args:
        trade_id: Trade UUID
        exit_price: Exit price
        exit_time: Exit timestamp
        exit_reason: Reason for exit
        fees: Trading fees

    Returns:
        Updated trade or None if not found
    """
    db_trade = await get_trade(db, trade_id)
    if not db_trade or db_trade.status != models.TradeStatus.OPEN:
        return None

    # Calculate P&L
    if db_trade.direction == models.TradeDirection.LONG:
        pnl = (exit_price - db_trade.entry_price) * db_trade.entry_size
        pnl_percent = ((exit_price - db_trade.entry_price) / db_trade.entry_price) * 100
    else:  # SHORT
        pnl = (db_trade.entry_price - exit_price) * db_trade.entry_size
        pnl_percent = ((db_trade.entry_price - exit_price) / db_trade.entry_price) * 100

    net_pnl = pnl - fees

    # Update trade
    db_trade.status = models.TradeStatus.CLOSED
    db_trade.exit_time = exit_time
    db_trade.exit_price = exit_price
    db_trade.exit_reason = exit_reason
    db_trade.pnl = pnl
    db_trade.pnl_percent = pnl_percent
    db_trade.fees = fees
    db_trade.net_pnl = net_pnl
    db_trade.updated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(db_trade)
    return db_trade


# ============================================================================
# PORTFOLIO CRUD
# ============================================================================

async def create_portfolio(db: AsyncSession, portfolio: schemas.PortfolioCreate) -> models.Portfolio:
    """Create a new portfolio"""
    db_portfolio = models.Portfolio(
        **portfolio.model_dump(exclude={"allocations"}), allocations=json.dumps(portfolio.allocations)
    )
    db.add(db_portfolio)
    await db.commit()
    await db.refresh(db_portfolio)
    return db_portfolio


async def get_portfolio(db: AsyncSession, portfolio_id: int) -> Optional[models.Portfolio]:
    """Get portfolio by ID"""
    result = await db.execute(select(models.Portfolio).where(models.Portfolio.id == portfolio_id))
    return result.scalar_one_or_none()


async def get_portfolio_by_name(db: AsyncSession, name: str) -> Optional[models.Portfolio]:
    """Get portfolio by name"""
    result = await db.execute(select(models.Portfolio).where(models.Portfolio.name == name))
    return result.scalar_one_or_none()


async def get_portfolios(db: AsyncSession, skip: int = 0, limit: int = 100) -> List[models.Portfolio]:
    """Get list of portfolios"""
    result = await db.execute(
        select(models.Portfolio).offset(skip).limit(limit).order_by(models.Portfolio.created_at.desc())
    )
    return result.scalars().all()


async def update_portfolio(
    db: AsyncSession, portfolio_id: int, portfolio_update: schemas.PortfolioUpdate
) -> Optional[models.Portfolio]:
    """Update portfolio"""
    db_portfolio = await get_portfolio(db, portfolio_id)
    if not db_portfolio:
        return None

    update_data = portfolio_update.model_dump(exclude_unset=True)

    # Handle allocations separately (needs JSON encoding)
    if "allocations" in update_data:
        db_portfolio.allocations = json.dumps(update_data.pop("allocations"))

    for key, value in update_data.items():
        setattr(db_portfolio, key, value)

    db_portfolio.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(db_portfolio)
    return db_portfolio


async def delete_portfolio(db: AsyncSession, portfolio_id: int) -> bool:
    """Delete portfolio"""
    result = await db.execute(delete(models.Portfolio).where(models.Portfolio.id == portfolio_id))
    await db.commit()
    return result.rowcount > 0


# ============================================================================
# LIVE SESSION CRUD
# ============================================================================

async def create_live_session(db: AsyncSession, session: schemas.LiveSessionCreate) -> models.LiveSession:
    """Create a new live session"""
    # Convert strategy_ids list to comma-separated string
    strategy_ids_str = ",".join(map(str, session.strategy_ids))

    db_session = models.LiveSession(
        **session.model_dump(exclude={"strategy_ids"}),
        strategy_ids=strategy_ids_str,
        current_capital=session.initial_capital,
    )
    db.add(db_session)
    await db.commit()
    await db.refresh(db_session)
    return db_session


async def get_live_session(db: AsyncSession, session_id: int) -> Optional[models.LiveSession]:
    """Get live session by ID"""
    result = await db.execute(select(models.LiveSession).where(models.LiveSession.id == session_id))
    return result.scalar_one_or_none()


async def get_live_session_by_name(db: AsyncSession, name: str) -> Optional[models.LiveSession]:
    """Get live session by name"""
    result = await db.execute(select(models.LiveSession).where(models.LiveSession.name == name))
    return result.scalar_one_or_none()


async def get_live_sessions(
    db: AsyncSession, status: Optional[models.SessionStatus] = None, skip: int = 0, limit: int = 100
) -> List[models.LiveSession]:
    """Get list of live sessions"""
    query = select(models.LiveSession)

    if status:
        query = query.where(models.LiveSession.status == status)

    query = query.offset(skip).limit(limit).order_by(models.LiveSession.created_at.desc())

    result = await db.execute(query)
    return result.scalars().all()


async def update_live_session(
    db: AsyncSession, session_id: int, session_update: schemas.LiveSessionUpdate
) -> Optional[models.LiveSession]:
    """Update live session"""
    db_session = await get_live_session(db, session_id)
    if not db_session:
        return None

    update_data = session_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_session, key, value)

    db_session.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(db_session)
    return db_session


async def update_session_performance(
    db: AsyncSession, session_id: int, pnl: float, fees: float, is_win: bool
) -> Optional[models.LiveSession]:
    """
    Update live session performance after a trade

    Args:
        session_id: Session ID
        pnl: Trade P&L (net)
        fees: Trade fees
        is_win: Whether trade was profitable

    Returns:
        Updated session or None
    """
    db_session = await get_live_session(db, session_id)
    if not db_session:
        return None

    db_session.total_pnl += pnl
    db_session.total_fees += fees
    db_session.total_trades += 1
    db_session.current_capital += pnl

    if is_win:
        db_session.winning_trades += 1
    else:
        db_session.losing_trades += 1

    db_session.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(db_session)
    return db_session


async def delete_live_session(db: AsyncSession, session_id: int) -> bool:
    """Delete live session"""
    result = await db.execute(delete(models.LiveSession).where(models.LiveSession.id == session_id))
    await db.commit()
    return result.rowcount > 0
