"use client";

import { useState, useCallback } from "react";
import { computeOracle, OracleResult } from "@/services/api";

interface PoolConfig {
  pairIndex: number;
  capitalUSD: number;
  riskAppetite: number;
  customLowerPrice?: number;
  customUpperPrice?: number;
  feeTierOverride?: number;
}

export type { OracleResult };

export function usePoolData() {
  const [result, setResult] = useState<OracleResult | null>(null);
  const [isComputing, setIsComputing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const compute = useCallback(async (config: PoolConfig) => {
    setIsComputing(true);
    setError(null);

    try {
      const data = await computeOracle({
        pair_index: config.pairIndex,
        capital_usd: config.capitalUSD,
        risk_appetite: config.riskAppetite,
        custom_lower_price: config.customLowerPrice,
        custom_upper_price: config.customUpperPrice,
        fee_tier_override: config.feeTierOverride,
      });
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Oracle unavailable");
      console.error("Oracle error:", err);
    } finally {
      setIsComputing(false);
    }
  }, []);

  return { result, isComputing, error, compute };
}
