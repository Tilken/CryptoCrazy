const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";

export interface FeeTier {
  fee_bps: number;
  fee_percent: string;
  pool_address: string | null;
}

export interface PriceRange {
  lower_price: number;
  upper_price: number;
  current_price: number;
  range_percent: number;
  lower_tick: number;
  upper_tick: number;
}

export interface TokenAmounts {
  token0_symbol: string;
  token0_amount: number;
  token0_usd_value: number;
  token1_symbol: string;
  token1_amount: number;
  token1_usd_value: number;
}

export interface OracleResult {
  profit_probability: number;
  estimated_apy: number;
  impermanent_loss_risk: "Low" | "Medium" | "High";
  hurst_exponent: number;
  price_range: PriceRange;
  recommended_fee_tier: FeeTier;
  alternative_fee_tiers: FeeTier[];
  token_amounts: TokenAmounts;
  network: string;
  network_chain_id: number;
  simulation_runs: number;
  time_horizon_days: number;
  confidence_interval: [number, number];
}

export interface OracleRequest {
  pair_index: number;
  capital_usd: number;
  risk_appetite: number;
  custom_lower_price?: number;
  custom_upper_price?: number;
  fee_tier_override?: number;
}

export interface LivePrices {
  prices: Record<string, number>;
  source: string;
}

export async function fetchLivePrices(): Promise<LivePrices> {
  const res = await fetch(`${API_BASE_URL}/api/prices/live`);
  if (!res.ok) throw new Error("Failed to fetch prices");
  return res.json();
}

export interface PoolSubgraphInfo {
  found: boolean;
  pool_address: string | null;
  tvl_usd: number;
  volume_usd: number;
  fee_apr: number;
  tx_count: number;
  token0_price?: number;
  token1_price?: number;
}

export interface PoolDayData {
  date: number;
  volume_usd: number;
  tvl_usd: number;
  fees_usd: number;
}

export async function fetchPoolInfo(
  token0: string,
  token1: string,
  fee: number
): Promise<PoolSubgraphInfo> {
  const params = new URLSearchParams({ token0, token1, fee: String(fee) });
  const res = await fetch(`${API_BASE_URL}/api/pools/info?${params}`);
  if (!res.ok) throw new Error("Failed to fetch pool info");
  return res.json();
}

export async function fetchPoolDayData(
  poolAddress: string,
  days = 7
): Promise<{ days: PoolDayData[] }> {
  const params = new URLSearchParams({
    pool_address: poolAddress,
    days: String(days),
  });
  const res = await fetch(`${API_BASE_URL}/api/pools/day-data?${params}`);
  if (!res.ok) throw new Error("Failed to fetch pool day data");
  return res.json();
}

export async function computeOracle(
  request: OracleRequest
): Promise<OracleResult> {
  const res = await fetch(`${API_BASE_URL}/api/oracle/compute`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Unknown error" }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }

  return res.json();
}
