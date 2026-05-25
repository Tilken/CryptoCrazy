"""
Fixtures compartilhadas para testes E2E e integração.

Provê:
  - client: httpx.AsyncClient com DB in-memory (sem Bybit real)
  - mock_klines_central: mock do get_klines_central
  - sample_ohlcv_df / large_ohlcv_df: DataFrames sintéticos
"""
import sys
import os
from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
import pytest
import pytest_asyncio

# ---------------------------------------------------------------------------
# Path setup
# ---------------------------------------------------------------------------
_ECONO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ECONO_ROOT not in sys.path:
    sys.path.insert(0, _ECONO_ROOT)


# v2 2026-05-25: testes legacy abrem+fecham posições imediatamente. O gate
# min_hold_hours=4h (default em produção) os quebra. Em ambiente de teste, o
# default vira 0h. Testes específicos sobrescrevem via monkeypatch.
@pytest.fixture(autouse=True)
def _disable_min_hold_for_tests():
    from backend.config.settings import settings
    saved = settings.min_hold_hours
    settings.min_hold_hours = 0.0
    yield
    settings.min_hold_hours = saved


# ---------------------------------------------------------------------------
# Synthetic OHLCV data generator
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def sample_ohlcv_df():
    """DataFrame OHLCV com 500 candles sintéticos."""
    return generate_synthetic_ohlcv(500)


@pytest.fixture(scope="session")
def large_ohlcv_df():
    """DataFrame OHLCV com 1000 candles para testes mais longos."""
    return generate_synthetic_ohlcv(1000, seed=123)


@pytest_asyncio.fixture
async def client():
    """
    httpx.AsyncClient com FastAPI + DB in-memory.

    Substitui o engine/session do módulo db.py inteiro para que
    tanto get_db quanto init_db usem o banco de testes.
    """
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from httpx import AsyncClient, ASGITransport

    import backend.database.db as db_module
    from backend.database.db import Base
    import backend.database.models  # noqa: F401 — registra modelos no metadata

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


@pytest_asyncio.fixture
async def auth_client(client):
    """
    httpx.AsyncClient com token JWT válido para testes autenticados.
    Gera um token usando o create_token do auth module.
    """
    from backend.api.auth import create_token
    token = create_token(subject="test-user")
    client.headers["Authorization"] = f"Bearer {token}"
    yield client
    # Limpa header apos teste
    client.headers.pop("Authorization", None)


@pytest.fixture
def mock_klines_central(sample_ohlcv_df):
    """Mock do get_klines_central retornando dados sintéticos em todos os módulos."""
    mock = AsyncMock(return_value=sample_ohlcv_df)
    with patch("backend.api.routes.evolution.get_klines_central", mock), \
         patch("backend.api.routes.backtest.get_klines_central", mock):
        yield mock
