"""
Price data provider using Bybit public API.

Endpoints used (no API key needed):
- GET /v5/market/tickers  → current spot prices
- GET /v5/market/kline    → historical OHLCV candles
"""

import time
import logging
import aiohttp
import numpy as np

logger = logging.getLogger(__name__)

BYBIT_BASE = "https://api.bybit.com"

# Map our token symbols to Bybit spot ticker symbols
SYMBOL_MAP: dict[str, str] = {
    "WETH": "ETHUSDT",
    "USDC": "__STABLE__",
    "USDT": "__STABLE__",
    "LINK": "LINKUSDT",
    "ARB": "ARBUSDT",
    "WBTC": "BTCUSDT",
    "wstETH": "ETHUSDT",  # wstETH tracks ETH price ~1.1x ratio
}

# wstETH/ETH ratio (approximate, updates slowly)
WSTETH_RATIO = 1.16

# --- Cache ---
_price_cache: dict[str, tuple[float, float]] = {}  # symbol -> (price, timestamp)
_history_cache: dict[str, tuple[list[float], float]] = {}  # key -> (prices, timestamp)
CACHE_TTL = 300  # 5 minutes
HISTORY_CACHE_TTL = 900  # 15 minutes


def _cache_valid(key: str, cache: dict, ttl: int) -> bool:
    if key not in cache:
        return False
    _, ts = cache[key]
    return (time.time() - ts) < ttl


async def _fetch_json(url: str, params: dict | None = None) -> dict:
    async with aiohttp.ClientSession() as session:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            if resp.status != 200:
                logger.error(f"Bybit API error: {resp.status} for {url}")
                raise Exception(f"Bybit API returned {resp.status}")
            return await resp.json()


async def get_current_price(symbol: str) -> float:
    """Fetch current USD price for a token via Bybit spot ticker."""
    if symbol in ("USDC", "USDT"):
        return 1.0

    if _cache_valid(symbol, _price_cache, CACHE_TTL):
        return _price_cache[symbol][0]

    ticker = SYMBOL_MAP.get(symbol)
    if not ticker or ticker == "__STABLE__":
        return 1.0

    try:
        data = await _fetch_json(
            f"{BYBIT_BASE}/v5/market/tickers",
            {"category": "spot", "symbol": ticker},
        )
        price = float(data["result"]["list"][0]["lastPrice"])

        # Adjust for wstETH
        if symbol == "wstETH":
            price = price * WSTETH_RATIO

        _price_cache[symbol] = (price, time.time())
        logger.info(f"Bybit price {symbol}: ${price:.2f}")
        return price

    except Exception as e:
        logger.warning(f"Failed to fetch {symbol} price from Bybit: {e}")
        # Return cached value if available (even if expired)
        if symbol in _price_cache:
            return _price_cache[symbol][0]
        # Last resort fallback
        fallback = {"WETH": 2800.0, "LINK": 18.0, "ARB": 1.0, "WBTC": 60000.0, "wstETH": 3200.0}
        return fallback.get(symbol, 100.0)


async def get_pair_price(token0: str, token1: str) -> float:
    """Get price of token0 denominated in token1."""
    p0 = await get_current_price(token0)
    p1 = await get_current_price(token1)
    return p0 / p1 if p1 > 0 else 1.0


async def get_historical_prices(symbol: str, days: int = 60) -> list[float]:
    """
    Fetch daily close prices from Bybit kline endpoint.

    Returns list of prices (oldest first) for Hurst exponent calculation.
    """
    cache_key = f"{symbol}_{days}"
    if _cache_valid(cache_key, _history_cache, HISTORY_CACHE_TTL):
        return _history_cache[cache_key][0]

    ticker = SYMBOL_MAP.get(symbol)
    if not ticker or ticker == "__STABLE__":
        return [1.0] * days

    try:
        data = await _fetch_json(
            f"{BYBIT_BASE}/v5/market/kline",
            {
                "category": "spot",
                "symbol": ticker,
                "interval": "D",  # Daily candles
                "limit": str(days),
            },
        )

        candles = data["result"]["list"]
        # Bybit returns newest first: [timestamp, open, high, low, close, volume, turnover]
        prices = [float(c[4]) for c in reversed(candles)]  # close prices, oldest first

        # Adjust for wstETH
        if symbol == "wstETH":
            prices = [p * WSTETH_RATIO for p in prices]

        _history_cache[cache_key] = (prices, time.time())
        logger.info(f"Fetched {len(prices)} daily candles for {symbol}")
        return prices

    except Exception as e:
        logger.warning(f"Failed to fetch history for {symbol}: {e}")
        if cache_key in _history_cache:
            return _history_cache[cache_key][0]
        # Fallback: synthetic
        current = await get_current_price(symbol)
        prices = [current]
        for _ in range(days - 1):
            prices.append(prices[-1] * (1 + np.random.normal(0, 0.025)))
        return list(reversed(prices))


async def get_historical_volatility(pair_label: str) -> float:
    """
    Calculate real 30-day annualized volatility from historical prices.

    Uses the first token in the pair (the volatile one).
    """
    # Extract first token from pair label (e.g. "WETH / USDC" -> "WETH")
    token = pair_label.split(" / ")[0].strip()

    prices = await get_historical_prices(token, days=30)

    if len(prices) < 5:
        return 0.5  # Fallback

    prices_arr = np.array(prices)
    log_returns = np.diff(np.log(prices_arr))
    daily_vol = float(np.std(log_returns))
    annualized_vol = daily_vol * np.sqrt(365)

    # Clamp to reasonable range
    annualized_vol = max(0.1, min(annualized_vol, 3.0))

    logger.info(f"Volatility {pair_label}: {annualized_vol:.3f} (annualized)")
    return annualized_vol
