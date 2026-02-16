"use client";

import { useCallback } from "react";
import {
  useAccount,
  useWriteContract,
  useWaitForTransactionReceipt,
} from "wagmi";
import { NONFUNGIBLE_POSITION_MANAGER_ABI } from "@/lib/abis";
import { UNISWAP } from "@/utils/constants";
import {
  priceToTick,
  nearestUsableTick,
  parseTokenAmount,
  applySlippage,
  sortTokens,
  BPS_TO_FEE,
} from "@/lib/uniswap-math";

export interface MintPositionParams {
  token0Address: `0x${string}`;
  token1Address: `0x${string}`;
  token0Decimals: number;
  token1Decimals: number;
  feeBps: number; // Oracle's fee_bps (1, 5, 30, 100)
  lowerPrice: number; // Human-readable
  upperPrice: number; // Human-readable
  amount0: number; // Human-readable token0 amount
  amount1: number; // Human-readable token1 amount
  slippageBps?: number; // Default 50 (0.5%)
}

/** Build mint call args for simulation or execution. Exported for gas estimation. */
export function buildMintArgs(
  params: MintPositionParams,
  recipient: `0x${string}`
): { token0: `0x${string}`; token1: `0x${string}`; fee: number; tickLower: number; tickUpper: number; amount0Desired: bigint; amount1Desired: bigint; amount0Min: bigint; amount1Min: bigint; recipient: `0x${string}`; deadline: bigint } {
  const slippage = params.slippageBps ?? 50;
  const sorted = sortTokens(params.token0Address, params.token1Address);

  let amount0Raw: bigint;
  let amount1Raw: bigint;
  let d0: number;
  let d1: number;
  let lowerPrice: number;
  let upperPrice: number;

  if (sorted.inverted) {
    amount0Raw = parseTokenAmount(params.amount1, params.token1Decimals);
    amount1Raw = parseTokenAmount(params.amount0, params.token0Decimals);
    d0 = params.token1Decimals;
    d1 = params.token0Decimals;
    lowerPrice = 1 / params.upperPrice;
    upperPrice = 1 / params.lowerPrice;
  } else {
    amount0Raw = parseTokenAmount(params.amount0, params.token0Decimals);
    amount1Raw = parseTokenAmount(params.amount1, params.token1Decimals);
    d0 = params.token0Decimals;
    d1 = params.token1Decimals;
    lowerPrice = params.lowerPrice;
    upperPrice = params.upperPrice;
  }

  const fee = BPS_TO_FEE[params.feeBps];
  if (!fee) throw new Error(`Invalid fee bps: ${params.feeBps}`);

  const tickLower = nearestUsableTick(priceToTick(lowerPrice, d0, d1), fee);
  const tickUpper = nearestUsableTick(priceToTick(upperPrice, d0, d1), fee);
  if (tickLower >= tickUpper) throw new Error("Invalid range: tickLower must be < tickUpper");

  const amount0Min = applySlippage(amount0Raw, slippage);
  const amount1Min = applySlippage(amount1Raw, slippage);
  const deadline = BigInt(Math.floor(Date.now() / 1000) + 20 * 60);

  return {
    token0: sorted.token0,
    token1: sorted.token1,
    fee,
    tickLower,
    tickUpper,
    amount0Desired: amount0Raw,
    amount1Desired: amount1Raw,
    amount0Min,
    amount1Min,
    recipient,
    deadline,
  };
}

export function useMintPosition() {
  const { address } = useAccount();

  const {
    writeContract,
    data: mintTxHash,
    isPending: isMinting,
    error: mintError,
    reset: resetMint,
  } = useWriteContract();

  const {
    isLoading: isConfirming,
    isSuccess: isConfirmed,
    data: receipt,
  } = useWaitForTransactionReceipt({
    hash: mintTxHash,
  });

  const mint = useCallback(
    (params: MintPositionParams) => {
      if (!address) throw new Error("Wallet not connected");
      const args = buildMintArgs(params, address);
      resetMint();
      writeContract({
        address: UNISWAP.POSITION_MANAGER,
        abi: NONFUNGIBLE_POSITION_MANAGER_ABI,
        functionName: "mint",
        args: [args],
      });
    },
    [address, writeContract, resetMint]
  );

  return {
    mint,
    txHash: mintTxHash,
    isMinting: isMinting || isConfirming,
    isConfirmed,
    receipt,
    error: mintError,
    reset: resetMint,
  };
}
