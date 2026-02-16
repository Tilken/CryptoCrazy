"use client";

import { useState, useEffect } from "react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { formatUSD } from "@/utils/format";
import type { OracleResult } from "@/services/api";
import { fetchPoolInfo } from "@/services/api";
import { usePoolInfo } from "@/hooks/usePoolInfo";
import { PoolComparison } from "@/components/oracle/PoolComparison";
import { Skeleton } from "@/components/ui/skeleton";

interface PairInfo {
  token0: { address: `0x${string}`; decimals: number };
  token1: { address: `0x${string}`; decimals: number };
}

function StatCard({
  label,
  value,
  subtext,
  accent,
}: {
  label: string;
  value: string;
  subtext?: string;
  accent?: string;
}) {
  return (
    <div className="rounded-lg border border-border/50 bg-background/50 p-4 space-y-1">
      <p className="text-xs text-muted-foreground uppercase tracking-wider">
        {label}
      </p>
      <p className={`text-2xl font-bold tabular-nums ${accent || ""}`}>
        {value}
      </p>
      {subtext && (
        <p className="text-xs text-muted-foreground">{subtext}</p>
      )}
    </div>
  );
}

function RangeBar({
  lower,
  current,
  upper,
}: {
  lower: number;
  current: number;
  upper: number;
}) {
  const total = upper - lower;
  const position = total > 0 ? ((current - lower) / total) * 100 : 50;

  const fmt = (n: number) => {
    if (n >= 1000) return n.toFixed(2);
    if (n >= 1) return n.toFixed(4);
    return n.toFixed(6);
  };

  return (
    <div className="space-y-2">
      <div className="flex justify-between text-xs text-muted-foreground font-mono">
        <span>{fmt(lower)}</span>
        <span className="text-green-400 font-semibold">{fmt(current)}</span>
        <span>{fmt(upper)}</span>
      </div>
      <div className="relative h-3 bg-border/30 rounded-full overflow-hidden">
        <div className="absolute inset-0 bg-indigo-500/20 rounded-full" />
        <div
          className="absolute top-0 bottom-0 w-1.5 bg-green-400 rounded-full shadow-[0_0_6px_rgba(74,222,128,0.5)]"
          style={{ left: `calc(${Math.min(Math.max(position, 2), 98)}% - 3px)` }}
        />
      </div>
      <div className="flex justify-between text-[10px] text-muted-foreground/60">
        <span>Lower bound</span>
        <span>Current price</span>
        <span>Upper bound</span>
      </div>
    </div>
  );
}

function formatTvl(tvl: number | null): string {
  if (tvl === null || tvl === 0) return "—";
  if (tvl >= 1e9) return `$${(tvl / 1e9).toFixed(1)}B`;
  if (tvl >= 1e6) return `$${(tvl / 1e6).toFixed(1)}M`;
  if (tvl >= 1e3) return `$${(tvl / 1e3).toFixed(0)}K`;
  return `$${tvl.toFixed(0)}`;
}

function PoolInfoSection({
  pair,
  feeBps,
  feePercent,
  alternativeTiers,
}: {
  pair: PairInfo;
  feeBps: number;
  feePercent: string;
  alternativeTiers: string[];
}) {
  const pool = usePoolInfo({
    token0Address: pair.token0.address,
    token1Address: pair.token1.address,
    token0Decimals: pair.token0.decimals,
    token1Decimals: pair.token1.decimals,
    feeBps,
  });

  // Fetch TVL in USD from backend subgraph API
  const [tvlUsd, setTvlUsd] = useState<number | null>(null);
  useEffect(() => {
    let cancelled = false;
    const feeSolidity = feeBps * 100;
    fetchPoolInfo(pair.token0.address, pair.token1.address, feeSolidity)
      .then((info) => {
        if (!cancelled) setTvlUsd(info.tvl_usd);
      })
      .catch(() => {
        if (!cancelled) setTvlUsd(null);
      });
    return () => { cancelled = true; };
  }, [pair.token0.address, pair.token1.address, feeBps]);

  const fmtPrice = (n: number | null) => {
    if (n === null) return "—";
    if (n >= 1000) return n.toFixed(2);
    if (n >= 1) return n.toFixed(4);
    return n.toFixed(6);
  };

  return (
    <div className="rounded-lg border border-border/50 bg-background/50 p-4 space-y-3">
      <p className="text-xs text-muted-foreground uppercase tracking-wider">
        Recommended Fee Tier
      </p>
      <div className="flex items-center gap-3">
        <span className="text-xl font-bold text-indigo-400">
          {feePercent}
        </span>
        <span className="text-xs text-muted-foreground">
          Other tiers: {alternativeTiers.join(", ")}
        </span>
      </div>

      {/* Pool Validation */}
      <div className="border-t border-border/30 pt-3 space-y-2">
        <p className="text-xs text-muted-foreground uppercase tracking-wider">
          On-Chain Pool
        </p>

        {pool.isLoading ? (
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 rounded-full bg-yellow-500 animate-pulse" />
            <span className="text-xs text-muted-foreground">
              Checking pool on Arbitrum...
            </span>
          </div>
        ) : pool.poolExists ? (
          <div className="space-y-1.5">
            <div className="flex items-center gap-2">
              <div className="w-2 h-2 rounded-full bg-green-500" />
              <span className="text-xs text-green-400">Pool verified</span>
              <a
                href={`https://arbiscan.io/address/${pool.poolAddress}`}
                target="_blank"
                rel="noopener noreferrer"
                className="text-[10px] font-mono text-indigo-400 hover:text-indigo-300 transition-colors"
              >
                {pool.poolAddress?.slice(0, 6)}...{pool.poolAddress?.slice(-4)}
              </a>
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div>
                <span className="text-muted-foreground">TVL: </span>
                <span className="font-mono tabular-nums">
                  {formatTvl(tvlUsd)}
                </span>
              </div>
              <div>
                <span className="text-muted-foreground">Pool Price: </span>
                <span className="font-mono tabular-nums">
                  {fmtPrice(pool.poolPrice)}
                </span>
              </div>
              <div>
                <span className="text-muted-foreground">Tick: </span>
                <span className="font-mono tabular-nums">
                  {pool.currentTick?.toLocaleString() ?? "—"}
                </span>
              </div>
            </div>
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 rounded-full bg-yellow-500" />
            <span className="text-xs text-yellow-400">
              No pool found for {feePercent} tier — minting will create it
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

export function OraclePanel({
  result,
  isComputing,
  error,
  pair,
}: {
  result: OracleResult | null;
  isComputing: boolean;
  error?: string | null;
  pair?: PairInfo;
}) {
  if (isComputing) {
    return (
      <Card className="border-border/50">
        <CardHeader>
          <CardTitle className="text-lg">The Oracle</CardTitle>
          <CardDescription>
            Running 10,000 Monte Carlo simulations...
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {/* Skeleton stat cards */}
          <div className="grid grid-cols-2 gap-3">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="rounded-lg border border-border/50 bg-background/50 p-4 space-y-2">
                <Skeleton className="h-3 w-20" />
                <Skeleton className="h-7 w-16" />
                <Skeleton className="h-3 w-24" />
              </div>
            ))}
          </div>
          {/* Skeleton range bar */}
          <div className="rounded-lg border border-border/50 bg-background/50 p-4 space-y-2">
            <Skeleton className="h-3 w-32" />
            <Skeleton className="h-3 w-full" />
          </div>
          <div className="flex items-center justify-center gap-2 pt-2">
            <div className="flex gap-1">
              {[0, 1, 2].map((i) => (
                <div
                  key={i}
                  className="w-2 h-2 rounded-full bg-indigo-500 animate-pulse"
                  style={{ animationDelay: `${i * 150}ms` }}
                />
              ))}
            </div>
            <p className="text-xs text-muted-foreground">
              Simulating price paths via GBM...
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  if (error) {
    return (
      <Card className="border-red-500/30">
        <CardHeader>
          <CardTitle className="text-lg">The Oracle</CardTitle>
          <CardDescription className="text-red-400">
            Computation failed
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex flex-col items-center justify-center h-48 gap-3 text-center">
            <p className="text-sm text-red-400">{error}</p>
            <p className="text-xs text-muted-foreground">
              Make sure the backend is running on port 8001.
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  if (!result) {
    return (
      <Card className="border-border/50">
        <CardHeader>
          <CardTitle className="text-lg">The Oracle</CardTitle>
          <CardDescription>
            Configure your position and click &quot;Compute Oracle&quot; to see
            predictions.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex items-center justify-center h-48 text-muted-foreground text-sm">
            Awaiting parameters...
          </div>
        </CardContent>
      </Card>
    );
  }

  const profitColor =
    result.profit_probability >= 80
      ? "text-green-400"
      : result.profit_probability >= 60
        ? "text-yellow-400"
        : "text-red-400";

  const ilColor =
    result.impermanent_loss_risk === "Low"
      ? "text-green-400"
      : result.impermanent_loss_risk === "Medium"
        ? "text-yellow-400"
        : "text-red-400";

  return (
    <Card className="border-indigo-500/30 bg-card">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <div>
            <CardTitle className="text-lg">The Oracle</CardTitle>
            <CardDescription>
              Monte Carlo + Hurst Analysis
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[10px] px-2 py-0.5 rounded-full bg-indigo-500/15 text-indigo-400 border border-indigo-500/30">
              {result.network}
            </span>
            <div className="w-2 h-2 rounded-full bg-green-500 animate-pulse" />
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {/* Main Metrics 2x2 */}
        <div className="grid grid-cols-2 gap-3">
          <StatCard
            label="Probability of Profit"
            value={`${result.profit_probability}%`}
            subtext={`${result.time_horizon_days}-day horizon`}
            accent={profitColor}
          />
          <StatCard
            label="Estimated APY"
            value={`${result.estimated_apy}%`}
            subtext={`Fee tier: ${result.recommended_fee_tier.fee_percent}`}
            accent="text-indigo-400"
          />
          <StatCard
            label="IL Risk"
            value={result.impermanent_loss_risk}
            subtext={`Hurst: ${result.hurst_exponent}`}
            accent={ilColor}
          />
          <StatCard
            label="Range Width"
            value={`\u00B1${(result.price_range.range_percent / 2).toFixed(1)}%`}
            subtext="Around current price"
          />
        </div>

        {/* Price Range Visual */}
        <div className="rounded-lg border border-border/50 bg-background/50 p-4 space-y-1">
          <p className="text-xs text-muted-foreground uppercase tracking-wider mb-2">
            Suggested Price Range
          </p>
          <RangeBar
            lower={result.price_range.lower_price}
            current={result.price_range.current_price}
            upper={result.price_range.upper_price}
          />
        </div>

        {/* Token Amounts */}
        <div className="rounded-lg border border-border/50 bg-background/50 p-4 space-y-2">
          <p className="text-xs text-muted-foreground uppercase tracking-wider">
            Required Capital Allocation
          </p>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <p className="text-sm font-semibold tabular-nums">
                {result.token_amounts.token0_amount < 0.01
                  ? result.token_amounts.token0_amount.toFixed(6)
                  : result.token_amounts.token0_amount.toFixed(4)}{" "}
                <span className="text-muted-foreground font-normal">
                  {result.token_amounts.token0_symbol}
                </span>
              </p>
              <p className="text-xs text-muted-foreground">
                {formatUSD(result.token_amounts.token0_usd_value)}
              </p>
            </div>
            <div>
              <p className="text-sm font-semibold tabular-nums">
                {result.token_amounts.token1_amount < 0.01
                  ? result.token_amounts.token1_amount.toFixed(6)
                  : result.token_amounts.token1_amount.toFixed(4)}{" "}
                <span className="text-muted-foreground font-normal">
                  {result.token_amounts.token1_symbol}
                </span>
              </p>
              <p className="text-xs text-muted-foreground">
                {formatUSD(result.token_amounts.token1_usd_value)}
              </p>
            </div>
          </div>
        </div>

        {/* Fee Tier + Pool Info */}
        {pair ? (
          <PoolInfoSection
            pair={pair}
            feeBps={result.recommended_fee_tier.fee_bps}
            feePercent={result.recommended_fee_tier.fee_percent}
            alternativeTiers={result.alternative_fee_tiers.map((t) => t.fee_percent)}
          />
        ) : (
          <div className="rounded-lg border border-border/50 bg-background/50 p-4 space-y-1">
            <p className="text-xs text-muted-foreground uppercase tracking-wider">
              Recommended Fee Tier
            </p>
            <div className="flex items-center gap-3">
              <span className="text-xl font-bold text-indigo-400">
                {result.recommended_fee_tier.fee_percent}
              </span>
              <span className="text-xs text-muted-foreground">
                Other tiers:{" "}
                {result.alternative_fee_tiers.map((t) => t.fee_percent).join(", ")}
              </span>
            </div>
          </div>
        )}

        {/* Multi-Pool Comparison */}
        {pair && (
          <PoolComparison
            token0Address={pair.token0.address}
            token1Address={pair.token1.address}
            token0Decimals={pair.token0.decimals}
            token1Decimals={pair.token1.decimals}
            recommendedBps={result.recommended_fee_tier.fee_bps}
          />
        )}

        {/* Simulation Metadata */}
        <div className="flex justify-between text-[11px] text-muted-foreground pt-1">
          <span>
            {result.simulation_runs.toLocaleString()} simulations
          </span>
          <span>
            CI: [{result.confidence_interval[0]}%,{" "}
            {result.confidence_interval[1]}%]
          </span>
        </div>
      </CardContent>
    </Card>
  );
}
