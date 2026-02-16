"use client";

import { useState } from "react";
import { WalletGuard } from "@/components/web3/WalletGuard";
import { Configurator } from "@/components/oracle/Configurator";
import { OraclePanel } from "@/components/oracle/OraclePanel";
import { usePoolData } from "@/hooks/usePoolData";
import { MarketOverview } from "@/components/oracle/MarketOverview";
import { PAIRS } from "@/utils/constants";
import { ErrorBoundary } from "@/components/ErrorBoundary";

function DashboardContent() {
  const { result, isComputing, error, compute } = usePoolData();
  const [pairIndex, setPairIndex] = useState(0);
  const selectedPair = PAIRS[pairIndex];

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
      <div className="mb-8">
        <h1 className="text-2xl font-bold">Dashboard</h1>
        <p className="text-muted-foreground text-sm mt-1">
          Configure your LP position and let the Oracle guide your decision.
        </p>
      </div>

      {/* Live Market Prices */}
      <MarketOverview />

      <div className="grid lg:grid-cols-2 gap-6 mt-6">
        {/* Left: Configurator */}
        <Configurator
          onCompute={compute}
          isComputing={isComputing}
          lastResult={result}
          onPairChange={setPairIndex}
        />

        {/* Right: Oracle Results */}
        <OraclePanel
          result={result}
          isComputing={isComputing}
          error={error}
          pair={selectedPair}
        />
      </div>
    </div>
  );
}

export default function DashboardPage() {
  return (
    <WalletGuard>
      <ErrorBoundary fallbackMessage="Dashboard encountered an error.">
        <DashboardContent />
      </ErrorBoundary>
    </WalletGuard>
  );
}
