"""
Uniswap V3 concentrated liquidity math.

Conversions between human-readable prices and tick space,
plus token amount calculations for a given range.
"""

import math

MIN_TICK = -887272
MAX_TICK = 887272


def price_to_tick(price: float, decimals0: int, decimals1: int) -> int:
    """Convert human-readable price (token1/token0) to Uniswap V3 tick."""
    if price <= 0:
        return MIN_TICK
    adjusted = price * (10 ** (decimals0 - decimals1))
    tick = math.floor(math.log(adjusted) / math.log(1.0001))
    return max(MIN_TICK, min(MAX_TICK, tick))


def tick_to_price(tick: int, decimals0: int, decimals1: int) -> float:
    """Convert tick back to human-readable price."""
    adjusted = 1.0001**tick
    return adjusted / (10 ** (decimals0 - decimals1))


def calculate_token_amounts(
    lower_price: float,
    upper_price: float,
    current_price: float,
    capital_usd: float,
    token0_price_usd: float,
    token1_price_usd: float,
) -> dict:
    """
    Calculate required token amounts for concentrated LP position.

    In Uniswap V3 concentrated liquidity:
    - If current_price is within range: need both tokens
    - If current_price < lower_price: 100% token1
    - If current_price > upper_price: 100% token0

    The ratio depends on where current_price sits within the range.
    """
    if current_price <= lower_price:
        # All token1
        amount0_usd = 0.0
        amount1_usd = capital_usd
    elif current_price >= upper_price:
        # All token0
        amount0_usd = capital_usd
        amount1_usd = 0.0
    else:
        # Both tokens needed - ratio depends on position in range
        # Using sqrt price math for V3
        sqrt_lower = math.sqrt(lower_price)
        sqrt_upper = math.sqrt(upper_price)
        sqrt_current = math.sqrt(current_price)

        # Fraction going to token0 vs token1
        # token0 portion ~ (sqrt_upper - sqrt_current) / (sqrt_upper - sqrt_lower)
        # token1 portion ~ (sqrt_current - sqrt_lower) / (sqrt_upper - sqrt_lower)
        range_width = sqrt_upper - sqrt_lower
        if range_width < 1e-10:
            amount0_usd = capital_usd * 0.5
            amount1_usd = capital_usd * 0.5
        else:
            token0_fraction = (sqrt_upper - sqrt_current) / range_width
            token1_fraction = (sqrt_current - sqrt_lower) / range_width
            amount0_usd = capital_usd * token0_fraction
            amount1_usd = capital_usd * token1_fraction

    amount0 = amount0_usd / token0_price_usd if token0_price_usd > 0 else 0.0
    amount1 = amount1_usd / token1_price_usd if token1_price_usd > 0 else 0.0

    return {
        "amount0": amount0,
        "amount1": amount1,
        "amount0_usd": amount0_usd,
        "amount1_usd": amount1_usd,
    }
