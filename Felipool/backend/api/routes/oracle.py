"""Oracle computation endpoint."""

import sys
from pathlib import Path

# Add backend root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import asyncio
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
from routes.pools import get_pool_stats

router = APIRouter()

# Arbitrum One token addresses (for subgraph queries)
TOKEN_ADDRESSES = {
    "WETH": "0x82aF49447D8a07e3bd95BD0d56f35241523fBab1",
    "USDC": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
    "USDT": "0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9",
    "LINK": "0xf97f4df75117a78c1A5a0DBb814Af92458539FB4",
    "ARB": "0x912CE59144191C1204E64559FE8253a0e49E6548",
    "WBTC": "0x2f2a2543B76A4166549F7aaB2e75Bef0aefC5B0f",
    "wstETH": "0x5979D7b546E38E414F7E9822514be443A4800529",
}

PAIRS = [
    {"token0": "WETH", "token1": "USDC", "label": "WETH / USDC", "d0": 18, "d1": 6},
    {"token0": "WETH", "token1": "LINK", "label": "WETH / LINK", "d0": 18, "d1": 18},
    {"token0": "wstETH", "token1": "WETH", "label": "wstETH / WETH", "d0": 18, "d1": 18},
    {"token0": "WETH", "token1": "ARB", "label": "WETH / ARB", "d0": 18, "d1": 18},
    {"token0": "WBTC", "token1": "WETH", "label": "WBTC / WETH", "d0": 8, "d1": 18},
    {"token0": "WETH", "token1": "USDT", "label": "WETH / USDT", "d0": 18, "d1": 6},
]

# fee_bps maps to Uniswap V3 Solidity fee values: 1→100, 5→500, 30→3000, 100→10000
FEE_TIERS = [
    {"fee_bps": 1, "fee_percent": "0.01%", "fee_solidity": 100},
    {"fee_bps": 5, "fee_percent": "0.05%", "fee_solidity": 500},
    {"fee_bps": 30, "fee_percent": "0.3%", "fee_solidity": 3000},
    {"fee_bps": 100, "fee_percent": "1%", "fee_solidity": 10000},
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

        # 3. Range: use custom if provided, otherwise auto-calculate (asymmetric)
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

            # Asymmetric range based on market regime
            # Determine recent price trend from historical data
            trend_return = (hist_prices[-1] / hist_prices[0]) - 1 if len(hist_prices) > 1 else 0

            if hurst < 0.45:
                # Mean-reverting: symmetric range
                down_frac, up_frac = 0.5, 0.5
            elif hurst > 0.55:
                # Trending: skew towards trend direction
                if trend_return > 0:
                    down_frac, up_frac = 0.35, 0.65  # tighter below, wider above
                else:
                    down_frac, up_frac = 0.65, 0.35  # wider below, tighter above
            else:
                # Random walk: slight skew
                if trend_return > 0:
                    down_frac, up_frac = 0.40, 0.60
                else:
                    down_frac, up_frac = 0.60, 0.40

            lower_price = current_price * (1 - range_pct * down_frac)
            upper_price = current_price * (1 + range_pct * up_frac)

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

        # 5. Evaluate fee tiers with REAL fee data from subgraph
        t0_addr = TOKEN_ADDRESSES.get(t0, "")
        t1_addr = TOKEN_ADDRESSES.get(t1, "")

        # Fetch pool stats (TVL + daily fee yield) for all tiers in parallel
        stats_tasks = [
            get_pool_stats(t0_addr, t1_addr, ft["fee_solidity"])
            for ft in FEE_TIERS
        ]
        stats_results = await asyncio.gather(*stats_tasks, return_exceptions=True)

        tier_results = []
        for i, ft in enumerate(FEE_TIERS):
            stats = stats_results[i] if not isinstance(stats_results[i], Exception) else {}
            tvl = stats.get("tvl_usd", 0.0) if isinstance(stats, dict) else 0.0
            daily_fee_yield = stats.get("daily_fee_yield", 0.0) if isinstance(stats, dict) else 0.0

            pnl = calculate_lp_pnl(
                paths, lower_price, upper_price,
                request.capital_usd, ft["fee_bps"], current_price,
                daily_fee_yield=daily_fee_yield if tvl > 0 else None,
                pool_tvl_usd=tvl,
            )
            tier_results.append({**ft, **pnl, "tvl_usd": tvl})

        # Fee tier override: user forces a specific tier
        if request.fee_tier_override is not None:
            override_match = [t for t in tier_results if t["fee_bps"] == request.fee_tier_override]
            if override_match:
                best = override_match[0]
            else:
                raise HTTPException(status_code=400, detail=f"Invalid fee tier: {request.fee_tier_override}")
        else:
            # Liquidity-weighted ranking
            # Normalize TVLs across tiers to [0, 1]
            max_tvl = max((t["tvl_usd"] for t in tier_results), default=1.0)
            if max_tvl > 0:
                for t in tier_results:
                    norm_liq = t["tvl_usd"] / max_tvl
                    # Score = APY * (0.3 + 0.7 * normalized_liquidity)
                    # Tiers with 0 liquidity get 30% weight, max liquidity gets 100%
                    t["score"] = t["expected_apy"] * (0.3 + 0.7 * norm_liq)
            else:
                # No liquidity data available, fall back to APY only
                for t in tier_results:
                    t["score"] = t["expected_apy"]

            best = max(tier_results, key=lambda x: x["score"])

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
