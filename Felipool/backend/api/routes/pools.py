"""Pool data via Uniswap V3 Subgraph (Arbitrum)"""

import time
import aiohttp
from fastapi import APIRouter, Query

router = APIRouter()

# Cache for pool stats and TVL (5-min TTL to reduce subgraph load)
_pool_stats_cache: dict[str, tuple[dict, float]] = {}
_pool_tvl_cache: dict[str, tuple[float, float]] = {}
CACHE_TTL = 300  # 5 minutes


def _cache_key(t0: str, t1: str, fee: int) -> str:
    return f"{t0}_{t1}_{fee}"


def _cache_valid(ts: float) -> bool:
    return (time.time() - ts) < CACHE_TTL


# Uniswap V3 Subgraph on The Graph (decentralized network)
SUBGRAPH_URL = "https://gateway.thegraph.com/api/subgraphs/id/5zvR82QoaXYFyDEKLZ9t6v9adgnptxYpKpSbxtgVENFV"

# Fallback: hosted service
SUBGRAPH_FALLBACK = "https://api.thegraph.com/subgraphs/name/ianlapham/arbitrum-minimal"


async def _query_subgraph(query: str) -> dict | None:
    """Try primary subgraph, fall back to hosted service."""
    for url in [SUBGRAPH_URL, SUBGRAPH_FALLBACK]:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url, json={"query": query}, timeout=aiohttp.ClientTimeout(total=10)
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        if "data" in data:
                            return data["data"]
        except Exception:
            continue
    return None


async def get_pool_stats(token0_address: str, token1_address: str, fee: int) -> dict:
    """Get pool TVL, volume, and daily fee yield from the subgraph.

    Returns dict with: tvl_usd, volume_usd, daily_fee_yield (feesUSD/tvlUSD avg over 7d).
    Uses 5-min cache to reduce subgraph load.
    """
    t0 = token0_address.lower()
    t1 = token1_address.lower()
    key = _cache_key(t0, t1, fee)
    if key in _pool_stats_cache:
        cached, ts = _pool_stats_cache[key]
        if _cache_valid(ts):
            return cached

    # First get the pool address and TVL
    pool_query = f"""
    {{
      pools(
        where: {{
          token0_in: ["{t0}", "{t1}"],
          token1_in: ["{t0}", "{t1}"],
          feeTier: "{fee}"
        }},
        first: 1,
        orderBy: totalValueLockedUSD,
        orderDirection: desc
      ) {{
        id
        totalValueLockedUSD
        volumeUSD
      }}
    }}
    """
    data = await _query_subgraph(pool_query)
    if not data or not data.get("pools") or len(data["pools"]) == 0:
        return {"tvl_usd": 0.0, "volume_usd": 0.0, "daily_fee_yield": 0.0}

    pool = data["pools"][0]
    tvl = float(pool.get("totalValueLockedUSD", 0))
    volume = float(pool.get("volumeUSD", 0))
    pool_id = pool["id"]

    # Now get 7-day fee data to calculate average daily fee yield
    day_query = f"""
    {{
      poolDayDatas(
        where: {{ pool: "{pool_id}" }},
        orderBy: date,
        orderDirection: desc,
        first: 7
      ) {{
        feesUSD
        tvlUSD
      }}
    }}
    """
    day_data = await _query_subgraph(day_query)

    daily_fee_yield = 0.0
    if day_data and day_data.get("poolDayDatas"):
        days = day_data["poolDayDatas"]
        # Calculate average daily fee yield = avg(feesUSD / tvlUSD) over available days
        yields = []
        for d in days:
            d_tvl = float(d.get("tvlUSD", 0))
            d_fees = float(d.get("feesUSD", 0))
            if d_tvl > 0:
                yields.append(d_fees / d_tvl)
        if yields:
            daily_fee_yield = sum(yields) / len(yields)

    result = {
        "tvl_usd": tvl,
        "volume_usd": volume,
        "daily_fee_yield": daily_fee_yield,
    }
    _pool_stats_cache[key] = (result, time.time())
    return result


async def get_pool_tvl(token0_address: str, token1_address: str, fee: int) -> float:
    """Get TVL (USD) for a specific pool. Returns 0 if pool not found.

    Uses 5-min cache to reduce subgraph load.
    """
    t0 = token0_address.lower()
    t1 = token1_address.lower()
    key = _cache_key(t0, t1, fee)
    if key in _pool_tvl_cache:
        cached, ts = _pool_tvl_cache[key]
        if _cache_valid(ts):
            return cached

    query = f"""
    {{
      pools(
        where: {{
          token0_in: ["{t0}", "{t1}"],
          token1_in: ["{t0}", "{t1}"],
          feeTier: "{fee}"
        }},
        first: 1,
        orderBy: totalValueLockedUSD,
        orderDirection: desc
      ) {{
        totalValueLockedUSD
      }}
    }}
    """
    data = await _query_subgraph(query)
    if not data or not data.get("pools") or len(data["pools"]) == 0:
        tvl = 0.0
    else:
        tvl = float(data["pools"][0].get("totalValueLockedUSD", 0))
    _pool_tvl_cache[key] = (tvl, time.time())
    return tvl


@router.get("/info")
async def pool_info(
    token0: str = Query(..., description="Token0 address"),
    token1: str = Query(..., description="Token1 address"),
    fee: int = Query(..., description="Fee tier (100, 500, 3000, 10000)"),
):
    """Get pool TVL, volume, and fee APR from the subgraph."""
    t0 = token0.lower()
    t1 = token1.lower()

    # Uniswap V3 pool address is deterministic but querying by tokens+fee is easier
    query = f"""
    {{
      pools(
        where: {{
          token0_in: ["{t0}", "{t1}"],
          token1_in: ["{t0}", "{t1}"],
          feeTier: "{fee}"
        }},
        first: 1,
        orderBy: totalValueLockedUSD,
        orderDirection: desc
      ) {{
        id
        feeTier
        totalValueLockedUSD
        volumeUSD
        token0Price
        token1Price
        txCount
        liquidity
        tick
      }}
    }}
    """

    data = await _query_subgraph(query)

    if not data or not data.get("pools") or len(data["pools"]) == 0:
        return {
            "found": False,
            "pool_address": None,
            "tvl_usd": 0,
            "volume_usd": 0,
            "fee_apr": 0,
            "tx_count": 0,
        }

    pool = data["pools"][0]
    tvl = float(pool.get("totalValueLockedUSD", 0))
    volume = float(pool.get("volumeUSD", 0))
    fee_rate = fee / 1_000_000  # e.g. 3000 → 0.003

    # Rough annualized fee APR: (daily_volume * fee_rate * 365) / tvl
    # We approximate daily volume as total_volume / tx_count * some factor
    # Better: use poolDayDatas for accurate 24h volume
    fee_apr = 0
    if tvl > 0 and volume > 0:
        # Conservative estimate using total lifetime metrics
        tx_count = int(pool.get("txCount", 1))
        if tx_count > 0:
            # This is a rough estimate; ideally we'd use 24h volume from poolDayDatas
            fee_apr = round((volume * fee_rate / tvl) * 100, 2)

    return {
        "found": True,
        "pool_address": pool["id"],
        "tvl_usd": round(tvl, 2),
        "volume_usd": round(volume, 2),
        "fee_apr": fee_apr,
        "tx_count": int(pool.get("txCount", 0)),
        "token0_price": float(pool.get("token0Price", 0)),
        "token1_price": float(pool.get("token1Price", 0)),
    }


@router.get("/day-data")
async def pool_day_data(
    pool_address: str = Query(..., description="Pool address"),
    days: int = Query(7, description="Number of days", ge=1, le=30),
):
    """Get daily volume and TVL for a specific pool."""
    addr = pool_address.lower()

    query = f"""
    {{
      poolDayDatas(
        where: {{ pool: "{addr}" }},
        orderBy: date,
        orderDirection: desc,
        first: {days}
      ) {{
        date
        volumeUSD
        tvlUSD
        feesUSD
        open
        high
        low
        close
      }}
    }}
    """

    data = await _query_subgraph(query)

    if not data or not data.get("poolDayDatas"):
        return {"days": []}

    return {
        "days": [
            {
                "date": d["date"],
                "volume_usd": round(float(d.get("volumeUSD", 0)), 2),
                "tvl_usd": round(float(d.get("tvlUSD", 0)), 2),
                "fees_usd": round(float(d.get("feesUSD", 0)), 2),
            }
            for d in data["poolDayDatas"]
        ]
    }
