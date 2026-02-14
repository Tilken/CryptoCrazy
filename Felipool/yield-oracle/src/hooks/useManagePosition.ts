"use client";

import { useCallback } from "react";
import { useAccount, useWriteContract, useWaitForTransactionReceipt } from "wagmi";
import { NONFUNGIBLE_POSITION_MANAGER_ABI } from "@/lib/abis";
import { UNISWAP } from "@/utils/constants";

const PM = UNISWAP.POSITION_MANAGER as `0x${string}`;
const MAX_UINT128 = (2n ** 128n) - 1n;

/** Collect accumulated fees from a position */
export function useCollectFees() {
  const { address } = useAccount();
  const { writeContract, data: hash, error, isPending, reset } = useWriteContract();
  const { isLoading: isConfirming, isSuccess } = useWaitForTransactionReceipt({ hash });

  const collect = useCallback(
    (tokenId: bigint) => {
      if (!address) return;
      writeContract({
        address: PM,
        abi: NONFUNGIBLE_POSITION_MANAGER_ABI,
        functionName: "collect",
        args: [
          {
            tokenId,
            recipient: address,
            amount0Max: MAX_UINT128,
            amount1Max: MAX_UINT128,
          },
        ],
      });
    },
    [address, writeContract]
  );

  return {
    collect,
    isCollecting: isPending || isConfirming,
    isSuccess,
    txHash: hash,
    error,
    reset,
  };
}

/** Remove all liquidity from a position (close it) */
export function useRemoveLiquidity() {
  const { address } = useAccount();
  const { writeContract, data: hash, error, isPending, reset } = useWriteContract();
  const { isLoading: isConfirming, isSuccess } = useWaitForTransactionReceipt({ hash });

  const removeLiquidity = useCallback(
    (tokenId: bigint, liquidity: bigint) => {
      if (!address) return;
      const deadline = BigInt(Math.floor(Date.now() / 1000) + 1200); // 20 min
      writeContract({
        address: PM,
        abi: NONFUNGIBLE_POSITION_MANAGER_ABI,
        functionName: "decreaseLiquidity",
        args: [
          {
            tokenId,
            liquidity,
            amount0Min: 0n,
            amount1Min: 0n,
            deadline,
          },
        ],
      });
    },
    [address, writeContract]
  );

  return {
    removeLiquidity,
    isRemoving: isPending || isConfirming,
    isSuccess,
    txHash: hash,
    error,
    reset,
  };
}
