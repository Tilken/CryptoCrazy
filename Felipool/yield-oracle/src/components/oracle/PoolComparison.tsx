"use client";

import { useMultiPool, type PoolTierInfo } from "@/hooks/useMultiPool";

function formatLiquidity(liq: bigint | null): string {
  if (!liq) return "—";
  const n = Number(liq);
  if (n >= 1e18) return `${(n / 1e18).toFixed(1)}E`;
  if (n >= 1e15) return `${(n / 1e15).toFixed(1)}P`;
  if (n >= 1e12) return `${(n / 1e12).toFixed(1)}T`;
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)}B`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
  return n.toString();
}

interface PoolComparisonProps {
  token0Address: `0x${string}`;
  token1Address: `0x${string}`;
  token0Decimals: number;
  token1Decimals: number;
  recommendedBps?: number;
}

export function PoolComparison({
  token0Address,
  token1Address,
  token0Decimals,
  token1Decimals,
  recommendedBps,
}: PoolComparisonProps) {
  const { tiers, isLoading } = useMultiPool({
    token0Address,
    token1Address,
    token0Decimals,
    token1Decimals,
  });

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border/50 bg-background/50 p-4">
        <p className="text-xs text-muted-foreground uppercase tracking-wider mb-2">
          Fee Tier Comparison
        </p>
        <div className="flex items-center gap-2">
          <div className="w-2 h-2 rounded-full bg-yellow-500 animate-pulse" />
          <span className="text-xs text-muted-foreground">
            Loading pool data from Arbitrum...
          </span>
        </div>
      </div>
    );
  }

  // Find max liquidity for relative bar widths
  const maxLiq = Math.max(
    ...tiers.map((t) => (t.liquidity ? Number(t.liquidity) : 0)),
    1
  );

  return (
    <div className="rounded-lg border border-border/50 bg-background/50 p-4 space-y-3">
      <p className="text-xs text-muted-foreground uppercase tracking-wider">
        Fee Tier Comparison
      </p>

      <div className="space-y-2">
        {tiers.map((tier) => {
          const isRec = tier.bps === recommendedBps;
          const liqRatio = tier.liquidity
            ? Number(tier.liquidity) / maxLiq
            : 0;

          return (
            <div
              key={tier.fee}
              className={`relative rounded-lg border p-3 transition-colors ${
                isRec
                  ? "border-indigo-500/50 bg-indigo-500/5"
                  : "border-border/30 bg-background/30"
              }`}
            >
              <div className="flex items-center justify-between mb-1.5">
                <div className="flex items-center gap-2">
                  <span
                    className={`text-sm font-bold ${
                      isRec ? "text-indigo-400" : ""
                    }`}
                  >
                    {tier.label}
                  </span>
                  {isRec && (
                    <span className="text-[9px] px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-400 border border-indigo-500/30">
                      RECOMMENDED
                    </span>
                  )}
                  {!tier.exists && (
                    <span className="text-[9px] px-1.5 py-0.5 rounded bg-yellow-500/20 text-yellow-400">
                      NO POOL
                    </span>
                  )}
                </div>
                <span className="text-xs font-mono tabular-nums text-muted-foreground">
                  {formatLiquidity(tier.liquidity)}
                </span>
              </div>

              {/* Liquidity bar */}
              {tier.exists && (
                <div className="h-1.5 bg-border/20 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${
                      isRec ? "bg-indigo-500" : "bg-zinc-500"
                    }`}
                    style={{ width: `${Math.max(liqRatio * 100, 2)}%` }}
                  />
                </div>
              )}

              {/* Pool address link */}
              {tier.poolAddress && (
                <a
                  href={`https://arbiscan.io/address/${tier.poolAddress}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-[10px] font-mono text-muted-foreground/60 hover:text-indigo-400 transition-colors mt-1 inline-block"
                >
                  {tier.poolAddress.slice(0, 8)}...{tier.poolAddress.slice(-6)}
                </a>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
