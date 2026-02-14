"""Live price endpoints using Bybit API."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi import APIRouter
from utils.price_fetcher import get_current_price

router = APIRouter()

TOKENS = ["WETH", "WBTC", "LINK", "ARB", "wstETH", "USDC", "USDT"]


@router.get("/live")
async def get_live_prices():
    """Return current USD prices for all supported tokens."""
    prices = {}
    for token in TOKENS:
        prices[token] = await get_current_price(token)
    return {"prices": prices, "source": "Bybit"}
