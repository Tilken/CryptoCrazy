"use client";

import { useEffect, useState } from "react";
import { useAccount } from "wagmi";
import { WalletGuard } from "@/components/web3/WalletGuard";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { fetchLivePrices } from "@/services/api";
import { formatUSD } from "@/utils/format";
import Link from "next/link";

interface Position {
  id: string;
  pair: string;
  feeTier: string;
  lowerPrice: number;
  upperPrice: number;
  currentPrice: number;
  token0Amount: number;
  token0Symbol: string;
  token1Amount: number;
  token1Symbol: string;
  totalValueUSD: number;
  inRange: boolean;
  pnlPercent: number;
}

// Mock positions for now — will read from on-chain NFTs later
function getMockPositions(prices: Record<string, number>): Position[] {
  const ethPrice = prices["WETH"] || 2000;
  return [
    {
      id: "mock-1",
      pair: "WETH / USDC",
      feeTier: "0.3%",
      lowerPrice: ethPrice * 0.85,
      upperPrice: ethPrice * 1.15,
      currentPrice: ethPrice,
      token0Amount: 0.25,
      token0Symbol: "WETH",
      token1Amount: ethPrice * 0.25,
      token1Symbol: "USDC",
      totalValueUSD: ethPrice * 0.5,
      inRange: true,
      pnlPercent: 4.2,
    },
    {
      id: "mock-2",
      pair: "WETH / ARB",
      feeTier: "1%",
      lowerPrice: (ethPrice / (prices["ARB"] || 1)) * 0.7,
      upperPrice: (ethPrice / (prices["ARB"] || 1)) * 1.3,
      currentPrice: ethPrice / (prices["ARB"] || 1),
      token0Amount: 0.1,
      token0Symbol: "WETH",
      token1Amount: 1500,
      token1Symbol: "ARB",
      totalValueUSD: ethPrice * 0.1 + 1500 * (prices["ARB"] || 1),
      inRange: true,
      pnlPercent: -2.1,
    },
  ];
}

function PositionCard({ position }: { position: Position }) {
  const fmt = (n: number) => {
    if (n >= 1000) return n.toFixed(2);
    if (n >= 1) return n.toFixed(4);
    return n.toFixed(6);
  };

  const rangeTotal = position.upperPrice - position.lowerPrice;
  const cursorPos =
    rangeTotal > 0
      ? ((position.currentPrice - position.lowerPrice) / rangeTotal) * 100
      : 50;

  return (
    <Card className="border-border/50">
      <CardContent className="p-5 space-y-4">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <h3 className="font-semibold">{position.pair}</h3>
            <span className="text-xs px-2 py-0.5 rounded-full bg-muted text-muted-foreground">
              {position.feeTier}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`text-xs px-2 py-0.5 rounded-full ${
                position.inRange
                  ? "bg-green-500/15 text-green-400 border border-green-500/30"
                  : "bg-red-500/15 text-red-400 border border-red-500/30"
              }`}
            >
              {position.inRange ? "In Range" : "Out of Range"}
            </span>
          </div>
        </div>

        {/* Value + PnL */}
        <div className="flex items-end justify-between">
          <div>
            <p className="text-xs text-muted-foreground">Position Value</p>
            <p className="text-2xl font-bold tabular-nums">
              {formatUSD(position.totalValueUSD)}
            </p>
          </div>
          <p
            className={`text-lg font-semibold tabular-nums ${
              position.pnlPercent >= 0 ? "text-green-400" : "text-red-400"
            }`}
          >
            {position.pnlPercent >= 0 ? "+" : ""}
            {position.pnlPercent.toFixed(1)}%
          </p>
        </div>

        {/* Range Bar */}
        <div className="space-y-1">
          <div className="flex justify-between text-xs text-muted-foreground font-mono">
            <span>{fmt(position.lowerPrice)}</span>
            <span className="text-green-400">{fmt(position.currentPrice)}</span>
            <span>{fmt(position.upperPrice)}</span>
          </div>
          <div className="relative h-2 bg-border/30 rounded-full overflow-hidden">
            <div className="absolute inset-0 bg-indigo-500/20 rounded-full" />
            <div
              className="absolute top-0 bottom-0 w-1.5 bg-green-400 rounded-full shadow-[0_0_6px_rgba(74,222,128,0.5)]"
              style={{
                left: `calc(${Math.min(Math.max(cursorPos, 2), 98)}% - 3px)`,
              }}
            />
          </div>
        </div>

        {/* Token Amounts */}
        <div className="grid grid-cols-2 gap-3 text-sm">
          <div>
            <span className="text-muted-foreground">
              {position.token0Symbol}
            </span>
            <p className="font-medium tabular-nums">
              {position.token0Amount < 0.01
                ? position.token0Amount.toFixed(6)
                : position.token0Amount.toFixed(4)}
            </p>
          </div>
          <div>
            <span className="text-muted-foreground">
              {position.token1Symbol}
            </span>
            <p className="font-medium tabular-nums">
              {position.token1Amount < 0.01
                ? position.token1Amount.toFixed(6)
                : position.token1Amount.toFixed(4)}
            </p>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function PortfolioContent() {
  const { address } = useAccount();
  const [positions, setPositions] = useState<Position[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const load = async () => {
      try {
        const data = await fetchLivePrices();
        setPositions(getMockPositions(data.prices));
      } catch {
        setPositions([]);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  const totalValue = positions.reduce((s, p) => s + p.totalValueUSD, 0);
  const avgPnl =
    positions.length > 0
      ? positions.reduce((s, p) => s + p.pnlPercent, 0) / positions.length
      : 0;
  const inRangeCount = positions.filter((p) => p.inRange).length;

  return (
    <div className="max-w-4xl mx-auto px-6 py-8">
      <div className="mb-8">
        <h1 className="text-2xl font-bold">Portfolio</h1>
        <p className="text-muted-foreground text-sm mt-1">
          Your Uniswap V3 LP positions on Arbitrum.
          <span className="ml-2 text-xs text-muted-foreground/60">
            {address?.slice(0, 6)}...{address?.slice(-4)}
          </span>
        </p>
      </div>

      {/* Summary Stats */}
      <div className="grid grid-cols-3 gap-4 mb-6">
        <Card className="border-border/50">
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground uppercase tracking-wider">
              Total Value
            </p>
            <p className="text-2xl font-bold tabular-nums mt-1">
              {loading ? "..." : formatUSD(totalValue)}
            </p>
          </CardContent>
        </Card>
        <Card className="border-border/50">
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground uppercase tracking-wider">
              Avg. PnL
            </p>
            <p
              className={`text-2xl font-bold tabular-nums mt-1 ${
                avgPnl >= 0 ? "text-green-400" : "text-red-400"
              }`}
            >
              {loading
                ? "..."
                : `${avgPnl >= 0 ? "+" : ""}${avgPnl.toFixed(1)}%`}
            </p>
          </CardContent>
        </Card>
        <Card className="border-border/50">
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground uppercase tracking-wider">
              In Range
            </p>
            <p className="text-2xl font-bold tabular-nums mt-1">
              {loading
                ? "..."
                : `${inRangeCount}/${positions.length}`}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Positions */}
      {loading ? (
        <div className="flex items-center justify-center h-48">
          <div className="flex gap-1">
            {[0, 1, 2].map((i) => (
              <div
                key={i}
                className="w-2 h-2 rounded-full bg-indigo-500 animate-pulse"
                style={{ animationDelay: `${i * 150}ms` }}
              />
            ))}
          </div>
        </div>
      ) : positions.length === 0 ? (
        <Card className="border-border/50">
          <CardContent className="flex flex-col items-center justify-center h-48 gap-4">
            <p className="text-muted-foreground">No positions found.</p>
            <Link href="/dashboard">
              <Button className="bg-indigo-600 hover:bg-indigo-700 text-white">
                Create Your First Position
              </Button>
            </Link>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {positions.map((pos) => (
            <PositionCard key={pos.id} position={pos} />
          ))}
        </div>
      )}

      {/* Disclaimer */}
      <p className="text-xs text-muted-foreground/50 mt-6 text-center">
        Positions shown are mock data. On-chain position reading coming in Phase 4.
      </p>
    </div>
  );
}

export default function PortfolioPage() {
  return (
    <WalletGuard>
      <PortfolioContent />
    </WalletGuard>
  );
}
