"use client";

import { useAccount, useSimulateContract } from "wagmi";
import { NONFUNGIBLE_POSITION_MANAGER_ABI } from "@/lib/abis";
import { UNISWAP } from "@/utils/constants";
import { buildMintArgs, type MintPositionParams } from "./useMintPosition";

export function useMintGasEstimate(mintParams: MintPositionParams | null, enabled: boolean) {
  const { address } = useAccount();

  const args = address && mintParams ? buildMintArgs(mintParams, address) : null;

  const { data, isLoading, error } = useSimulateContract({
    address: UNISWAP.POSITION_MANAGER,
    abi: NONFUNGIBLE_POSITION_MANAGER_ABI,
    functionName: "mint",
    args: args ? [args] : undefined,
    query: { enabled: enabled && !!args },
  });

  const gas = data?.request?.gas ?? null;
  return { gas, isLoading, error };
}
