"""Oracle computation endpoint."""

import sys
from pathlib import Path

# Add backend root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import numpy as np
from fastapi import APIRouter, HTTPException

from core.models import (
    OracleRequest,
    OracleResult,
    FeeTier,
    PriceRange,
    TokenAmounts,
)
from core.monte_carlo import simulate_price_paths, calculate_lp_pnl, SimulationParams
from core.hurst import calculate_hurst_exponent
from core.uniswap_math import price_to_tick, calculate_token_amounts
from utils.price_fetcher import (
    get_pair_price,
    get_current_price,
    get_historical_volatility,
    get_historical_prices,
)

router = APIRouter()

PAIRS = [
    {"token0": "WETH", "token1": "USDC", "label": "WETH / USDC", "d0": 18, "d1": 6},
    {"token0": "WETH", "token1": "LINK", "label": "WETH / LINK", "d0": 18, "d1": 18},
    {"token0": "wstETH", "token1": "WETH", "label": "wstETH / WETH", "d0": 18, "d1": 18},
    {"token0": "WETH", "token1": "ARB", "label": "WETH / ARB", "d0": 18, "d1": 18},
    {"token0": "WBTC", "token1": "WETH", "label": "WBTC / WETH", "d0": 8, "d1": 18},
    {"token0": "WETH", "token1": "USDT", "label": "WETH / USDT", "d0": 18, "d1": 6},
]

FEE_TIERS = [
    {"fee_bps": 1, "fee_percent": "0.01%"},
    {"fee_bps": 5, "fee_percent": "0.05%"},
    {"fee_bps": 30, "fee_percent": "0.3%"},
    {"fee_bps": 100, "fee_percent": "1%"},
]


@router.post("/compute", response_model=OracleResult)
async def compute_oracle(request: OracleRequest):
    """
    Run Monte Carlo + Hurst analysis for an LP position.

    Steps:
    1. Fetch prices & volatility
    2. Calculate Hurst exponent
    3. Determine optimal range from risk appetite
    4. Run 10k Monte Carlo paths
    5. Evaluate each fee tier
    6. Select best tier & calculate token amounts
    """
    if request.pair_index < 0 or request.pair_index >= len(PAIRS):
        raise HTTPException(status_code=400, detail="Invalid pair index")
    if request.capital_usd < 100:
        raise HTTPException(status_code=400, detail="Minimum capital is $100")

    pair = PAIRS[request.pair_index]
    t0, t1 = pair["token0"], pair["token1"]

    try:
        # 1. Market data
        current_price = await get_pair_price(t0, t1)
        t0_usd = await get_current_price(t0)
        t1_usd = await get_current_price(t1)
        volatility = await get_historical_volatility(pair["label"])

        # 2. Hurst exponent
        hist_prices = await get_historical_prices(t0, days=60)
        hurst = calculate_hurst_exponent(np.array(hist_prices))

        # 3. Range: use custom if provided, otherwise auto-calculate
        if request.custom_lower_price is not None and request.custom_upper_price is not None:
            # User-defined range
            lower_price = request.custom_lower_price
            upper_price = request.custom_upper_price
            if lower_price >= upper_price:
                raise HTTPException(status_code=400, detail="Lower price must be less than upper price")
            if lower_price <= 0:
                raise HTTPException(status_code=400, detail="Lower price must be positive")
            range_pct = (upper_price - lower_price) / current_price
        else:
            # Auto-calculate from risk + volatility + hurst
            risk = request.risk_appetite / 100  # 0..1
            base_range = 0.05 + risk * 0.55  # 5% to 60%
            vol_adj = 0.5 + volatility  # higher vol -> wider
            hurst_adj = 1.0 if hurst < 0.5 else 1.3  # trending -> wider
            range_pct = min(base_range * vol_adj * hurst_adj, 2.0)
            lower_price = current_price * (1 - range_pct / 2)
            upper_price = current_price * (1 + range_pct / 2)

        lower_tick = price_to_tick(lower_price, pair["d0"], pair["d1"])
        upper_tick = price_to_tick(upper_price, pair["d0"], pair["d1"])

        # 4. Monte Carlo
        sim = SimulationParams(
            current_price=current_price,
            volatility=volatility,
            drift=0.0,
            time_horizon_days=30,
            num_simulations=10_000,
        )
        paths = simulate_price_paths(sim)

        # 5. Evaluate fee tiers
        tier_results = []
        for ft in FEE_TIERS:
            pnl = calculate_lp_pnl(
                paths, lower_price, upper_price,
                request.capital_usd, ft["fee_bps"], current_price,
            )
            tier_results.append({**ft, **pnl})

        best = max(tier_results, key=lambda x: x["expected_apy"])

        recommended = FeeTier(
            fee_bps=best["fee_bps"],
            fee_percent=best["fee_percent"],
        )
        alternatives = [
            FeeTier(fee_bps=t["fee_bps"], fee_percent=t["fee_percent"])
            for t in tier_results
            if t["fee_bps"] != best["fee_bps"]
        ]

        # 6. Token amounts
        amounts = calculate_token_amounts(
            lower_price, upper_price, current_price,
            request.capital_usd, t0_usd, t1_usd,
        )

        # IL risk from hurst
        if hurst < 0.4:
            il_risk = "Low"
        elif hurst < 0.6:
            il_risk = "Medium"
        else:
            il_risk = "High"

        return OracleResult(
            profit_probability=best["profit_probability"],
            estimated_apy=best["expected_apy"],
            impermanent_loss_risk=il_risk,
            hurst_exponent=round(hurst, 3),
            price_range=PriceRange(
                lower_price=round(lower_price, 6),
                upper_price=round(upper_price, 6),
                current_price=round(current_price, 6),
                range_percent=round(range_pct * 100, 1),
                lower_tick=lower_tick,
                upper_tick=upper_tick,
            ),
            recommended_fee_tier=recommended,
            alternative_fee_tiers=alternatives,
            token_amounts=TokenAmounts(
                token0_symbol=t0,
                token0_amount=round(amounts["amount0"], 6),
                token0_usd_value=round(amounts["amount0_usd"], 2),
                token1_symbol=t1,
                token1_amount=round(amounts["amount1"], 6),
                token1_usd_value=round(amounts["amount1_usd"], 2),
            ),
            network="Arbitrum One",
            network_chain_id=42161,
            simulation_runs=sim.num_simulations,
            time_horizon_days=sim.time_horizon_days,
            confidence_interval=(
                round(best["percentiles"][0], 1),
                round(best["percentiles"][2], 1),
            ),
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Oracle computation failed: {str(e)}")
