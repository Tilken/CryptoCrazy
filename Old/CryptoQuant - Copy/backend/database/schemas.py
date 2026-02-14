"""
Pydantic Schemas for API Request/Response Validation

Schemas for:
- Strategies
- Backtests
- Trades
- Portfolios
- Live Sessions
"""

from pydantic import BaseModel, Field, field_validator
from typing import Optional, Dict, List, Any
from datetime import datetime
from enum import Enum


# ============================================================================
# ENUMS
# ============================================================================

class TradingMode(str, Enum):
    PAPER = "paper"
    REAL = "real"


class TradeDirection(str, Enum):
    LONG = "long"
    SHORT = "short"


class TradeStatus(str, Enum):
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class SessionStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    STOPPED = "stopped"


# ============================================================================
# STRATEGY SCHEMAS
# ============================================================================

class StrategyBase(BaseModel):
    name: str
    description: Optional[str] = None
    expression: str
    symbol: str = "BTCUSDT"
    timeframe: str = "1h"


class StrategyCreate(StrategyBase):
    """Create a new strategy"""
    generation: Optional[int] = None
    fitness: Optional[float] = None
    population_id: Optional[str] = None


class StrategyUpdate(BaseModel):
    """Update strategy fields"""
    name: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None
    is_validated: Optional[bool] = None


class Strategy(StrategyBase):
    """Full strategy response"""
    id: int
    compiled_code: Optional[str] = None
    generation: Optional[int] = None
    fitness: Optional[float] = None
    population_id: Optional[str] = None

    # Performance metrics
    sharpe_ratio: Optional[float] = None
    total_return: Optional[float] = None
    max_drawdown: Optional[float] = None
    win_rate: Optional[float] = None
    total_trades: Optional[int] = None

    # OOS validation
    oos_sharpe: Optional[float] = None
    oos_return: Optional[float] = None
    oos_drawdown: Optional[float] = None

    # Statistical validation
    dsr: Optional[float] = None
    cpcv_score: Optional[float] = None

    # Status
    is_active: bool
    is_validated: bool

    # Timestamps
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# BACKTEST SCHEMAS
# ============================================================================

class BacktestBase(BaseModel):
    symbol: str = "BTCUSDT"
    timeframe: str = "1h"
    start_date: datetime
    end_date: datetime
    initial_capital: float = 10000.0


class BacktestCreate(BacktestBase):
    """Create a new backtest"""
    strategy_id: int


class Backtest(BacktestBase):
    """Full backtest response"""
    id: int
    strategy_id: int

    # Performance metrics
    sharpe_ratio: float
    sortino_ratio: Optional[float] = None
    total_return: float
    annual_return: Optional[float] = None
    max_drawdown: float
    max_drawdown_duration: Optional[int] = None

    # Trade statistics
    total_trades: int
    win_rate: float
    profit_factor: Optional[float] = None
    avg_win: Optional[float] = None
    avg_loss: Optional[float] = None
    avg_trade_duration: Optional[float] = None

    # Risk metrics
    var_95: Optional[float] = None
    cvar_95: Optional[float] = None
    max_consecutive_losses: Optional[int] = None

    # Data (as JSON strings)
    equity_curve: Optional[str] = None
    trade_log: Optional[str] = None

    # Validation flags
    is_walk_forward: bool
    is_monte_carlo: bool

    created_at: datetime

    class Config:
        from_attributes = True


class BacktestResult(BaseModel):
    """Simplified backtest result for quick responses"""
    sharpe_ratio: float
    total_return: float
    max_drawdown: float
    win_rate: float
    total_trades: int
    equity_curve: Optional[List[List[float]]] = None  # [[timestamp, equity], ...]


# ============================================================================
# TRADE SCHEMAS
# ============================================================================

class TradeBase(BaseModel):
    symbol: str
    direction: TradeDirection
    entry_price: float
    entry_size: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


class TradeCreate(TradeBase):
    """Create a new trade"""
    strategy_id: int
    session_id: Optional[int] = None
    entry_time: datetime
    trading_mode: TradingMode = TradingMode.PAPER


class TradeUpdate(BaseModel):
    """Update trade (usually for closing)"""
    status: TradeStatus
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    exit_reason: Optional[str] = None
    pnl: Optional[float] = None
    pnl_percent: Optional[float] = None
    fees: Optional[float] = None
    net_pnl: Optional[float] = None


class Trade(TradeBase):
    """Full trade response"""
    id: int
    strategy_id: int
    session_id: Optional[int] = None
    trade_id: str
    status: TradeStatus

    entry_time: datetime
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    exit_reason: Optional[str] = None

    pnl: Optional[float] = None
    pnl_percent: Optional[float] = None
    fees: float
    net_pnl: Optional[float] = None

    trading_mode: TradingMode
    exchange_order_id: Optional[str] = None
    notes: Optional[str] = None

    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# PORTFOLIO SCHEMAS
# ============================================================================

class PortfolioBase(BaseModel):
    name: str
    description: Optional[str] = None
    method: str  # HRP, RMT, equal_weight, etc.
    allocations: Dict[str, float]  # {"strategy_1": 0.3, ...}


class PortfolioCreate(PortfolioBase):
    """Create a new portfolio"""
    min_weight: float = 0.0
    max_weight: float = 1.0


class PortfolioUpdate(BaseModel):
    """Update portfolio"""
    name: Optional[str] = None
    description: Optional[str] = None
    allocations: Optional[Dict[str, float]] = None
    is_active: Optional[bool] = None


class Portfolio(PortfolioBase):
    """Full portfolio response"""
    id: int

    # Performance metrics
    portfolio_sharpe: Optional[float] = None
    portfolio_return: Optional[float] = None
    portfolio_volatility: Optional[float] = None
    portfolio_max_drawdown: Optional[float] = None

    # Optimization data (as JSON strings or dicts)
    correlation_matrix: Optional[str] = None
    hrp_tree: Optional[str] = None

    # Constraints
    min_weight: float
    max_weight: float

    is_active: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# LIVE SESSION SCHEMAS
# ============================================================================

class LiveSessionBase(BaseModel):
    name: str
    description: Optional[str] = None
    trading_mode: TradingMode
    strategy_ids: List[int]  # List of strategy IDs
    initial_capital: float = Field(gt=0)


class LiveSessionCreate(LiveSessionBase):
    """Create a new live session"""
    portfolio_id: Optional[int] = None
    exchange: str = "bybit"
    api_key: Optional[str] = None
    api_secret: Optional[str] = None

    # Risk management
    max_drawdown_limit: float = 0.20
    daily_loss_limit: float = 0.05
    max_position_size: float = 0.10

    start_time: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("strategy_ids")
    @classmethod
    def validate_strategy_ids(cls, v):
        if not v:
            raise ValueError("At least one strategy is required")
        return v


class LiveSessionUpdate(BaseModel):
    """Update live session"""
    status: Optional[SessionStatus] = None
    current_capital: Optional[float] = None
    end_time: Optional[datetime] = None


class LiveSession(LiveSessionBase):
    """Full live session response"""
    id: int
    status: SessionStatus
    portfolio_id: Optional[int] = None

    exchange: str
    api_key: Optional[str] = None  # Should be masked in response
    api_secret: Optional[str] = None  # Should be masked in response

    # Capital
    current_capital: float

    # Risk management
    max_drawdown_limit: float
    daily_loss_limit: float
    max_position_size: float

    # Performance
    total_pnl: float
    total_fees: float
    total_trades: int
    winning_trades: int
    losing_trades: int

    # Timing
    start_time: datetime
    end_time: Optional[datetime] = None

    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

    @property
    def strategy_ids_list(self) -> List[int]:
        """Convert strategy_ids from List to actual list"""
        return self.strategy_ids


class LiveSessionSummary(BaseModel):
    """Simplified live session for dashboard/list views"""
    id: int
    name: str
    trading_mode: TradingMode
    status: SessionStatus
    current_capital: float
    total_pnl: float
    total_trades: int
    win_rate: float
    start_time: datetime
    is_running: bool

    @property
    def is_running(self) -> bool:
        return self.status == SessionStatus.ACTIVE
