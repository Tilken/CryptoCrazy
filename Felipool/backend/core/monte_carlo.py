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
) -> dict:
    """
    Estimate LP P&L across all simulated paths.

    Model:
    1. Impermanent Loss from price divergence
    2. Fee income from pool activity (simplified: proportional to volatility)
    3. Net P&L = fees - IL

    Returns dict with profit_probability, expected_apy, percentiles.
    """
    days = price_paths.shape[1]
    final_prices = price_paths[:, -1]

    # --- Impermanent Loss ---
    # IL = 2*sqrt(price_ratio) / (1 + price_ratio) - 1
    price_ratio = final_prices / initial_price
    il_factor = 2 * np.sqrt(price_ratio) / (1 + price_ratio) - 1
    il_loss = capital_usd * il_factor  # negative values = loss

    # --- Fee Income (simplified) ---
    # Realized volatility along each path drives volume
    daily_returns = np.diff(
        np.column_stack([np.full(price_paths.shape[0], initial_price), price_paths]),
        axis=1,
    ) / np.column_stack([np.full(price_paths.shape[0], initial_price), price_paths[:, :-1]])

    realized_vol = np.std(daily_returns, axis=1)  # per-path daily vol

    fee_rate = fee_tier_bps / 10_000
    # Fee income scales with: capital * fee_rate * turnover * days
    # Turnover proxy: realized_vol * sqrt(365) normalized
    daily_turnover = 0.08 + realized_vol * 2  # 8-30% daily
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
