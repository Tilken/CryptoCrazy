"use client";

import { useEffect, useState } from "react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { fetchLivePrices } from "@/services/api";
import { formatUSD } from "@/utils/format";

interface PriceData {
  prices: Record<string, number>;
  source: string;
}

const TOKEN_ORDER = ["WETH", "WBTC", "LINK", "ARB", "wstETH"];

export function MarketOverview() {
  const [data, setData] = useState<PriceData | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const load = async () => {
      try {
        const result = await fetchLivePrices();
        setData(result);
      } catch {
        // silently fail - prices are supplementary
      } finally {
        setLoading(false);
      }
    };
    load();
    const interval = setInterval(load, 60_000); // refresh every 60s
    return () => clearInterval(interval);
  }, []);

  if (loading || !data) return null;

  return (
    <Card className="border-border/50">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <div>
            <CardTitle className="text-sm font-medium">Live Market</CardTitle>
            <CardDescription className="text-xs">
              via {data.source}
            </CardDescription>
          </div>
          <div className="w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse" />
        </div>
      </CardHeader>
      <CardContent>
        <div className="flex gap-4 overflow-x-auto pb-1">
          {TOKEN_ORDER.map((token) => {
            const price = data.prices[token];
            if (!price) return null;
            return (
              <div
                key={token}
                className="flex-shrink-0 text-center min-w-[70px]"
              >
                <p className="text-xs text-muted-foreground">{token}</p>
                <p className="text-sm font-semibold tabular-nums">
                  {price >= 1000
                    ? formatUSD(price)
                    : `$${price.toFixed(price >= 1 ? 2 : 4)}`}
                </p>
              </div>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}
