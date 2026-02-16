"use client";

import { useState, useMemo } from "react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { PAIRS } from "@/utils/constants";
import { TransactionButton } from "@/components/web3/TransactionButton";
import { usePoolInfo } from "@/hooks/usePoolInfo";
import type { MintPositionParams } from "@/hooks/useMintPosition";
import type { OracleResult } from "@/services/api";

function getRiskLabel(value: number): { label: string; color: string } {
  if (value <= 20) return { label: "Conservative", color: "text-green-400" };
  if (value <= 40) return { label: "Moderate", color: "text-blue-400" };
  if (value <= 60) return { label: "Balanced", color: "text-yellow-400" };
  if (value <= 80) return { label: "Aggressive", color: "text-orange-400" };
  return { label: "Degen", color: "text-red-400" };
}

const FEE_TIER_OPTIONS = [
  { bps: 1, label: "0.01%", desc: "Stablecoins" },
  { bps: 5, label: "0.05%", desc: "Correlated pairs" },
  { bps: 30, label: "0.3%", desc: "Standard" },
  { bps: 100, label: "1%", desc: "Exotic pairs" },
];

interface ConfiguratorProps {
  onCompute: (config: {
    pairIndex: number;
    capitalUSD: number;
    riskAppetite: number;
    customLowerPrice?: number;
    customUpperPrice?: number;
    feeTierOverride?: number;
  }) => void;
  isComputing: boolean;
  lastResult?: OracleResult | null;
  onPairChange?: (pairIndex: number) => void;
}

export function Configurator({
  onCompute,
  isComputing,
  lastResult,
  onPairChange,
}: ConfiguratorProps) {
  const [pairIndex, setPairIndex] = useState(0);
  const [capitalUSD, setCapitalUSD] = useState("1000");
  const [riskAppetite, setRiskAppetite] = useState([50]);
  const [feeMode, setFeeMode] = useState<"oracle" | "custom">("oracle");
  const [customFeeBps, setCustomFeeBps] = useState(30);
  const [rangeMode, setRangeMode] = useState<"oracle" | "custom">("oracle");
  const [customLower, setCustomLower] = useState("");
  const [customUpper, setCustomUpper] = useState("");
  const [slippageBps, setSlippageBps] = useState(50); // 0.5% default

  const risk = getRiskLabel(riskAppetite[0]);
  const selectedPair = PAIRS[pairIndex];

  // Build mint params from Oracle result when available
  const mintParams: MintPositionParams | null = useMemo(() => {
    if (!lastResult) return null;
    return {
      token0Address: selectedPair.token0.address,
      token1Address: selectedPair.token1.address,
      token0Decimals: selectedPair.token0.decimals,
      token1Decimals: selectedPair.token1.decimals,
      feeBps: lastResult.recommended_fee_tier.fee_bps,
      lowerPrice: lastResult.price_range.lower_price,
      upperPrice: lastResult.price_range.upper_price,
      amount0: lastResult.token_amounts.token0_amount,
      amount1: lastResult.token_amounts.token1_amount,
      slippageBps,
    };
  }, [lastResult, selectedPair, slippageBps]);

  // Pool validation for TransactionButton guard
  const poolInfo = usePoolInfo({
    token0Address: selectedPair.token0.address,
    token1Address: selectedPair.token1.address,
    token0Decimals: selectedPair.token0.decimals,
    token1Decimals: selectedPair.token1.decimals,
    feeBps: lastResult?.recommended_fee_tier.fee_bps ?? 30,
    enabled: !!lastResult,
  });

  // When Oracle returns a result, allow user to adopt it as custom starting point
  const adoptOracleRange = () => {
    if (lastResult) {
      setCustomLower(lastResult.price_range.lower_price.toFixed(2));
      setCustomUpper(lastResult.price_range.upper_price.toFixed(2));
      setRangeMode("custom");
    }
  };

  const isCustomValid =
    rangeMode === "oracle" ||
    (customLower &&
      customUpper &&
      Number(customLower) > 0 &&
      Number(customUpper) > Number(customLower));

  return (
    <Card className="border-border/50">
      <CardHeader>
        <CardTitle className="text-lg">Position Configurator</CardTitle>
        <CardDescription>
          Define your LP parameters for oracle analysis.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {/* Pair Selection */}
        <div className="space-y-2">
          <label className="text-sm font-medium text-muted-foreground">
            Trading Pair
          </label>
          <Select
            value={String(pairIndex)}
            onValueChange={(v) => {
              const idx = Number(v);
              setPairIndex(idx);
              onPairChange?.(idx);
            }}
          >
            <SelectTrigger className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PAIRS.map((pair, i) => (
                <SelectItem key={i} value={String(i)}>
                  {pair.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {/* Capital Input */}
        <div className="space-y-2">
          <label className="text-sm font-medium text-muted-foreground">
            Capital (USD)
          </label>
          <div className="relative">
            <span className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm">
              $
            </span>
            <Input
              type="number"
              value={capitalUSD}
              onChange={(e) => setCapitalUSD(e.target.value)}
              className="pl-7 tabular-nums"
              placeholder="1000"
              min={100}
            />
          </div>
        </div>

        {/* Risk Appetite Slider */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <label className="text-sm font-medium text-muted-foreground">
              Risk Appetite
            </label>
            <span className={`text-sm font-semibold ${risk.color}`}>
              {risk.label}
            </span>
          </div>
          <Slider
            value={riskAppetite}
            onValueChange={setRiskAppetite}
            min={0}
            max={100}
            step={5}
            className="w-full"
          />
          <div className="flex justify-between text-xs text-muted-foreground">
            <span>Conservative</span>
            <span>Degen</span>
          </div>
        </div>

        {/* Fee Tier Selection */}
        <div className="space-y-3">
          <label className="text-sm font-medium text-muted-foreground">
            Fee Tier
          </label>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setFeeMode("oracle")}
              className={`px-3 py-2 text-xs font-medium rounded-lg border transition-colors ${
                feeMode === "oracle"
                  ? "bg-indigo-600/20 border-indigo-500/50 text-indigo-400"
                  : "bg-transparent border-border/50 text-muted-foreground hover:border-border"
              }`}
            >
              Oracle Auto
            </button>
            <button
              type="button"
              onClick={() => setFeeMode("custom")}
              className={`px-3 py-2 text-xs font-medium rounded-lg border transition-colors ${
                feeMode === "custom"
                  ? "bg-indigo-600/20 border-indigo-500/50 text-indigo-400"
                  : "bg-transparent border-border/50 text-muted-foreground hover:border-border"
              }`}
            >
              Choose Tier
            </button>
          </div>
          {feeMode === "oracle" && (
            <p className="text-xs text-muted-foreground">
              The Oracle picks the best tier weighted by APY and on-chain liquidity.
            </p>
          )}
          {feeMode === "custom" && (
            <div className="grid grid-cols-4 gap-2">
              {FEE_TIER_OPTIONS.map((tier) => (
                <button
                  key={tier.bps}
                  type="button"
                  onClick={() => setCustomFeeBps(tier.bps)}
                  className={`flex flex-col items-center gap-0.5 px-2 py-2.5 rounded-lg border transition-colors ${
                    customFeeBps === tier.bps
                      ? "bg-indigo-600/20 border-indigo-500/50 text-indigo-400"
                      : "bg-transparent border-border/50 text-muted-foreground hover:border-border"
                  }`}
                >
                  <span className="text-sm font-semibold">{tier.label}</span>
                  <span className="text-[10px] text-muted-foreground/70">{tier.desc}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Range Mode Toggle */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <label className="text-sm font-medium text-muted-foreground">
              Price Range
            </label>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setRangeMode("oracle")}
              className={`px-3 py-2 text-xs font-medium rounded-lg border transition-colors ${
                rangeMode === "oracle"
                  ? "bg-indigo-600/20 border-indigo-500/50 text-indigo-400"
                  : "bg-transparent border-border/50 text-muted-foreground hover:border-border"
              }`}
            >
              Oracle Auto
            </button>
            <button
              type="button"
              onClick={() => {
                setRangeMode("custom");
                // Pre-fill from last result if available
                if (lastResult && !customLower) {
                  setCustomLower(
                    lastResult.price_range.lower_price.toFixed(2)
                  );
                  setCustomUpper(
                    lastResult.price_range.upper_price.toFixed(2)
                  );
                }
              }}
              className={`px-3 py-2 text-xs font-medium rounded-lg border transition-colors ${
                rangeMode === "custom"
                  ? "bg-indigo-600/20 border-indigo-500/50 text-indigo-400"
                  : "bg-transparent border-border/50 text-muted-foreground hover:border-border"
              }`}
            >
              Custom Range
            </button>
          </div>

          {rangeMode === "oracle" && (
            <p className="text-xs text-muted-foreground">
              The Oracle will calculate the optimal range based on Monte Carlo
              simulation, Hurst exponent, and your risk appetite.
            </p>
          )}

          {rangeMode === "custom" && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs text-muted-foreground">
                    Lower Price
                  </label>
                  <Input
                    type="number"
                    value={customLower}
                    onChange={(e) => setCustomLower(e.target.value)}
                    className="tabular-nums text-sm"
                    placeholder="2400"
                    step="any"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs text-muted-foreground">
                    Upper Price
                  </label>
                  <Input
                    type="number"
                    value={customUpper}
                    onChange={(e) => setCustomUpper(e.target.value)}
                    className="tabular-nums text-sm"
                    placeholder="3200"
                    step="any"
                  />
                </div>
              </div>
              {lastResult && (
                <button
                  type="button"
                  onClick={adoptOracleRange}
                  className="text-xs text-indigo-400 hover:text-indigo-300 transition-colors"
                >
                  Use Oracle&apos;s last suggestion as starting point
                </button>
              )}
              {customLower &&
                customUpper &&
                Number(customUpper) <= Number(customLower) && (
                  <p className="text-xs text-red-400">
                    Upper price must be greater than lower price.
                  </p>
                )}
            </div>
          )}
        </div>

        {/* Compute Button */}
        <Button
          className="w-full bg-indigo-600 hover:bg-indigo-700 text-white"
          size="lg"
          disabled={
            isComputing ||
            !capitalUSD ||
            Number(capitalUSD) < 100 ||
            !isCustomValid
          }
          onClick={() =>
            onCompute({
              pairIndex,
              capitalUSD: Number(capitalUSD),
              riskAppetite: riskAppetite[0],
              ...(rangeMode === "custom" && customLower && customUpper
                ? {
                    customLowerPrice: Number(customLower),
                    customUpperPrice: Number(customUpper),
                  }
                : {}),
              ...(feeMode === "custom" ? { feeTierOverride: customFeeBps } : {}),
            })
          }
        >
          {isComputing
            ? "Computing..."
            : rangeMode === "custom"
              ? "Simulate Custom Range"
              : "Compute Oracle"}
        </Button>

        {/* Slippage (shown when mint available) */}
        {mintParams && (
          <div className="space-y-2">
            <label className="text-sm font-medium text-muted-foreground">
              Slippage tolerance
            </label>
            <div className="flex gap-2 flex-wrap">
              {[
                { bps: 10, label: "0.1%" },
                { bps: 50, label: "0.5%" },
                { bps: 100, label: "1%" },
                { bps: 200, label: "2%" },
                { bps: 500, label: "5%" },
              ].map((opt) => (
                <button
                  key={opt.bps}
                  type="button"
                  onClick={() => setSlippageBps(opt.bps)}
                  className={`px-3 py-1.5 text-xs font-medium rounded-lg border transition-colors ${
                    slippageBps === opt.bps
                      ? "bg-indigo-600/20 border-indigo-500/50 text-indigo-400"
                      : "bg-transparent border-border/50 text-muted-foreground hover:border-border"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Build Transaction Button */}
        {mintParams ? (
          <TransactionButton
            mintParams={mintParams}
            poolExists={poolInfo.isLoading ? undefined : poolInfo.poolExists}
          />
        ) : (
          <Button className="w-full" variant="outline" size="lg" disabled>
            Build Pool Transaction
            <span className="ml-2 text-xs text-muted-foreground">
              (Run Oracle first)
            </span>
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
