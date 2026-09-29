"""
Modelos SQLAlchemy para persistência de dados.
"""
import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Float, Integer, Boolean, DateTime,
    ForeignKey, Text, JSON, Index
)
from sqlalchemy.orm import relationship
from backend.database.db import Base


def utcnow():
    return datetime.now(timezone.utc)


class RobotModel(Base):
    __tablename__ = "robots"
    __table_args__ = (
        Index("ix_robots_symbol_status", "symbol", "status"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    symbol = Column(String, nullable=False, index=True)
    timeframe = Column(String, nullable=False)
    strategy = Column(String, nullable=False)
    strategy_params = Column(JSON, default=dict)

    # Gerenciamento de posição
    position_size = Column(Float, default=100.0)
    position_size_type = Column(String, default="fixed")  # fixed | percent
    stop_loss_pct = Column(Float, default=2.0)
    take_profit_pct = Column(Float, default=4.0)
    max_daily_drawdown_pct = Column(Float, default=5.0)
    max_drawdown_pct = Column(Float, default=15.0)

    # Modo de operação
    mode = Column(String, default="paper")            # paper | real
    status = Column(String, default="stopped", index=True)

    # Capital virtual (modo paper)
    capital_initial = Column(Float, default=1000.0)
    capital_current = Column(Float, default=1000.0)

    # API Bybit (modo real - armazenado criptografado em produção)
    bybit_api_key = Column(String, nullable=True)
    bybit_api_secret = Column(String, nullable=True)

    # Ensemble / Consenso (Voter Mode)
    ensemble_mode = Column(Boolean, default=False)    # Se True, usa votação entre múltiplos genomas
    ensemble_genomes = Column(JSON, nullable=True)    # Lista de genoma_dicts para votação

    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    trades = relationship("TradeModel", back_populates="robot", lazy="select")
    logs = relationship("RobotLogModel", back_populates="robot", lazy="select")


class TradeModel(Base):
    __tablename__ = "trades"
    __table_args__ = (
        Index("ix_trades_robot_status", "robot_id", "status"),
        Index("ix_trades_symbol_entry", "symbol", "entry_time"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    robot_id = Column(String, ForeignKey("robots.id"), nullable=False)
    symbol = Column(String, nullable=False)
    direction = Column(String, nullable=False)
    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=True)
    quantity = Column(Float, nullable=False)
    entry_time = Column(DateTime, nullable=False)
    exit_time = Column(DateTime, nullable=True)
    pnl = Column(Float, default=0.0)
    pnl_pct = Column(Float, default=0.0)
    status = Column(String, default="open")           # open | closed
    exit_reason = Column(String, nullable=True)       # tp | sl | signal | manual | drawdown
    bybit_order_id = Column(String, nullable=True)

    robot = relationship("RobotModel", back_populates="trades")


class RobotLogModel(Base):
    __tablename__ = "robot_logs"
    __table_args__ = (
        Index("ix_logs_robot_ts", "robot_id", "timestamp"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    robot_id = Column(String, ForeignKey("robots.id"), nullable=False)
    timestamp = Column(DateTime, default=utcnow)
    level = Column(String, default="info")            # info | warning | error
    message = Column(Text, nullable=False)

    robot = relationship("RobotModel", back_populates="logs")


class MarketDataCacheModel(Base):
    """Cache de candles OHLCV para qualquer timeframe."""
    __tablename__ = "market_data_cache"
    __table_args__ = (
        Index("ix_mdc_sym_tf_ts", "symbol", "timeframe", "timestamp", unique=True),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String, nullable=False, index=True)
    timeframe = Column(String, nullable=False, index=True)
    timestamp = Column(Integer, nullable=False, index=True)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)


class KlinesBase5mModel(Base):
    """
    Central de dados: apenas candles de 5 minutos (base para resample).
    Permite montar 15m, 1h, 2h, 4h, 1d sem baixar de novo.
    """
    __tablename__ = "klines_base_5m"
    __table_args__ = (
        Index("ix_klines_sym_ts", "symbol", "timestamp", unique=True),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String, nullable=False, index=True)
    timestamp = Column(Integer, nullable=False, index=True)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)


class TradeScoreHistory(Base):
    """Histórico de scores probabilísticos por trade."""
    __tablename__ = "trade_score_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    robot_id = Column(String, ForeignKey("robots.id"), nullable=False)
    timestamp = Column(DateTime, default=utcnow)
    symbol = Column(String, nullable=False)
    action = Column(String, nullable=False)           # buy | sell
    p_win = Column(Float, nullable=False)             # P(win) predito
    feature_json = Column(JSON, default=dict)         # features usadas
    contributions_json = Column(JSON, default=dict)   # contribuições por feature
    regime = Column(String, nullable=True)
    regime_confidence = Column(Float, nullable=True)
    outcome = Column(Integer, nullable=True)          # NULL até fechar; 1=ganhou, 0=perdeu
    pnl = Column(Float, nullable=True)                # P&L realizado
    trade_id = Column(String, nullable=True)          # FK soft para TradeModel.id


class EvolutionRun(Base):
    """Registro de uma execução de evolução de estratégias."""
    __tablename__ = "evolution_runs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = Column(String, unique=True, nullable=False)
    symbol = Column(String, nullable=False)
    timeframe = Column(String, nullable=False)
    config_json = Column(JSON, default=dict)
    status = Column(String, default="running")        # running | done | error
    best_fitness = Column(Float, nullable=True)
    best_sharpe = Column(Float, nullable=True)
    generations_done = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)
    finished_at = Column(DateTime, nullable=True)

    genomes = relationship("StrategyGenomeModel", back_populates="evolution_run", lazy="select")


class StrategyGenomeModel(Base):
    """Genoma de estratégia evoluída com métricas de fitness."""
    __tablename__ = "strategy_genomes"
    __table_args__ = (
        Index("ix_genomes_evo_fitness", "evolution_run_id", "fitness"),
        Index("ix_genomes_created_at", "created_at"),
        # SEC-06: within a single evolution run, genome_id must be unique.
        # Two rows with the same (evolution_run_id, genome_id) would break
        # queries that expect `.scalar_one_or_none()` to return a unique result.
        # Run migrate_genome_unique.py once on existing DBs before this ships.
        Index(
            "ix_genomes_run_genome_id_unique",
            "evolution_run_id", "genome_id",
            unique=True,
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    evolution_run_id = Column(String, ForeignKey("evolution_runs.id"), nullable=False)
    genome_id = Column(String, nullable=False)
    generation = Column(Integer, default=0)
    parent_id = Column(String, nullable=True)
    genome_json = Column(JSON, nullable=False)
    fitness = Column(Float, nullable=True)
    sharpe = Column(Float, nullable=True)
    brier_score = Column(Float, nullable=True)
    max_drawdown = Column(Float, nullable=True)
    n_trades = Column(Integer, nullable=True)
    profit_factor = Column(Float, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    evolution_run = relationship("EvolutionRun", back_populates="genomes")


class PortfolioResultModel(Base):
    """Resultado de otimização de portfolio multi-moeda."""
    __tablename__ = "portfolio_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String, nullable=False, index=True)
    evolution_run_id = Column(String, ForeignKey("evolution_runs.id"), nullable=False)
    symbols = Column(JSON, nullable=False)           # ["BTCUSDT", "ETHUSDT", ...]
    weights = Column(JSON, nullable=False)            # {"BTCUSDT": 0.4, ...}
    method = Column(String, nullable=False)           # risk_parity | min_variance | ...
    portfolio_sharpe = Column(Float, nullable=True)
    portfolio_return = Column(Float, nullable=True)
    portfolio_volatility = Column(Float, nullable=True)
    max_drawdown = Column(Float, nullable=True)
    diversification_ratio = Column(Float, nullable=True)
    correlation_matrix = Column(JSON, nullable=True)  # {sym: {sym: corr}}
    created_at = Column(DateTime, default=utcnow)


class SavedPortfolioModel(Base):
    """Portfólios customizados criados pelo usuário a partir de genomas existentes."""
    __tablename__ = "saved_portfolios"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False, unique=True)
    genome_ids = Column(JSON, nullable=False)        # Lista de IDs de genomas que compõem este portfólio
    weights = Column(JSON, nullable=True)           # Pesos otimizados {genome_id: 0.25}
    method = Column(String, default="custom")       # equal, risk_parity, etc.
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class OpenInterestModel(Base):
    """Open Interest histórico em intervalos de 5 minutos (Bybit linear)."""
    __tablename__ = "open_interest_5m"
    __table_args__ = (
        Index("ix_oi_sym_ts", "symbol", "timestamp", unique=True),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String, nullable=False, index=True)
    timestamp = Column(Integer, nullable=False, index=True)
    open_interest = Column(Float, nullable=False)


class PinnedSymbolModel(Base):
    """Símbolos favoritados pelo gestor (Asset Manager - Tier 4)."""
    __tablename__ = "pinned_symbols"

    symbol = Column(String, primary_key=True)        # ex: XAUUSDT, BTCUSDT
    category = Column(String, default="crypto")      # crypto | commodity | forex
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)


class DecayReportModel(Base):
    """Relatórios de decay/saúde de estratégia por robô."""
    __tablename__ = "decay_reports"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    robot_id = Column(String, ForeignKey("robots.id"), nullable=False, index=True)
    status = Column(String, nullable=False)  # green, yellow, red
    cusum_value = Column(Float)
    rolling_sortino = Column(Float)
    current_drawdown_pct = Column(Float)
    trade_frequency = Column(Float)
    frequency_ratio = Column(Float)
    reason = Column(String)
    recommendations_json = Column(JSON)
    created_at = Column(DateTime, default=utcnow)
