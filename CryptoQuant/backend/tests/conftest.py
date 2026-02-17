"""
Shared fixtures for CryptoQuant backend integration tests.
"""

import sys
from pathlib import Path

# Ensure correct paths for imports (same as paths.py helper)
_backend = Path(__file__).resolve().parents[1]      # backend/
_api = _backend / "api"
_workspace = _backend.parents[1]                     # CryptoCrazy/

for p in (str(_workspace), str(_backend), str(_api)):
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest
import numpy as np
from unittest.mock import AsyncMock, MagicMock, patch


def _make_synthetic_ohlcv(n_candles: int = 500):
    """Generate synthetic OHLCV data for testing."""
    np.random.seed(42)
    base_price = 50000.0
    returns = np.random.normal(0, 0.002, n_candles)
    close = base_price * np.cumprod(1 + returns)
    high = close * (1 + np.abs(np.random.normal(0, 0.001, n_candles)))
    low = close * (1 - np.abs(np.random.normal(0, 0.001, n_candles)))
    open_ = close * (1 + np.random.normal(0, 0.0005, n_candles))
    volume = np.random.uniform(100, 10000, n_candles)

    now = int(1700000000)
    timestamps = np.array([now + i * 3600 for i in range(n_candles)])

    data = np.column_stack([open_, high, low, close, volume])
    prices = close.copy()
    return data, prices, timestamps


@pytest.fixture()
def synthetic_ohlcv():
    """Return (data, prices, timestamps) of synthetic market data."""
    return _make_synthetic_ohlcv()


@pytest.fixture()
def patch_download_cache(synthetic_ohlcv):
    """
    Patch download_and_cache_historical_data globally so no real API calls
    are made. Returns the (data, prices, timestamps, issues) tuple.
    """
    data, prices, timestamps = synthetic_ohlcv

    async def _fake_download(*args, **kwargs):
        return data, prices, timestamps, []

    with patch(
        "database.market_data_cache.download_and_cache_historical_data",
        new=_fake_download,
    ) as mock:
        yield mock


@pytest.fixture()
def client(patch_download_cache):
    """
    Provide a synchronous TestClient for the FastAPI app.
    Patches out real data downloading so tests are offline.
    """
    from api.app import app
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        yield c
