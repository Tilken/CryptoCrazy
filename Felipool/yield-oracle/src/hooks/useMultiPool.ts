"use client";

import { useMemo, useEffect, useState } from "react";
import { useReadContracts } from "wagmi";
import { UNISWAP_V3_FACTORY_ABI, UNISWAP_V3_POOL_ABI } from "@/lib/abis";
import { UNISWAP } from "@/utils/constants";
import { tickToPrice } from "@/lib/uniswap-math";
import { fetchPoolInfo } from "@/services/api";

const FACTORY = UNISWAP.FACTORY as `0x${string}`;
const ZERO = "0x0000000000000000000000000000000000000000";

const FEE_TIERS = [
  { fee: 100, label: "0.01%", bps: 1 },
  { fee: 500, label: "0.05%", bps: 5 },
  { fee: 3000, label: "0.3%", bps: 30 },
  { fee: 10000, label: "1%", bps: 100 },
];

export interface PoolTierInfo {
  fee: number;
  label: string;
  bps: number;
  poolAddress: `0x${string}` | null;
  exists: boolean;
  liquidity: bigint | null;
  tvlUsd: number | null;
  currentTick: number | null;
  currentPrice: number | null;
}

interface UseMultiPoolArgs {
  token0Address: `0x${string}`;
  token1Address: `0x${string}`;
  token0Decimals: number;
  token1Decimals: number;
  enabled?: boolean;
}

export function useMultiPool({
  token0Address,
  token1Address,
  token0Decimals,
  token1Decimals,
  enabled = true,
}: UseMultiPoolArgs) {
  // 1. Get pool addresses for all 4 fee tiers
  const poolCalls = useMemo(
    () =>
      FEE_TIERS.map((t) => ({
        address: FACTORY,
        abi: UNISWAP_V3_FACTORY_ABI,
        functionName: "getPool" as const,
        args: [token0Address, token1Address, t.fee] as const,
      })),
    [token0Address, token1Address]
  );

  const { data: poolResults, isLoading: loadPools } = useReadContracts({
    contracts: poolCalls,
    query: { enabled },
  });

  const pools = useMemo(
    () =>
      (poolResults || []).map((r) =>
        r.status === "success" && r.result !== ZERO
          ? (r.result as `0x${string}`)
          : null
      ),
    [poolResults]
  );

  // 2. Get slot0 + liquidity for existing pools
  const dataCalls = useMemo(() => {
    const calls: {
      address: `0x${string}`;
      abi: typeof UNISWAP_V3_POOL_ABI;
      functionName: "slot0" | "liquidity";
    }[] = [];
    for (const addr of pools) {
      if (addr) {
        calls.push({ address: addr, abi: UNISWAP_V3_POOL_ABI, functionName: "slot0" });
        calls.push({ address: addr, abi: UNISWAP_V3_POOL_ABI, functionName: "liquidity" });
      }
    }
    return calls;
  }, [pools]);

  const { data: dataResults, isLoading: loadData } = useReadContracts({
    contracts: dataCalls,
    query: { enabled: dataCalls.length > 0 },
  });

  // 3. Fetch TVL in USD from backend subgraph API
  const [tvlMap, setTvlMap] = useState<Record<number, number>>({});

  useEffect(() => {
    if (loadPools) return;
    let cancelled = false;

    async function fetchTvls() {
      const results: Record<number, number> = {};
      await Promise.all(
        FEE_TIERS.map(async (t) => {
          try {
            const info = await fetchPoolInfo(token0Address, token1Address, t.fee);
            if (!cancelled) results[t.fee] = info.tvl_usd;
          } catch {
            results[t.fee] = 0;
          }
        })
      );
      if (!cancelled) setTvlMap(results);
    }

    fetchTvls();
    return () => { cancelled = true; };
  }, [token0Address, token1Address, loadPools]);

  // 4. Assemble
  const tiers: PoolTierInfo[] = useMemo(() => {
    let dataIdx = 0;
    return FEE_TIERS.map((tier, i) => {
      const addr = pools[i];
      if (!addr) {
        return {
          ...tier,
          poolAddress: null,
          exists: false,
          liquidity: null,
          tvlUsd: tvlMap[tier.fee] ?? null,
          currentTick: null,
          currentPrice: null,
        };
      }

      let liquidity: bigint | null = null;
      let currentTick: number | null = null;
      let currentPrice: number | null = null;

      if (dataResults) {
        const slot0Res = dataResults[dataIdx];
        const liqRes = dataResults[dataIdx + 1];

        if (slot0Res?.status === "success") {
          const s = slot0Res.result as readonly unknown[];
          currentTick = Number(s[1]);
          currentPrice = tickToPrice(currentTick, token0Decimals, token1Decimals);
        }
        if (liqRes?.status === "success") {
          liquidity = liqRes.result as bigint;
        }
      }
      dataIdx += 2;

      return {
        ...tier,
        poolAddress: addr,
        exists: true,
        liquidity,
        tvlUsd: tvlMap[tier.fee] ?? null,
        currentTick,
        currentPrice,
      };
    });
  }, [pools, dataResults, token0Decimals, token1Decimals, tvlMap]);

  return { tiers, isLoading: loadPools || loadData };
}
