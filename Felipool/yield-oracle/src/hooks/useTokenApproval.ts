"use client";

import { useCallback, useEffect, useState } from "react";
import {
  useAccount,
  useReadContract,
  useWriteContract,
  useWaitForTransactionReceipt,
} from "wagmi";
import { ERC20_ABI } from "@/lib/abis";
import { maxUint256 } from "viem";

export type ApprovalState = "unknown" | "needed" | "pending" | "approved";

interface UseTokenApprovalArgs {
  tokenAddress: `0x${string}`;
  spender: `0x${string}`;
  amount: bigint; // raw amount needed
}

export function useTokenApproval({
  tokenAddress,
  spender,
  amount,
}: UseTokenApprovalArgs) {
  const { address } = useAccount();
  const [state, setState] = useState<ApprovalState>("unknown");

  // 1. Read current allowance
  const { data: allowance, refetch: refetchAllowance } = useReadContract({
    address: tokenAddress,
    abi: ERC20_ABI,
    functionName: "allowance",
    args: address ? [address, spender] : undefined,
    query: { enabled: !!address },
  });

  // 2. Write approve tx
  const {
    writeContract,
    data: approveTxHash,
    isPending: isApproving,
    error: approveError,
    reset: resetApprove,
  } = useWriteContract();

  // 3. Wait for tx confirmation
  const { isLoading: isConfirming, isSuccess: isConfirmed } =
    useWaitForTransactionReceipt({
      hash: approveTxHash,
    });

  // Derive state from allowance
  useEffect(() => {
    if (allowance === undefined) {
      setState("unknown");
    } else if (allowance >= amount) {
      setState("approved");
    } else if (isApproving || isConfirming) {
      setState("pending");
    } else {
      setState("needed");
    }
  }, [allowance, amount, isApproving, isConfirming]);

  // Refetch allowance after confirmation
  useEffect(() => {
    if (isConfirmed) {
      refetchAllowance();
    }
  }, [isConfirmed, refetchAllowance]);

  const approve = useCallback(() => {
    resetApprove();
    writeContract({
      address: tokenAddress,
      abi: ERC20_ABI,
      functionName: "approve",
      args: [spender, maxUint256], // Approve max to avoid repeat approvals
    });
  }, [tokenAddress, spender, writeContract, resetApprove]);

  return {
    state,
    approve,
    isApproving: isApproving || isConfirming,
    error: approveError,
    allowance,
  };
}
