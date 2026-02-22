# Coding Conventions

**Analysis Date:** 2026-02-22

## Naming Patterns

**Files:**
- Lowercase with underscores: `robot_runner.py`, `paper_executor.py`, `logging_config.py`
- Route files: `routes/robots.py`, `routes/backtest.py` (one responsibility per file)
- Models: `models.py` for SQLAlchemy ORM classes
- Config files: `settings.py` for configuration, `conftest.py` for test fixtures
- Test files: `test_*.py` (e.g., `test_api_robots.py`, `test_integration_backtest.py`)

**Functions:**
- Lowercase with underscores: `get_robot_stats()`, `can_open_position()`, `_compute_physics_features()`
- Private functions prefixed with underscore: `_stop_watchdog_loop()`, `_reconcile_position()`, `_robot_loop()`
- Async functions explicitly named: `async def _robot_loop()`, `async def _tick()`, `async def client()`
- Handler/callback functions: `_db_save_trade()`, `correlation_id_middleware()`, `metrics_middleware()`

**Variables:**
- Lowercase with underscores: `robot_id`, `capital_initial`, `position_size`, `current_price`
- Constants: UPPERCASE with underscores: `POLL_INTERVAL`, `GENOME_KEYS`
- Dictionary keys in config: snake_case: `strategy_params`, `position_size_type`, `max_daily_drawdown_pct`
- Loop iterators: `rid`, `pos_id` (short when context is clear from surrounding code)

**Classes:**
- PascalCase: `Position`, `PaperExecutor`, `RiskManager`, `TradeScorer`, `BaseStrategy`
- Model classes: `RobotModel`, `TradeModel`, `RobotLogModel`, `TradeScoreHistory`
- Schema classes: `RobotCreate`, `RobotUpdate`, `RobotResponse`
- Dataclass result types: `Signal`, `TradeScore`, `FitnessResult`

**Types/Dataclasses:**
- `@dataclass` used for structured return types: `Signal`, `TradeScore`
- Named tuples for multi-value returns
- Dict types for configuration/state: `dict[str, Any]` or `Dict[str, Any]`

## Code Style

**Formatting:**
- ruff (in `backend/requirements-dev.txt`) for linting
- Line length: Not strictly enforced but implicit ~88-100 character preference
- Indentation: 4 spaces (standard Python)

**Linting:**
- Tool: ruff 0.3.0 (from requirements-dev.txt)
- No `.flake8`, `.pylintrc`, or similar found - using ruff defaults

**Import Organization:**

Order (observed):
1. Standard library: `import sys`, `import os`, `from datetime import datetime`, `import logging`
2. Third-party: `import numpy as np`, `import pandas as pd`, `import pytest`
3. FastAPI/async: `from fastapi import FastAPI`, `import asyncio`
4. SQLAlchemy: `from sqlalchemy import Column`, `from sqlalchemy.ext.asyncio import create_async_engine`
5. Local backend modules: `from backend.config.settings import settings`
6. Local relative imports: `from backend.database.db import get_db`

**Path Aliases:**
- No explicit path aliases configured
- Imports use full relative paths: `from backend.core.robot_runner import auto_recovery`
- Root reference: Working directory is project root, imports start with `backend.*`

## Error Handling

**Patterns:**
- Try/except blocks wrap async operations and external API calls
- Exception logging includes full traceback: `logger.error(f"[Robot {robot_id}] Erro no tick: {e}", exc_info=True)`
- HTTPException raised with status codes: `raise HTTPException(status_code=404, detail="...")`
- None checks for optional returns: `if executor: ...`, `if current_price: ...`
- Early returns for validation failures: `if not current_price: return`
- Fallback values in calculation-heavy code: `risk_reason = "OK"`, `realm = "random"`

**Async Error Handling:**
```python
try:
    await _tick(...)
except asyncio.CancelledError:
    raise  # Re-raise cancellation
except Exception as e:
    logger.error(f"[Robot {robot_id}] Erro no tick: {e}", exc_info=True)
    await ws_manager.send_error(robot_id, str(e))
```

**Database Error Handling:**
- Transactions wrapped in async context managers: `async with AsyncSessionLocal() as session:`
- Query results checked for None: `robot = result.scalar_one_or_none()`
- Optional relationships handled safely

## Logging

**Framework:** structlog 24.1.0 (structured logging)

**Setup:** `backend/core/logging_config.py`
- JSON format output for production
- File rotation: 50MB max per file, 5 backups for app.log, 3 for error.log
- Separate files: `app.log`, `error.log`, `evolution.log`
- Correlation ID injected per HTTP request via middleware

**Patterns:**
```python
from backend.core.logging_config import get_logger
logger = get_logger(__name__)

# Structured logging with context
logger.info("database_init_started")
logger.info("http_request_received", method=request.method, path=request.url.path)
logger.error(f"[Robot {robot_id}] Erro no Watchdog HFT: {e}")
logger.warning(f"[Robot {robot_id}] Posição órfã encontrada: {direction} {size} @ {avg_price}")
```

**Levels:**
- `logger.info()` for significant events, state changes
- `logger.warning()` for non-fatal issues, deprecated patterns
- `logger.error()` with `exc_info=True` for exceptions
- Debug logging rare - info level is default

**Correlation ID:**
- Added by middleware: `structlog.contextvars.bind_contextvars(correlation_id=correlation_id)`
- Automatically included in all structured log output
- Propagates across async tasks

## Comments

**When to Comment:**
- Complex algorithm explanations: "Verifica stops (High/Low simplificados para preço atual no monitoramento 1s)"
- Non-obvious business logic: "Leverage dinâmico baseado no Consenso"
- Institutional/regulatory requirements: "Garante segurança institucional contra flash-crashes"

**Documentation Style:**
- Module-level docstrings required: `"""Aplicação principal FastAPI — Econofísica Trading System."""`
- Function docstrings for public APIs with Args/Returns
- Brief inline comments over block comments

## Function Design

**Size:**
- Typical functions 30-50 lines
- Complex orchestration functions up to 100+ lines acceptable (e.g., `_robot_loop`)
- Private helper functions kept under 30 lines

**Parameters:**
- Use named arguments for clarity: `executor.check_and_apply_stops(current_price, high_price, low_price)`
- Config dicts passed as single parameter: `robot_config: dict`
- Keyword-only args for optional callbacks: `async def _db_save_trade(..., *, outcome_update: Optional[dict] = None)`
- Type hints used extensively: `def _compute_physics_features(df: pd.DataFrame, current_price: float, params: dict, micro_data: Optional[dict] = None) -> dict:`

**Return Values:**
- Single value or tuple for multi-return: `return True, "OK"` or `return stopped_list`
- Structured dataclasses for complex results: `return FitnessResult(...)`
- Optional returns: `-> Optional[dict]`, `-> None`, `-> bool`
- Dict returns with consistent keys for dict-based APIs: `{"status": "ok", "task_id": "..."}`

## Module Design

**Exports:**
- `__all__` not commonly used - implicit exports via public function names
- Private module functions prefixed with underscore
- Public APIs exposed at module level or via router/factory

**Barrel Files:**
- `backend/core/strategies/__init__.py` exports `get_strategy()` factory
- `backend/api/routes/__init__.py` imports routers for inclusion in app
- `backend/core/__init__.py` minimal - most imports explicit from submodules

**Pydantic Models:**
- Request schemas: `RobotCreate`, `RobotUpdate` in route files
- Response schemas: `RobotResponse` with `model_config = {"from_attributes": True}`
- Field validation: `Field(..., min_length=1)`, `Field(..., gt=0)`, `Field(..., examples=[...])`

**Configuration:**
- Settings managed via `backend/config/settings.py`
- Pydantic BaseSettings with `.env` loading
- Single instance: `settings = _get_settings()`
- Properties for computed values: `@property def cors_origins_list(self) -> list[str]:`

## Async/Await Patterns

**Async Functions:**
- Used for I/O-bound operations: database, API calls, file I/O
- Async context managers for resource cleanup: `async with AsyncSessionLocal() as session:`
- Gathered concurrent tasks: `results = await asyncio.gather(*tasks)`
- Task creation for background work: `asyncio.create_task(_global_watchdog_loop())`

**Exception Handling in Async:**
- CancelledError re-raised to properly propagate: `except asyncio.CancelledError: raise`
- Other exceptions caught and logged: `except Exception as e: logger.error(...)`

---

*Convention analysis: 2026-02-22*
