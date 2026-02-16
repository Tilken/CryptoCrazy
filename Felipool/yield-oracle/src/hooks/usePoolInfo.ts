"use client";

import { useMemo } from "react";
import { useReadContract } from "wagmi";
import { UNISWAP_V3_FACTORY_ABI, UNISWAP_V3_POOL_ABI } from "@/lib/abis";
import { UNISWAP } from "@/utils/constants";
import { BPS_TO_FEE } from "@/lib/uniswap-math";
import { tickToPrice } from "@/lib/uniswap-math";

const ZERO_ADDRESS = "0x0000000000000000000000000000000000000000";

export interface PoolInfo {
  poolAddress: `0x${string}` | null;
  poolExists: boolean;
  currentTick: number | null;
  sqrtPriceX96: bigint | null;
  liquidity: bigint | null;
  poolPrice: number | null; // Human-readable price derived from on-chain tick
  isLoading: boolean;
}

interface UsePoolInfoArgs {
  token0Address: `0x${string}`;
  token1Address: `0x${string}`;
  token0Decimals: number;
  token1Decimals: number;
  feeBps: number;
  enabled?: boolean;
}

export function usePoolInfo({
  token0Address,
  token1Address,
  token0Decimals,
  token1Decimals,
  feeBps,
  enabled = true,
}: UsePoolInfoArgs): PoolInfo {
  const fee = BPS_TO_FEE[feeBps];

  // 1. Get pool address from Factory
  const {
    data: poolAddress,
    isLoading: isLoadingPool,
  } = useReadContract({
    address: UNISWAP.FACTORY,
    abi: UNISWAP_V3_FACTORY_ABI,
    functionName: "getPool",
    args: [token0Address, token1Address, fee],
    query: { enabled: enabled && !!fee },
  });

  const poolExists = !!poolAddress && poolAddress !== ZERO_ADDRESS;
  const validPoolAddress = poolExists ? poolAddress as `0x${string}` : null;

  // 2. Get slot0 (sqrtPriceX96, tick, etc.)
  const {
    data: slot0,
    isLoading: isLoadingSlot0,
  } = useReadContract({
    address: validPoolAddress!,
    abi: UNISWAP_V3_POOL_ABI,
    functionName: "slot0",
    query: { enabled: poolExists },
  });

  // 3. Get total liquidity
  const {
    data: liquidity,
    isLoading: isLoadingLiquidity,
  } = useReadContract({
    address: validPoolAddress!,
    abi: UNISWAP_V3_POOL_ABI,
    functionName: "liquidity",
    query: { enabled: poolExists },
  });

  // Derive human-readable price from tick
  const poolPrice = useMemo(() => {
    if (!slot0) return null;
    const tick = Number(slot0[1]);
    return tickToPrice(tick, token0Decimals, token1Decimals);
  }, [slot0, token0Decimals, token1Decimals]);

  const isLoading = isLoadingPool || (poolExists && (isLoadingSlot0 || isLoadingLiquidity));

  return {
    poolAddress: validPoolAddress,
    poolExists,
    currentTick: slot0 ? Number(slot0[1]) : null,
    sqrtPriceX96: slot0 ? (slot0[0] as bigint) : null,
    liquidity: liquidity as bigint | null ?? null,
    poolPrice,
    isLoading,
  };
}
