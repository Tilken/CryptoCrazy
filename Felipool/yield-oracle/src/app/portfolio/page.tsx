"use client";

import { useEffect } from "react";
import { useAccount } from "wagmi";
import { WalletGuard } from "@/components/web3/WalletGuard";
import {
  Card,
  CardContent,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { usePositions, type OnChainPosition } from "@/hooks/usePositions";
import { useCollectFees, useRemoveLiquidity } from "@/hooks/useManagePosition";
import { toast } from "sonner";
import Link from "next/link";
import { ErrorBoundary } from "@/components/ErrorBoundary";

const FEE_LABELS: Record<number, string> = {
  100: "0.01%",
  500: "0.05%",
  3000: "0.3%",
  10000: "1%",
};

function PositionCard({
  position,
  onCollect,
  onClose,
  isCollecting,
  isClosing,
}: {
  position: OnChainPosition;
  onCollect: (tokenId: bigint) => void;
  onClose: (tokenId: bigint, liquidity: bigint) => void;
  isCollecting: boolean;
  isClosing: boolean;
}) {
  const fmt = (n: number) => {
    if (n >= 1000) return n.toFixed(2);
    if (n >= 1) return n.toFixed(4);
    return n.toFixed(6);
  };

  const rangeTotal = position.upperPrice - position.lowerPrice;
  const cursorPos =
    position.currentPrice && rangeTotal > 0
      ? ((position.currentPrice - position.lowerPrice) / rangeTotal) * 100
      : 50;

  return (
    <Card className="border-border/50">
      <CardContent className="p-5 space-y-4">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <h3 className="font-semibold">
              {position.token0.symbol} / {position.token1.symbol}
            </h3>
            <span className="text-xs px-2 py-0.5 rounded-full bg-muted text-muted-foreground">
              {FEE_LABELS[position.fee] || `${position.fee / 10000}%`}
            </span>
            <span className="text-[10px] font-mono text-muted-foreground/60">
              #{position.tokenId.toString()}
            </span>
          </div>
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

        {/* Range Bar */}
        <div className="space-y-1">
          <div className="flex justify-between text-xs text-muted-foreground font-mono">
            <span>{fmt(position.lowerPrice)}</span>
            {position.currentPrice && (
              <span className="text-green-400">{fmt(position.currentPrice)}</span>
            )}
            <span>{fmt(position.upperPrice)}</span>
          </div>
          <div className="relative h-2 bg-border/30 rounded-full overflow-hidden">
            <div className="absolute inset-0 bg-indigo-500/20 rounded-full" />
            {position.currentPrice && (
              <div
                className="absolute top-0 bottom-0 w-1.5 bg-green-400 rounded-full shadow-[0_0_6px_rgba(74,222,128,0.5)]"
                style={{
                  left: `calc(${Math.min(Math.max(cursorPos, 2), 98)}% - 3px)`,
                }}
              />
            )}
          </div>
          <div className="flex justify-between text-[10px] text-muted-foreground/60">
            <span>Lower</span>
            <span>Current</span>
            <span>Upper</span>
          </div>
        </div>

        {/* Details grid */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
          <div>
            <span className="text-muted-foreground">Tick Range</span>
            <p className="font-mono tabular-nums">
              {position.tickLower.toLocaleString()} → {position.tickUpper.toLocaleString()}
            </p>
          </div>
          <div>
            <span className="text-muted-foreground">Current Tick</span>
            <p className="font-mono tabular-nums">
              {position.currentTick?.toLocaleString() ?? "—"}
            </p>
          </div>
          <div>
            <span className="text-muted-foreground">Pool</span>
            {position.poolAddress ? (
              <a
                href={`https://arbiscan.io/address/${position.poolAddress}`}
                target="_blank"
                rel="noopener noreferrer"
                className="block font-mono text-indigo-400 hover:text-indigo-300 transition-colors"
              >
                {position.poolAddress.slice(0, 6)}...{position.poolAddress.slice(-4)}
              </a>
            ) : (
              <p className="font-mono">—</p>
            )}
          </div>
        </div>

        {/* Actions */}
        <div className="flex gap-2 pt-1">
          <Button
            size="sm"
            variant="outline"
            className="text-xs"
            disabled={isCollecting}
            onClick={() => onCollect(position.tokenId)}
          >
            {isCollecting ? "Collecting..." : "Collect Fees"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="text-xs text-red-400 hover:text-red-300 border-red-500/30 hover:border-red-500/50"
            disabled={isClosing}
            onClick={() => onClose(position.tokenId, position.liquidity)}
          >
            {isClosing ? "Closing..." : "Close Position"}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function PortfolioContent() {
  const { address } = useAccount();
  const { positions, isLoading, balance } = usePositions();
  const { collect, isCollecting, isSuccess: collectSuccess, error: collectError, reset: resetCollect } = useCollectFees();
  const { removeLiquidity, isRemoving, isSuccess: removeSuccess, error: removeError, reset: resetRemove } = useRemoveLiquidity();

  useEffect(() => {
    if (collectSuccess) { toast.success("Fees collected successfully!"); resetCollect(); }
    if (collectError) { toast.error(collectError.message.slice(0, 120)); resetCollect(); }
  }, [collectSuccess, collectError, resetCollect]);

  useEffect(() => {
    if (removeSuccess) { toast.success("Position closed successfully!"); resetRemove(); }
    if (removeError) { toast.error(removeError.message.slice(0, 120)); resetRemove(); }
  }, [removeSuccess, removeError, resetRemove]);

  const inRangeCount = positions.filter((p) => p.inRange).length;

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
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
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 sm:gap-4 mb-6">
        <Card className="border-border/50">
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground uppercase tracking-wider">
              Positions
            </p>
            <p className="text-2xl font-bold tabular-nums mt-1">
              {isLoading ? "..." : positions.length}
            </p>
          </CardContent>
        </Card>
        <Card className="border-border/50">
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground uppercase tracking-wider">
              In Range
            </p>
            <p className="text-2xl font-bold tabular-nums mt-1">
              {isLoading ? "..." : `${inRangeCount}/${positions.length}`}
            </p>
          </CardContent>
        </Card>
        <Card className="border-border/50">
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground uppercase tracking-wider">
              NFTs Owned
            </p>
            <p className="text-2xl font-bold tabular-nums mt-1">
              {isLoading ? "..." : balance}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Positions */}
      {isLoading ? (
        <div className="flex flex-col items-center justify-center h-48 gap-3">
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
            Reading positions from Arbitrum...
          </p>
        </div>
      ) : positions.length === 0 ? (
        <Card className="border-border/50">
          <CardContent className="flex flex-col items-center justify-center h-48 gap-4">
            <p className="text-muted-foreground">
              {balance === 0
                ? "No Uniswap V3 positions found for this wallet."
                : "All positions are closed (zero liquidity)."}
            </p>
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
            <PositionCard
              key={pos.tokenId.toString()}
              position={pos}
              onCollect={collect}
              onClose={removeLiquidity}
              isCollecting={isCollecting}
              isClosing={isRemoving}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export default function PortfolioPage() {
  return (
    <WalletGuard>
      <ErrorBoundary fallbackMessage="Portfolio encountered an error.">
        <PortfolioContent />
      </ErrorBoundary>
    </WalletGuard>
  );
}
