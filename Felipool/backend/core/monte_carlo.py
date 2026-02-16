"""
Monte Carlo engine using Geometric Brownian Motion (GBM).

dS = mu*S*dt + sigma*S*dW

Where:
- S = price
- mu = drift (expected return)
- sigma = volatility (annualized)
- dW = Wiener process increment
"""

import numpy as np
from dataclasses import dataclass


@dataclass
class SimulationParams:
    current_price: float
    volatility: float  # Annualized (e.g. 0.8 = 80%)
    drift: float  # Expected annual return (0.0 = neutral)
    time_horizon_days: int = 30
    num_simulations: int = 10000


def simulate_price_paths(params: SimulationParams) -> np.ndarray:
    """
    Generate price paths using GBM.

    Returns: ndarray of shape (num_simulations, time_horizon_days)
    """
    dt = 1 / 365
    n = params.time_horizon_days

    Z = np.random.standard_normal((params.num_simulations, n))

    drift_term = (params.drift - 0.5 * params.volatility**2) * dt
    diffusion_term = params.volatility * np.sqrt(dt) * Z

    log_returns = drift_term + diffusion_term
    price_paths = params.current_price * np.exp(np.cumsum(log_returns, axis=1))

    return price_paths


def calculate_lp_pnl(
    price_paths: np.ndarray,
    lower_price: float,
    upper_price: float,
    capital_usd: float,
    fee_tier_bps: int,
    initial_price: float,
    daily_fee_yield: float | None = None,
    pool_tvl_usd: float = 0.0,
) -> dict:
    """
    Estimate LP P&L across all simulated paths.

    Model:
    1. Impermanent Loss from price divergence
    2. Fee income from real pool data (daily_fee_yield) or fallback proxy
    3. Net P&L = fees - IL

    Args:
        daily_fee_yield: Real daily fee yield (feesUSD / tvlUSD) from subgraph.
                         If None, falls back to a conservative volatility-based proxy.
        pool_tvl_usd: Pool TVL in USD, used for concentration boost calculation.

    Returns dict with profit_probability, expected_apy, percentiles.
    """
    days = price_paths.shape[1]
    final_prices = price_paths[:, -1]

    # --- Impermanent Loss ---
    # IL = 2*sqrt(price_ratio) / (1 + price_ratio) - 1
    price_ratio = final_prices / initial_price
    il_factor = 2 * np.sqrt(price_ratio) / (1 + price_ratio) - 1
    il_loss = capital_usd * il_factor  # negative values = loss

    # --- Fee Income ---
    if daily_fee_yield is not None and daily_fee_yield > 0:
        # Real fee yield from subgraph: feesUSD / tvlUSD per day
        # This already accounts for the actual volume in this specific pool.
        #
        # Concentration boost: concentrated LPs earn proportionally more than
        # full-range LPs. Our range covers (upper-lower)/(price*4) of the
        # typical full range, so fees are amplified.
        range_width = (upper_price - lower_price) / initial_price
        # A full-range LP covers roughly ±200% = 4x. Narrower range = higher yield.
        # Clamp concentration boost between 1x and 10x to be conservative.
        concentration_boost = min(max(4.0 / max(range_width, 0.4), 1.0), 10.0)

        # Daily fee income = capital * daily_yield * concentration_boost
        base_daily_fee = capital_usd * daily_fee_yield * concentration_boost
        fee_income = np.full(price_paths.shape[0], base_daily_fee * days)
    else:
        # Fallback: conservative volatility-based proxy
        # Use a much more conservative estimate than before
        daily_returns = np.diff(
            np.column_stack([np.full(price_paths.shape[0], initial_price), price_paths]),
            axis=1,
        ) / np.column_stack([np.full(price_paths.shape[0], initial_price), price_paths[:, :-1]])

        realized_vol = np.std(daily_returns, axis=1)
        fee_rate = fee_tier_bps / 10_000
        # Conservative: low base turnover, small vol multiplier
        daily_turnover = 0.02 + realized_vol * 0.5  # 2-5% daily (was 8-30%!)
        fee_income = capital_usd * fee_rate * daily_turnover * days

    # --- In-range adjustment ---
    # Count fraction of days price stayed in range per path
    in_range_mask = (price_paths >= lower_price) & (price_paths <= upper_price)
    in_range_fraction = in_range_mask.mean(axis=1)

    # Fee income only earned while in range
    fee_income_adjusted = fee_income * in_range_fraction

    # --- Net P&L ---
    net_pnl = fee_income_adjusted + il_loss
    returns = net_pnl / capital_usd

    # Filter paths where position was in range at least some time
    valid_mask = in_range_fraction > 0.1
    valid_returns = returns[valid_mask]

    if len(valid_returns) == 0:
        return {
            "profit_probability": 0.0,
            "expected_apy": 0.0,
            "percentiles": (0.0, 0.0, 0.0),
        }

    profit_prob = float((valid_returns > 0).sum() / len(valid_returns) * 100)
    mean_return = float(valid_returns.mean())
    annualized = mean_return * (365 / days) * 100

    p5, p50, p95 = np.percentile(valid_returns * 100, [5, 50, 95])

    return {
        "profit_probability": round(profit_prob, 1),
        "expected_apy": round(annualized, 1),
        "percentiles": (round(float(p5), 1), round(float(p50), 1), round(float(p95), 1)),
    }
