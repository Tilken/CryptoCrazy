"use client";

import { useMemo } from "react";
import { useAccount, useReadContract, useReadContracts } from "wagmi";
import {
  NONFUNGIBLE_POSITION_MANAGER_ABI,
  UNISWAP_V3_POOL_ABI,
  UNISWAP_V3_FACTORY_ABI,
} from "@/lib/abis";
import { UNISWAP, TOKENS } from "@/utils/constants";
import { tickToPrice } from "@/lib/uniswap-math";

// Reverse lookup: address → token info
const TOKEN_BY_ADDRESS: Record<
  string,
  { symbol: string; decimals: number; address: string }
> = {};
for (const t of Object.values(TOKENS)) {
  TOKEN_BY_ADDRESS[t.address.toLowerCase()] = t;
}

export interface OnChainPosition {
  tokenId: bigint;
  token0: { address: `0x${string}`; symbol: string; decimals: number };
  token1: { address: `0x${string}`; symbol: string; decimals: number };
  fee: number;
  tickLower: number;
  tickUpper: number;
  liquidity: bigint;
  lowerPrice: number;
  upperPrice: number;
  inRange: boolean;
  currentTick: number | null;
  currentPrice: number | null;
  poolAddress: `0x${string}` | null;
}

const PM = UNISWAP.POSITION_MANAGER as `0x${string}`;
const FACTORY = UNISWAP.FACTORY as `0x${string}`;

export function usePositions() {
  const { address } = useAccount();

  // 1. How many NFT positions does the user own?
  const { data: balanceRaw, isLoading: loadBal } = useReadContract({
    address: PM,
    abi: NONFUNGIBLE_POSITION_MANAGER_ABI,
    functionName: "balanceOf",
    args: address ? [address] : undefined,
    query: { enabled: !!address },
  });
  const balance = balanceRaw ? Number(balanceRaw) : 0;

  // 2. Get token IDs (max 20)
  const idCalls = useMemo(() => {
    if (!address || balance === 0) return [];
    return Array.from({ length: Math.min(balance, 20) }, (_, i) => ({
      address: PM as `0x${string}`,
      abi: NONFUNGIBLE_POSITION_MANAGER_ABI,
      functionName: "tokenOfOwnerByIndex" as const,
      args: [address, BigInt(i)] as const,
    }));
  }, [address, balance]);

  const { data: idResults, isLoading: loadIds } = useReadContracts({
    contracts: idCalls,
    query: { enabled: idCalls.length > 0 },
  });

  const tokenIds = useMemo(
    () =>
      (idResults || [])
        .filter((r) => r.status === "success")
        .map((r) => r.result as bigint),
    [idResults]
  );

  // 3. Get position data for each NFT
  const posCalls = useMemo(
    () =>
      tokenIds.map((id) => ({
        address: PM as `0x${string}`,
        abi: NONFUNGIBLE_POSITION_MANAGER_ABI,
        functionName: "positions" as const,
        args: [id] as const,
      })),
    [tokenIds]
  );

  const { data: posResults, isLoading: loadPos } = useReadContracts({
    contracts: posCalls,
    query: { enabled: posCalls.length > 0 },
  });

  // 4. Get pool address for each position via Factory.getPool
  const poolCalls = useMemo(() => {
    if (!posResults) return [];
    return posResults
      .filter((r) => r.status === "success")
      .map((r) => {
        const d = r.result as readonly unknown[];
        return {
          address: FACTORY as `0x${string}`,
          abi: UNISWAP_V3_FACTORY_ABI,
          functionName: "getPool" as const,
          args: [
            d[2] as `0x${string}`,
            d[3] as `0x${string}`,
            Number(d[4]),
          ] as const,
        };
      });
  }, [posResults]);

  const { data: poolResults, isLoading: loadPool } = useReadContracts({
    contracts: poolCalls,
    query: { enabled: poolCalls.length > 0 },
  });

  // 5. Get slot0 for each pool (current tick)
  const ZERO = "0x0000000000000000000000000000000000000000";
  const validPools = useMemo(
    () =>
      (poolResults || [])
        .map((r) => (r.status === "success" ? (r.result as string) : null))
        .map((a) => (a && a !== ZERO ? (a as `0x${string}`) : null)),
    [poolResults]
  );

  const slot0Calls = useMemo(
    () =>
      validPools
        .filter((a): a is `0x${string}` => a !== null)
        .map((a) => ({
          address: a,
          abi: UNISWAP_V3_POOL_ABI,
          functionName: "slot0" as const,
        })),
    [validPools]
  );

  const { data: slot0Results, isLoading: loadSlot } = useReadContracts({
    contracts: slot0Calls,
    query: { enabled: slot0Calls.length > 0 },
  });

  // ─── Assemble positions ──────────────────────────────────────────────────
  const positions: OnChainPosition[] = useMemo(() => {
    if (!posResults) return [];

    // Build a map: pool address → slot0 result
    let slot0Idx = 0;
    const slot0Map = new Map<string, readonly unknown[]>();
    for (const addr of validPools) {
      if (addr && slot0Results?.[slot0Idx]?.status === "success") {
        slot0Map.set(addr.toLowerCase(), slot0Results[slot0Idx].result as readonly unknown[]);
      }
      if (addr) slot0Idx++;
    }

    return posResults
      .map((r, i) => {
        if (r.status !== "success") return null;
        const d = r.result as readonly unknown[];

        const token0Addr = (d[2] as string).toLowerCase();
        const token1Addr = (d[3] as string).toLowerCase();
        const fee = Number(d[4]);
        const tickLower = Number(d[5]);
        const tickUpper = Number(d[6]);
        const liquidity = d[7] as bigint;

        if (liquidity === 0n) return null; // closed

        const t0 = TOKEN_BY_ADDRESS[token0Addr] || {
          symbol: token0Addr.slice(0, 6),
          decimals: 18,
          address: d[2] as string,
        };
        const t1 = TOKEN_BY_ADDRESS[token1Addr] || {
          symbol: token1Addr.slice(0, 6),
          decimals: 18,
          address: d[3] as string,
        };

        const lowerPrice = tickToPrice(tickLower, t0.decimals, t1.decimals);
        const upperPrice = tickToPrice(tickUpper, t0.decimals, t1.decimals);

        const poolAddr = validPools[i] ?? null;
        let currentTick: number | null = null;
        let currentPrice: number | null = null;

        if (poolAddr) {
          const s0 = slot0Map.get(poolAddr.toLowerCase());
          if (s0) {
            currentTick = Number(s0[1]);
            currentPrice = tickToPrice(currentTick, t0.decimals, t1.decimals);
          }
        }

        const inRange =
          currentTick !== null
            ? currentTick >= tickLower && currentTick <= tickUpper
            : false;

        return {
          tokenId: tokenIds[i],
          token0: { address: d[2] as `0x${string}`, symbol: t0.symbol, decimals: t0.decimals },
          token1: { address: d[3] as `0x${string}`, symbol: t1.symbol, decimals: t1.decimals },
          fee,
          tickLower,
          tickUpper,
          liquidity,
          lowerPrice,
          upperPrice,
          inRange,
          currentTick,
          currentPrice,
          poolAddress: poolAddr,
        };
      })
      .filter(Boolean) as OnChainPosition[];
  }, [posResults, tokenIds, validPools, slot0Results]);

  return {
    positions,
    isLoading: loadBal || loadIds || loadPos || loadPool || loadSlot,
    balance,
  };
}
