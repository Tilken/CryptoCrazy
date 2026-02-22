# Testing Patterns

**Analysis Date:** 2026-02-22

## Test Framework

**Runner:**
- pytest 8.0.0
- pytest-asyncio 0.23.5 (async test support)
- pytest-cov 4.1.0 (coverage reporting)
- Config: `pytest.ini`

**Assertion Library:**
- Standard pytest assertions: `assert response.status_code == 200`
- No additional assertion library (unittest-style assertions sufficient)

**Run Commands:**
```bash
pytest backend/tests/                    # Run all tests
pytest backend/tests/ -v                 # Verbose output
pytest backend/tests/ -v --cov=backend   # With coverage report
pytest backend/tests/test_api_robots.py  # Single test file
pytest backend/tests/ -k test_create     # Filter by test name
```

**Async Configuration:**
- `pytest.ini` sets `asyncio_mode = auto`
- Tests marked with `@pytest.mark.asyncio` for async functions
- Fixtures use `@pytest_asyncio.fixture` for async setup/teardown

## Test File Organization

**Location:**
- `backend/tests/` directory (co-located separate strategy)
- Not nested alongside source files

**Naming:**
- Test files: `test_*.py` (e.g., `test_api_robots.py`)
- Test classes: `Test*` (e.g., `TestEvaluateGenome`)
- Test functions: `test_*` (e.g., `test_create_robot`)

**Structure:**
```
backend/tests/
├── conftest.py                          # Shared fixtures
├── test_api_robots.py                   # E2E tests for robot CRUD/control
├── test_api_evolution.py                # E2E tests for evolution engine
├── test_integration_backtest.py         # Integration tests for fitness evaluation
├── test_realistic_executor.py           # Executor unit tests
└── test_core.py                         # Core logic unit tests
```

## Test Structure

**Suite Organization:**
```python
@pytest.mark.asyncio
async def test_create_robot(client):
    """POST /api/robots/ cria robô com status 201."""
    payload = {
        "name": "Test Bot",
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "strategy": "combined",
        "strategy_params": {"hurst_window": 100},
        "position_size": 100.0,
        "stop_loss_pct": 2.0,
        "take_profit_pct": 4.0,
        "mode": "paper",
        "capital_initial": 1000.0,
    }
    resp = await client.post("/api/robots/", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Test Bot"
    assert data["symbol"] == "BTCUSDT"
    assert data["status"] == "stopped"
    assert "id" in data
```

**Class-Based Tests:**
```python
class TestEvaluateGenome:
    """Testa evaluate_genome com dados sintéticos."""

    def test_returns_fitness_result(self, sample_ohlcv_df):
        """evaluate_genome retorna FitnessResult válido."""
        genome = StrategyGenome()
        result = evaluate_genome(genome, sample_ohlcv_df, capital=1000.0, position_size=100.0)
        assert isinstance(result, FitnessResult)
        assert isinstance(result.fitness, float)
```

**Patterns:**
- Arrange-Act-Assert structure (setup payload → call → verify response)
- Async/await for async test functions
- Descriptive docstrings for each test
- One assertion focus per test (though multiple related assertions allowed)

## Mocking

**Framework:** unittest.mock (`AsyncMock`, `patch`)

**Patterns:**
```python
from unittest.mock import AsyncMock, patch

# Mock async function
mock_klines = AsyncMock(return_value=sample_ohlcv_df)
with patch("backend.api.routes.evolution.get_klines_central", mock_klines):
    yield mock_klines
```

**What to Mock:**
- External API calls (Bybit, CryptoQuant, etc.)
- Database operations in unit tests (fixture provides in-memory DB)
- File I/O operations
- Time-dependent operations (not visible in current tests)

**What NOT to Mock:**
- Database operations in integration tests (use in-memory SQLite)
- Core business logic (evaluate_genome, scoring, etc.)
- Strategy compute methods (test with real synthetic data)
- Error handling paths (test actual exception flows)

## Fixtures and Factories

**Test Data Generation:**
```python
def generate_synthetic_ohlcv(n_candles: int = 500, seed: int = 42) -> pd.DataFrame:
    """Gera DataFrame OHLCV sintético."""
    rng = np.random.RandomState(seed)
    base = 100.0
    returns = rng.randn(n_candles) * 0.005
    prices = base * np.exp(np.cumsum(returns))

    highs = prices * (1 + rng.rand(n_candles) * 0.01)
    lows = prices * (1 - rng.rand(n_candles) * 0.01)
    opens = prices + rng.randn(n_candles) * 0.1
    volumes = rng.rand(n_candles) * 1e6 + 1e4

    timestamps = pd.date_range("2024-01-01", periods=n_candles, freq="h", tz="UTC")

    df = pd.DataFrame({
        "timestamp": [int(t.timestamp() * 1000) for t in timestamps],
        "open": opens,
        "high": highs,
        "low": lows,
        "close": prices,
        "volume": volumes,
    })
    df["datetime"] = timestamps
    df.set_index("datetime", inplace=True)
    return df
```

**Shared Fixtures (in `conftest.py`):**
```python
@pytest.fixture(scope="session")
def sample_ohlcv_df():
    """DataFrame OHLCV com 500 candles sintéticos."""
    return generate_synthetic_ohlcv(500)

@pytest.fixture(scope="session")
def large_ohlcv_df():
    """DataFrame OHLCV com 1000 candles para testes mais longos."""
    return generate_synthetic_ohlcv(1000, seed=123)
```

**Async Client Fixture:**
```python
@pytest_asyncio.fixture
async def client():
    """httpx.AsyncClient com FastAPI + DB in-memory."""
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from httpx import AsyncClient, ASGITransport

    import backend.database.db as db_module
    from backend.database.db import Base

    # Cria engine in-memory e substitui no módulo
    test_engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    test_session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    original_engine = db_module.engine
    original_session = db_module.AsyncSessionLocal

    db_module.engine = test_engine
    db_module.AsyncSessionLocal = test_session_factory

    # Cria tabelas
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    from backend.api.app import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    # Cleanup
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()

    db_module.engine = original_engine
    db_module.AsyncSessionLocal = original_session
```

**Location:**
- Fixtures in `backend/tests/conftest.py`
- Scope: `session` for expensive setup (synthetic data), `function` for tests needing isolation

## Coverage

**Requirements:** Not enforced (no coverage threshold configured)

**View Coverage:**
```bash
pytest backend/tests/ --cov=backend --cov-report=term-missing
pytest backend/tests/ --cov=backend --cov-report=html  # generates htmlcov/index.html
```

## Test Types

**Unit Tests:**
- Scope: Individual functions/methods (e.g., `evaluate_genome`, `Position.check_stops`, `RiskManager.can_open_position`)
- Approach: Direct function calls with synthetic data
- Found in: `test_integration_backtest.py` (misleading name - includes unit tests for fitness functions)
- Example: `test_returns_fitness_result`, `test_fitness_within_range`

**Integration Tests:**
- Scope: Full workflows end-to-end (e.g., robot CRUD + start/stop, evolution engine start/status)
- Approach: Uses in-memory database, mocks external APIs
- Found in: `test_api_robots.py`, `test_api_evolution.py`, `test_integration_backtest.py`
- Uses fixture: `client` (provides FastAPI app with in-memory DB)
- Example: `test_create_robot`, `test_evolution_start`, `test_walk_forward_returns_result`

**E2E Tests:**
- Not found in current test suite
- Would require live Bybit connection, not present
- Only paper/mock mode tested

## Common Patterns

**Testing Async HTTP Endpoints:**
```python
@pytest.mark.asyncio
async def test_create_robot(client):
    """POST /api/robots/ cria robô com status 201."""
    payload = {...}
    resp = await client.post("/api/robots/", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Test Bot"
```

**Testing Data Evaluation:**
```python
def test_returns_fitness_result(self, sample_ohlcv_df):
    """evaluate_genome retorna FitnessResult válido."""
    genome = StrategyGenome()
    result = evaluate_genome(genome, sample_ohlcv_df, capital=1000.0, position_size=100.0)
    assert isinstance(result, FitnessResult)
    assert isinstance(result.fitness, float)
    assert isinstance(result.sharpe, float)
    assert isinstance(result.n_trades, int)
    assert result.n_trades >= 0
```

**Testing Error Conditions:**
```python
def test_short_data_returns_error(self):
    """Dados curtos devem retornar erro ou fitness muito baixo."""
    import pandas as pd
    short_df = pd.DataFrame({
        "open": [100.0] * 10,
        "high": [101.0] * 10,
        "low": [99.0] * 10,
        "close": [100.0] * 10,
        "volume": [1000.0] * 10,
    })
    genome = StrategyGenome()
    result = evaluate_genome(genome, short_df)
    assert result.fitness <= -1.0
```

**Testing Multiple Scenarios:**
```python
def test_different_genomes_different_results(self, sample_ohlcv_df):
    """Genomas diferentes devem produzir resultados potencialmente diferentes."""
    g1 = StrategyGenome(hurst_window=50, kalman_q=0.01)
    g2 = StrategyGenome(hurst_window=150, kalman_q=0.1)
    r1 = evaluate_genome(g1, sample_ohlcv_df)
    r2 = evaluate_genome(g2, sample_ohlcv_df)
    assert isinstance(r1, FitnessResult)
    assert isinstance(r2, FitnessResult)
```

**Testing List/Collection Operations:**
```python
@pytest.mark.asyncio
async def test_list_robots(client):
    """GET /api/robots/ lista robôs criados."""
    # Cria um robô primeiro
    await client.post("/api/robots/", json={...})
    resp = await client.get("/api/robots/")
    assert resp.status_code == 200
    robots = resp.json()
    assert isinstance(robots, list)
    assert len(robots) >= 1
    assert any(r["name"] == "List Bot" for r in robots)
```

## Test Organization Guidelines

**When writing new tests:**

1. **Unit test scope:** Single function, no external calls. Use synthetic data fixtures.
2. **Integration test scope:** Full API endpoint or workflow. Use in-memory database (`client` fixture).
3. **Mock external APIs:** Bybit, CryptoQuant, any HTTP-based service
4. **Use fixtures** from `conftest.py`: `sample_ohlcv_df`, `large_ohlcv_df`, `client`, `mock_klines_central`
5. **Follow naming:** `test_descriptive_action` (e.g., `test_create_robot_with_invalid_symbol`)
6. **One focus per test:** If testing multiple behaviors, split into separate tests
7. **Descriptive docstrings:** First line explains what is being tested, why it matters
8. **Assert messages:** Use `assert result == expected, f"Expected {expected}, got {result}"`

---

*Testing analysis: 2026-02-22*
