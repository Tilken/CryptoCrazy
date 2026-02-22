# Codebase Structure

**Analysis Date:** 2026-02-22

## Directory Layout

```
Econofisica/
├── backend/                    # Python FastAPI backend
│   ├── api/                    # REST API + WebSocket
│   │   ├── app.py              # FastAPI app, middleware, lifespan
│   │   ├── auth.py             # JWT authentication
│   │   ├── metrics.py          # Prometheus metrics
│   │   ├── routes/             # REST endpoints
│   │   │   ├── robots.py       # CRUD + start/stop/pause
│   │   │   ├── data.py         # OHLCV download, cache management
│   │   │   ├── backtest.py     # Single-run backtest engine
│   │   │   ├── evolution.py    # Differential Evolution optimization
│   │   │   ├── portfolio.py    # Multi-robot portfolio views
│   │   │   └── ws.py           # WebSocket gateway
│   │   └── websocket/          # Real-time communication
│   │       └── manager.py      # ConnectionManager, broadcast
│   ├── config/                 # Configuration
│   │   ├── __init__.py
│   │   └── settings.py         # Pydantic BaseSettings from .env
│   ├── core/                   # Core business logic
│   │   ├── robot_runner.py     # Robot lifecycle, tick loop, watchdog
│   │   ├── logging_config.py   # Structured logging setup
│   │   ├── alerts.py           # Telegram alert sender
│   │   ├── strategies/         # Strategy implementations
│   │   │   ├── base.py         # BaseStrategy interface, Signal
│   │   │   ├── kalman_fair.py  # Kalman + fair value strategy
│   │   │   ├── regime_filter.py# Hurst-based regime filter
│   │   │   ├── combined.py     # Multi-strategy ensemble
│   │   │   └── __init__.py     # get_strategy() factory
│   │   ├── execution/          # Order execution
│   │   │   ├── paper_executor.py      # Local simulation
│   │   │   ├── bybit_client.py        # Bybit API client
│   │   │   ├── realistic_executor.py  # Slippage, fees simulator
│   │   │   ├── circuit_breaker.py     # Rate limiting
│   │   │   └── __init__.py
│   │   ├── physics/            # Feature extraction
│   │   │   ├── features.py     # DFA, Lévy, Tsallis, Lyapunov, PSD, OBI, TFI, VPIN
│   │   │   └── __init__.py
│   │   ├── probability/        # Scoring & calibration
│   │   │   ├── scorer.py       # TradeScorer, ScorerWeights, P(win)
│   │   │   ├── calibration.py  # Brier score, calibration metrics
│   │   │   └── __init__.py
│   │   ├── risk/               # Risk management
│   │   │   ├── manager.py      # RiskManager, drawdown checks
│   │   │   └── __init__.py
│   │   └── data/               # Data collection (planned)
│   │       ├── collector.py    # Candle aggregator
│   │       ├── central.py      # Central data store
│   │       └── __init__.py
│   ├── database/               # SQLAlchemy ORM
│   │   ├── db.py               # Async engine, session factory
│   │   ├── models.py           # RobotModel, TradeModel, KlinesBase5mModel, etc.
│   │   └── __init__.py
│   ├── evolution/              # Strategy optimization
│   │   ├── engine.py           # Differential Evolution runner
│   │   ├── fitness.py          # Fitness function evaluator
│   │   ├── genome.py           # StrategyGenome, parameter bounds
│   │   ├── walk_forward.py     # Walk-forward validation
│   │   ├── portfolio_engine.py # Multi-robot optimization
│   │   └── __init__.py
│   ├── rl/                     # Reinforcement learning (experimental)
│   │   ├── env.py              # Trading environment
│   │   └── __init__.py
│   ├── tests/                  # Unit & integration tests
│   │   ├── conftest.py         # Pytest fixtures
│   │   ├── test_api_robots.py
│   │   ├── test_api_evolution.py
│   │   ├── test_integration_backtest.py
│   │   ├── test_realistic_executor.py
│   │   ├── test_core.py
│   │   └── __init__.py
│   ├── requirements.txt        # Production dependencies
│   └── requirements-dev.txt    # Development dependencies
│
├── frontend/                   # React SPA (Vite)
│   ├── src/
│   │   ├── main.jsx            # Vite entry
│   │   ├── App.js              # Root component, routing
│   │   ├── components/
│   │   │   ├── Layout/         # Header, Sidebar, layout container
│   │   │   ├── Charts/         # Chart components (TradingView-style)
│   │   │   └── Modals/         # DeployModal, GenomeInspector
│   │   ├── pages/              # Route-level components
│   │   │   ├── Dashboard.js
│   │   │   ├── Robots.js       # Robot list CRUD
│   │   │   ├── RobotDetail.js  # Single robot stats
│   │   │   ├── Backtest.js     # Backtest runner UI
│   │   │   ├── Evolution.js    # DE optimization UI
│   │   │   ├── AssetManager.js # Candle data manager
│   │   │   ├── StrategyLibrary.js # Strategy browser
│   │   │   ├── Portfolio.js    # Multi-robot aggregates
│   │   │   └── Login.js        # Auth page
│   │   ├── services/
│   │   │   └── api.js          # Axios client + WebSocket
│   │   └── store/
│   │       └── useStore.js     # Zustand global state (robots, WS, events)
│   ├── public/                 # Static assets
│   ├── package.json            # npm dependencies
│   ├── vite.config.js          # Vite config (proxy, build)
│   └── index.html
│
├── .env                        # Environment config (NOT committed)
├── .env.example                # Template for .env
├── .github/
│   └── workflows/
│       └── test.yml            # CI/CD pipeline
│
├── econofisica.db              # SQLite database (generated)
├── micro_data.db               # Microstructure data (generated)
├── logs/                       # Log directory (generated)
├── .planning/
│   └── codebase/               # Planning documents
│
├── pytest.ini                  # Pytest configuration
├── README.md                   # Project overview
└── STATUS.md                   # Development status / roadmap
```

## Directory Purposes

**backend/api/**
- Purpose: HTTP/WebSocket server interface
- Contains: FastAPI application, route handlers, authentication, real-time connections
- Key files: `app.py` (lifespan, middleware setup), `routes/*` (endpoint implementations)

**backend/core/**
- Purpose: Domain business logic (strategies, execution, physics, risk)
- Contains: Trading strategy implementations, feature extraction, order execution, risk checks
- Key files: `robot_runner.py` (main loop), `strategies/base.py` (interface)

**backend/core/strategies/**
- Purpose: Signal generation algorithms
- Contains: Kalman fair value, regime filters, ensemble voting
- Key files: `base.py` (abstract), `kalman_fair.py`, `regime_filter.py`, `combined.py`

**backend/core/execution/**
- Purpose: Order execution abstraction
- Contains: Paper trading simulator, Bybit API client, slippage/fee modeling
- Key files: `paper_executor.py` (core P&L logic), `bybit_client.py` (exchange integration)

**backend/core/physics/**
- Purpose: Advanced feature extraction for market analysis
- Contains: DFA, Lévy tail, volatility regimes, microstructure tier 0 indicators
- Key files: `features.py` (static methods, 1000+ lines)

**backend/core/probability/**
- Purpose: Convert physics features to trading confidence
- Contains: Logistic regression scoring, feature normalization, calibration
- Key files: `scorer.py` (P(win) computation), `calibration.py` (Brier score)

**backend/database/**
- Purpose: Persistent data layer
- Contains: SQLAlchemy ORM models, async session factory
- Key files: `models.py` (RobotModel, TradeModel), `db.py` (engine setup)

**backend/evolution/**
- Purpose: Strategy parameter optimization
- Contains: Differential Evolution engine, fitness evaluator, walk-forward validation
- Key files: `engine.py` (DE loop), `fitness.py` (backtest evaluator), `genome.py` (param encoding)

**frontend/src/pages/**
- Purpose: User-facing page components
- Contains: Dashboard, robot control, strategy editor, backtesting UI
- Key files: `Robots.js` (CRUD), `Evolution.js` (optimization runner), `Backtest.js` (tester)

**frontend/src/store/**
- Purpose: Global application state
- Contains: Zustand store with robot list, WebSocket connection, event log
- Key files: `useStore.js` (all state + subscribers)

## Key File Locations

**Entry Points:**

- **Backend Server**: `backend/api/app.py` — FastAPI application with lifespan handler
- **Frontend**: `frontend/src/main.jsx` — Vite entry; renders App.js
- **Robot Start**: API POST `/api/robots/{id}/start` → `backend/core/robot_runner.start_robot()`

**Configuration:**

- `backend/config/settings.py` — Pydantic Settings from .env
- `.env` — Runtime configuration (database_url, api_port, jwt_secret, bybit_testnet)
- `frontend/vite.config.js` — Proxy setup for development

**Core Logic:**

- `backend/core/robot_runner.py` — Main robot tick loop, watchdog, lifecycle
- `backend/core/strategies/base.py` — Strategy interface and base implementations
- `backend/core/physics/features.py` — Physics feature calculations (1000+ lines)
- `backend/database/models.py` — All ORM models

**Testing:**

- `backend/tests/conftest.py` — Pytest fixtures (test DB, sample robots)
- `backend/tests/test_integration_backtest.py` — End-to-end backtest tests
- `pytest.ini` — Pytest configuration

## Naming Conventions

**Files:**

- `*.py` — Python modules (lowercase with underscores)
- `*_runner.py` — Long-running processes/coordinators
- `*_manager.py` — State/connection management
- `*_client.py` — External API clients
- `test_*.py` or `*_test.py` — Test modules
- `settings.py`, `models.py`, `routes.py` — Standard names by function

**Directories:**

- `routes/` — REST endpoint modules
- `core/` — Domain logic (not API-specific)
- `strategies/` — Pluggable algorithm implementations
- `tests/` — Test suite
- `database/` — Persistence layer

**Classes:**

- `*Model` — SQLAlchemy ORM (RobotModel, TradeModel)
- `*Executor` — Trade execution abstraction (PaperExecutor, BybitClient)
- `*Manager` — Stateful managers (ConnectionManager, RiskManager)
- `*Strategy` — Trading strategies (KalmanFairStrategy, RegimeFilterStrategy)
- `*Result` — Dataclass results (FitnessResult, PhysicsResult)

**Functions:**

- `_private_function()` — Module-private (leading underscore)
- `async_function()` — Async functions
- `get_*()` — Getter/fetcher functions
- `calculate_*()` — Computation functions
- `*_loop()` — Long-running loops

**React Components:**

- PascalCase file names: `Dashboard.js`, `RobotDetail.js`
- Hooks named `use*`: `useStore`, `useWebSocket` (hypothetical)

## Where to Add New Code

**New Feature (e.g., new indicator/strategy):**
- Primary code: `backend/core/strategies/your_strategy.py`
  - Implement `YourStrategy(BaseStrategy)` with `compute()` method
  - Register in `backend/core/strategies/__init__.py` get_strategy() factory
- Tests: `backend/tests/test_your_strategy.py`

**New API Endpoint:**
- Route handler: `backend/api/routes/new_route.py` (or add to existing)
- Pydantic schema: Define `RequestModel`, `ResponseModel` at top of file
- Include in `backend/api/app.py`: `app.include_router(new_route.router, prefix="/api")`
- Frontend client: Add function to `frontend/src/services/api.js`
- Frontend page: Create `frontend/src/pages/NewPage.js` with component

**New Physics Feature:**
- Calculation: Add static method to `PhysicsFeatures` class in `backend/core/physics/features.py`
- Integration: Add to feature dict in `robot_runner._compute_physics_features()`
- Scoring: Add weight to `ScorerWeights` in `backend/core/probability/scorer.py`
- Fitness: Add to `_extract_features()` if should affect backtest evaluation

**Database Schema Change:**
- Model: Add column to `backend/database/models.py`
- Migration: Run schema migration via `backend/migrate_db.py`
- Validation: Update Pydantic schemas (RobotCreate, RobotUpdate) if needed

**New UI Page:**
- Component: Create `frontend/src/pages/NewPage.js` with React component
- Routing: Add Route in `frontend/src/App.js`
- Navigation: Add link in `frontend/src/components/Layout/Sidebar.js`
- State: Add to Zustand store `frontend/src/store/useStore.js` if needed

**Utilities/Helpers:**
- Shared helpers: `backend/core/utils.py` (create if doesn't exist)
- API utilities: `frontend/src/utils/` (create directory if needed)

## Special Directories

**logs/:**
- Purpose: Runtime logs
- Generated: Yes (created by logging_config.py on startup)
- Committed: No (.gitignore)

**econofisica.db:**
- Purpose: SQLite database file
- Generated: Yes (auto-created by SQLAlchemy on first init_db())
- Committed: No (.gitignore)

**micro_data.db:**
- Purpose: Microstructure data cache (separate from main DB)
- Generated: Yes (optional, populated by data collector)
- Committed: No (.gitignore)

**frontend/node_modules/:**
- Purpose: npm dependency cache
- Generated: Yes (npm install)
- Committed: No (.gitignore)

**.planning/codebase/:**
- Purpose: GSD planning documents (this directory)
- Generated: Via /gsd:map-codebase, /gsd:plan-phase
- Committed: Yes (tracked for continuity)

---

*Structure analysis: 2026-02-22*
