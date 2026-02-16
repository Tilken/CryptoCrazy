"use client";

import { useEffect, useMemo } from "react";
import { Button } from "@/components/ui/button";
import { useTokenApproval } from "@/hooks/useTokenApproval";
import { useMintPosition, MintPositionParams } from "@/hooks/useMintPosition";
import { useMintGasEstimate } from "@/hooks/useMintGasEstimate";
import { UNISWAP } from "@/utils/constants";
import { parseTokenAmount } from "@/lib/uniswap-math";
import { toast } from "sonner";

interface TransactionButtonProps {
  mintParams: MintPositionParams;
  disabled?: boolean;
  poolExists?: boolean; // undefined = loading, false = no pool, true = pool exists
}

type Step = "approve0" | "approve1" | "mint" | "done";

export function TransactionButton({
  mintParams,
  disabled,
  poolExists,
}: TransactionButtonProps) {
  // Raw amounts for allowance checks
  const amount0Raw = useMemo(
    () => parseTokenAmount(mintParams.amount0, mintParams.token0Decimals),
    [mintParams.amount0, mintParams.token0Decimals]
  );
  const amount1Raw = useMemo(
    () => parseTokenAmount(mintParams.amount1, mintParams.token1Decimals),
    [mintParams.amount1, mintParams.token1Decimals]
  );

  // Approval hooks
  const approval0 = useTokenApproval({
    tokenAddress: mintParams.token0Address,
    spender: UNISWAP.POSITION_MANAGER,
    amount: amount0Raw,
  });

  const approval1 = useTokenApproval({
    tokenAddress: mintParams.token1Address,
    spender: UNISWAP.POSITION_MANAGER,
    amount: amount1Raw,
  });

  // Mint hook
  const {
    mint,
    isMinting,
    isConfirmed,
    txHash,
    error: mintError,
    reset: resetMint,
  } = useMintPosition();

  // Determine current step
  const step: Step = useMemo(() => {
    if (isConfirmed) return "done";
    if (approval0.state !== "approved") return "approve0";
    if (approval1.state !== "approved") return "approve1";
    return "mint";
  }, [approval0.state, approval1.state, isConfirmed]);

  const isBusy =
    approval0.isApproving || approval1.isApproving || isMinting;

  // Gas estimate for mint step
  const { gas: estGas } = useMintGasEstimate(
    step === "mint" ? mintParams : null,
    step === "mint" && !isBusy
  );

  // Toast notifications
  useEffect(() => {
    if (approval0.error) {
      toast.error("Token A approval failed", {
        description: approval0.error.message?.slice(0, 120),
      });
    }
  }, [approval0.error]);

  useEffect(() => {
    if (approval1.error) {
      toast.error("Token B approval failed", {
        description: approval1.error.message?.slice(0, 120),
      });
    }
  }, [approval1.error]);

  useEffect(() => {
    if (mintError) {
      toast.error("Mint failed", {
        description: mintError.message?.slice(0, 120),
      });
    }
  }, [mintError]);

  useEffect(() => {
    if (isConfirmed && txHash) {
      toast.success("Position minted!", {
        description: `Tx: ${txHash.slice(0, 10)}...${txHash.slice(-8)}`,
      });
    }
  }, [isConfirmed, txHash]);

  // Handle click based on current step
  const handleClick = () => {
    if (step === "approve0") {
      approval0.approve();
    } else if (step === "approve1") {
      approval1.approve();
    } else if (step === "mint") {
      resetMint();
      mint(mintParams);
    }
  };

  const poolBlocked = poolExists === false;
  const poolLoading = poolExists === undefined;

  // Button label
  const getLabel = () => {
    if (poolLoading) return "Checking pool...";
    if (poolBlocked) return "Pool does not exist";

    if (isBusy) {
      if (approval0.isApproving) return "Approving Token A...";
      if (approval1.isApproving) return "Approving Token B...";
      return "Minting Position...";
    }

    switch (step) {
      case "approve0":
        return `1/3 - Approve ${mintParams.token0Address.slice(0, 6)}...`;
      case "approve1":
        return `2/3 - Approve ${mintParams.token1Address.slice(0, 6)}...`;
      case "mint":
        return "3/3 - Mint Position";
      case "done":
        return "Position Minted!";
    }
  };

  // Step indicator dots
  const stepIndex = step === "approve0" ? 0 : step === "approve1" ? 1 : step === "mint" ? 2 : 3;

  return (
    <div className="space-y-2">
      {/* Step indicator */}
      <div className="flex items-center gap-1.5 justify-center">
        {["Approve A", "Approve B", "Mint"].map((label, i) => (
          <div key={label} className="flex items-center gap-1.5">
            <div
              className={`h-2 w-2 rounded-full transition-colors ${
                i < stepIndex
                  ? "bg-green-500"
                  : i === stepIndex && step !== "done"
                    ? "bg-indigo-500"
                    : step === "done"
                      ? "bg-green-500"
                      : "bg-zinc-600"
              }`}
            />
            <span
              className={`text-[10px] ${
                i === stepIndex && step !== "done"
                  ? "text-indigo-400"
                  : i < stepIndex || step === "done"
                    ? "text-green-400"
                    : "text-muted-foreground"
              }`}
            >
              {label}
            </span>
            {i < 2 && (
              <span className="text-zinc-600 text-[10px] mx-0.5">→</span>
            )}
          </div>
        ))}
      </div>

      <Button
        className="w-full bg-indigo-600 hover:bg-indigo-700 text-white"
        size="lg"
        disabled={disabled || isBusy || step === "done" || poolBlocked || poolLoading}
        onClick={handleClick}
      >
        {isBusy && (
          <svg
            className="animate-spin -ml-1 mr-2 h-4 w-4"
            xmlns="http://www.w3.org/2000/svg"
            fill="none"
            viewBox="0 0 24 24"
          >
            <circle
              className="opacity-25"
              cx="12"
              cy="12"
              r="10"
              stroke="currentColor"
              strokeWidth="4"
            />
            <path
              className="opacity-75"
              fill="currentColor"
              d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
            />
          </svg>
        )}
        {getLabel()}
      </Button>

      {/* Gas estimate when on mint step */}
      {step === "mint" && estGas && (
        <p className="text-[11px] text-muted-foreground text-center">
          Est. gas: ~{Number(estGas).toLocaleString()} units
        </p>
      )}
    </div>
  );
}
