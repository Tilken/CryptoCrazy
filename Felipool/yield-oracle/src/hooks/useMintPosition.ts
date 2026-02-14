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

      const slippage = params.slippageBps ?? 50; // 0.5% default

      // 1. Sort tokens — Uniswap requires token0 < token1 by address
      const sorted = sortTokens(params.token0Address, params.token1Address);

      // 2. Map amounts to match sorted order
      let amount0Raw: bigint;
      let amount1Raw: bigint;
      let d0: number;
      let d1: number;
      let lowerPrice: number;
      let upperPrice: number;

      if (sorted.inverted) {
        // Tokens were swapped — flip amounts and invert prices
        amount0Raw = parseTokenAmount(params.amount1, params.token1Decimals);
        amount1Raw = parseTokenAmount(params.amount0, params.token0Decimals);
        d0 = params.token1Decimals;
        d1 = params.token0Decimals;
        // Invert prices: if original was ETH/USDC = 2000, inverted is USDC/ETH = 0.0005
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

      // 3. Convert fee bps (1,5,30,100) to Solidity fee (100,500,3000,10000)
      const fee = BPS_TO_FEE[params.feeBps];
      if (!fee) throw new Error(`Invalid fee bps: ${params.feeBps}`);

      // 4. Prices → ticks, snapped to valid tick spacing
      const tickLower = nearestUsableTick(priceToTick(lowerPrice, d0, d1), fee);
      const tickUpper = nearestUsableTick(priceToTick(upperPrice, d0, d1), fee);

      if (tickLower >= tickUpper) {
        throw new Error("Invalid range: tickLower must be < tickUpper");
      }

      // 5. Slippage protection
      const amount0Min = applySlippage(amount0Raw, slippage);
      const amount1Min = applySlippage(amount1Raw, slippage);

      // 6. Deadline: now + 20 minutes
      const deadline = BigInt(Math.floor(Date.now() / 1000) + 20 * 60);

      resetMint();

      writeContract({
        address: UNISWAP.POSITION_MANAGER,
        abi: NONFUNGIBLE_POSITION_MANAGER_ABI,
        functionName: "mint",
        args: [
          {
            token0: sorted.token0,
            token1: sorted.token1,
            fee,
            tickLower,
            tickUpper,
            amount0Desired: amount0Raw,
            amount1Desired: amount1Raw,
            amount0Min,
            amount1Min,
            recipient: address,
            deadline,
          },
        ],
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
