# Architecture

**Analysis Date:** 2026-02-22

## Pattern Overview

**Overall:** Asynchronous event-driven trading system with multi-layered separation of concerns.

**Key Characteristics:**
- Async/await-based execution for non-blocking I/O (FastAPI + asyncio)
- Task-based robotics where each robot runs in independent asyncio.Task
- Evolutionary algorithm (Differential Evolution) for strategy optimization
- Physics-inspired feature extraction (Hurst, Kalman, Entropy, DFA, Lévy tail)
- Probabilistic scoring layer that combines physics features into P(win)
- Paper trading and real exchange integration (Bybit) with risk management
- WebSocket broadcasting for real-time updates to frontend
- Structured logging with correlation IDs for request tracing

## Layers

**API Layer:**
- Purpose: FastAPI REST endpoints with authentication, CORS, and request correlation middleware
- Location: `backend/api/app.py`, `backend/api/routes/`
- Contains: Route handlers for robots, data, backtest, evolution, portfolio, WebSocket gateway
- Depends on: Database models, robot runner, auth
- Used by: React frontend (SPA) via axios with JWT bearer token

**Application/Control Layer:**
- Purpose: Coordinates robot lifecycle (start, stop, pause), watchdog health monitoring, auto-recovery
- Location: `backend/core/robot_runner.py`
- Contains: Robot task management, global watchdog loop, HFT 1s watchdog for stops, state tracking (_running_robots, _paused_robots)
- Depends on: Strategies, executors, risk manager, scorer, database
- Used by: API routes, lifespan handler

**Strategy Layer:**
- Purpose: Generates trading signals based on OHLCV data and physics features
- Location: `backend/core/strategies/`
- Contains: BaseStrategy interface, KalmanFair, RegimeFilter, Combined (voter mode)
- Depends on: Physics features, Kalman filter, statistical indicators
- Used by: Robot loop for signal generation

**Physics/Feature Extraction Layer:**
- Purpose: Computes advanced features (Hurst, DFA, Entropy, Kalman deviation, Microstructure tier 0)
- Location: `backend/core/physics/features.py`, `backend/core/probability/scorer.py`
- Contains: Detrended Fluctuation Analysis, Lévy tail index, volatility regime, multi-scale Hurst, Tsallis entropy, Lyapunov exponent, PSD beta, order book imbalance, trade flow imbalance, VPIN
- Depends on: NumPy for numerical computation
- Used by: TradeScorer, robot loop for P(win) calculation

**Scoring/Probability Layer:**
- Purpose: Converts normalized physics features into P(win) via logistic regression (sigmoid)
- Location: `backend/core/probability/scorer.py`, `backend/core/probability/calibration.py`
- Contains: ScorerWeights (hyperparameters), feature normalization, Brier score calibration
- Depends on: Physics features
- Used by: Robot loop for trade confidence, fitness evaluation

**Execution Layer:**
- Purpose: Simulates or executes trades (paper vs. real mode)
- Location: `backend/core/execution/paper_executor.py`, `backend/core/execution/bybit_client.py`, `backend/core/execution/circuit_breaker.py`, `backend/core/execution/realistic_executor.py`
- Contains: Position state machine, P&L tracking, stop loss/take profit logic, order placement
- Depends on: Bybit API client for real mode
- Used by: Robot loop for order execution

**Risk Management Layer:**
- Purpose: Enforces daily/aggregate drawdown limits, prevents over-leverage, global kill-switch
- Location: `backend/core/risk/manager.py`
- Contains: Drawdown tracking, position size validation, risk scoring
- Depends on: Executor stats
- Used by: Robot loop before opening positions

**Evolution/Optimization Layer:**
- Purpose: Evolves strategy parameters using Differential Evolution with fitness sharing and walk-forward validation
- Location: `backend/evolution/engine.py`, `backend/evolution/fitness.py`, `backend/evolution/genome.py`, `backend/evolution/walk_forward.py`
- Contains: Population archive for diversity, fitness cache, multi-threaded DE executor
- Depends on: Backtester (fitness evaluation), strategy instantiation
- Used by: Evolution API routes

**Data/Persistence Layer:**
- Purpose: SQLite database with async ORM for robots, trades, logs, candles
- Location: `backend/database/db.py`, `backend/database/models.py`
- Contains: RobotModel, TradeModel, RobotLogModel, KlinesBase5mModel, TradeScoreHistory
- Depends on: SQLAlchemy async, aiosqlite
- Used by: All layers for persistence

**Real-Time Communication Layer:**
- Purpose: WebSocket server for pushing robot status, signals, and trades to multiple connected clients
- Location: `backend/api/websocket/manager.py`, `backend/api/routes/ws.py`
- Contains: ConnectionManager with global and topic-based broadcast
- Depends on: FastAPI WebSockets
- Used by: Robot loop for pushing updates, frontend for subscribing

**Frontend Layer (React):**
- Purpose: Single-page application for dashboard, robot control, strategy library, backtesting UI
- Location: `frontend/src/`
- Contains: Pages (Dashboard, Robots, Evolution, Backtest, AssetManager, StrategyLibrary, Portfolio), components, Zustand store
- Depends on: Axios API client, WebSocket connection manager, Zustand for state
- Used by: End users via browser

## Data Flow

**Robot Execution Cycle (Every ~60s per timeframe):**

1. **Fetch Data in Parallel** → `robot_runner._tick()`
   - Get OHLCV candles (1m resample to target timeframe) from Bybit
   - Get orderbook, public trades, open interest for microstructure features

2. **Verify Position Stops** → `executor.check_and_apply_stops()`
   - Checks if current price/high/low triggers SL/TP
   - If triggered: closes position, saves to DB, sends WebSocket update, logs alert

3. **Compute Physics Features** → `robot_runner._compute_physics_features()`
   - Calculates Hurst, Entropy, DFA, Kalman, volatility, multi-scale, Tsallis, Lyapunov, PSD
   - Injects microstructure (OBI, TFI, VPIN, OI change) if available

4. **Generate Ensemble Signals** → `strategy.compute()` or Voter Mode
   - If ensemble_mode: iterate over ensemble_genomes, each voting
   - Calculate P(win) for each voter via TradeScorer
   - Consensus: action = "buy"/"sell" if >= 60% of voters agree

5. **Execute Trade** → `executor.open_position()` or `executor.close_position()`
   - If signal="buy" and position flat and risk allows: open long with dynamic leverage
   - If signal="sell" and position open: close position
   - In real mode: place actual order on Bybit; in paper: simulate locally
   - Start 1s HFT watchdog if opening position

6. **Persist & Broadcast**
   - Save trade/signal to DB via `db_save_fn`
   - Push update via WebSocket → `ws_manager.send_trade/signal/status`
   - Receiver: frontend Zustand store updates robot list

**State Management:**

- **In-Memory**: `_running_robots` dict maps robot_id → {task, executor, watchdog_task, config}
- **Persistence**: All trades, logs, robot state saved to SQLite
- **Real-Time**: WebSocket broadcasts to all connected clients

## Key Abstractions

**Strategy (Polymorphic):**
- Purpose: Encapsulate signal generation logic
- Examples: `backend/core/strategies/kalman_fair.py`, `backend/core/strategies/regime_filter.py`, `backend/core/strategies/combined.py`
- Pattern: BaseStrategy.compute(df, macro_df) → Signal with action, confidence, reason

**Genome (Evolvable Parameters):**
- Purpose: Represent a complete set of strategy parameters
- Examples: `backend/evolution/genome.py` defines StrategyGenome with GENOME_KEYS, GENOME_BOUNDS
- Pattern: Vector of floats [0, 1] normalized, decoded to discrete/continuous params

**Executor (Dual-Mode):**
- Purpose: Abstract trade execution (paper or real)
- Examples: PaperExecutor (local simulation), BybitClient (real orders)
- Pattern: Same interface for open/close; mode determined at robot initialization

**TradeScorer (Probabilistic):**
- Purpose: Convert physics features → P(win)
- Pattern: Logistic regression with learned weights, feature normalization, action-dependent adjustments

## Entry Points

**Backend Server:**
- Location: `backend/api/app.py`
- Triggers: `uvicorn backend.api.app:app --host 0.0.0.0 --port 8001`
- Responsibilities: Initialize DB, start lifespan handler, attach middleware, include routers, auto-recover robots

**Frontend Server:**
- Location: `frontend/src/main.jsx` (Vite)
- Triggers: `npm run dev` (dev) or `npm run build` (production)
- Responsibilities: Render React App, establish WebSocket, load token from localStorage

**Robot Lifecycle:**
- Entry: API POST `/robots/{id}/start` → `start_robot(config, db_save_fn)`
- Exit: API POST `/robots/{id}/stop` → `stop_robot(robot_id)` → cancel task
- Pause: API POST `/robots/{id}/pause` → `pause_robot(robot_id)` → set _paused_robots flag

**Evolution Optimization:**
- Entry: API POST `/evolution/optimize` → `optimize_strategy_endpoint()`
- Flow: Launches DE via ThreadPoolExecutor, stores results in _active_evolutions
- Exit: Client polls `/evolution/status/{task_id}` until complete or cancelled

## Error Handling

**Strategy:** Try-catch at robot tick level with graceful degradation.

**Patterns:**

- **Tick-Level**: `_tick()` wrapped in try-except; logs error, sends alert, continues next cycle
- **Task-Level**: Robot task catches CancelledError → closes position and exits cleanly
- **Stop-Level**: `check_and_apply_stops()` catches price fetch failures → retries or logs
- **Global Watchdog**: Monitors aggregate DD; if exceeds threshold → `stop_all_robots()` (kill-switch)
- **Database**: Async session auto-closes via context manager; connection pooling with pool_pre_ping

## Cross-Cutting Concerns

**Logging:**
- Structured via `structlog` with contextvars binding (correlation_id)
- Level: INFO by default, configurable via settings.log_level
- Output: Rotating file handler + console
- Setup: `backend/core/logging_config.py`

**Validation:**
- Request: Pydantic BaseModel schemas (RobotCreate, RobotUpdate, etc.)
- Strategy: physics features clipped/normalized to valid ranges
- Database: SQLAlchemy constraints (non-null, uniqueness)

**Authentication:**
- Mechanism: JWT bearer token (HS256)
- Endpoint: POST `/auth/token` with shared secret
- Dependency: FastAPI `Depends(verify_token)` on protected routes
- Frontend: Axios interceptor injects token in Authorization header; 401 → logout

**State Recovery:**
- Lifespan handler calls `auto_recovery()` on startup
- Fetches robots with status="active" or "paused" from DB
- Re-instantiates tasks with saved config

---

*Architecture analysis: 2026-02-22*
