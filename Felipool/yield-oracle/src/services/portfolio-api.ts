/**
 * Client API para /api/portfolio/* (personal tracker).
 */
const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";

export interface Position {
  position_id: string;
  protocol: string;
  chain: string;
  chain_id: number;
  asset_symbol: string;
  contract_address: string;
  principal_usd: number;
  current_value_usd: number;
  unrealized_pnl_usd: number;
  unrealized_pnl_pct: number;
  apy_current: number;
  status: "healthy" | "warning" | "critical" | "expired" | "unknown";
  last_updated: string;
  label: string;
  raw_data: Record<string, unknown>;
}

export interface PortfolioSummary {
  wallet: string;
  timestamp: string;
  capital_invested_usd: number;
  current_value_usd: number;
  total_pnl_usd: number;
  total_pnl_pct: number;
  net_apr_weighted: number;
  position_count: number;
  healthy_count: number;
  warning_count: number;
  critical_count: number;
  unknown_count: number;
  chains_active: string[];
  protocols_active: string[];
}

export interface EquityPoint {
  timestamp: string;
  total_current_value_usd: number;
  total_principal_usd: number;
  total_pnl_usd: number;
  total_pnl_pct: number;
}

export interface PortfolioAlert {
  id?: number;
  wallet: string;
  position_id: string;
  kind: string;
  severity: "warning" | "critical";
  message: string;
  triggered_at: string;
  details_json?: string;
}

export async function fetchPositions(wallet: string): Promise<{ wallet: string; positions: Position[] }> {
  const res = await fetch(`${API_BASE_URL}/api/portfolio/positions?wallet=${wallet}`);
  if (!res.ok) throw new Error(`positions HTTP ${res.status}`);
  return res.json();
}

export async function fetchSummary(wallet: string): Promise<PortfolioSummary> {
  const res = await fetch(`${API_BASE_URL}/api/portfolio/summary?wallet=${wallet}`);
  if (!res.ok) throw new Error(`summary HTTP ${res.status}`);
  return res.json();
}

export async function fetchHistory(wallet: string, period: string): Promise<{
  wallet: string; period: string; points: EquityPoint[];
}> {
  const res = await fetch(`${API_BASE_URL}/api/portfolio/history?wallet=${wallet}&period=${period}`);
  if (!res.ok) throw new Error(`history HTTP ${res.status}`);
  return res.json();
}

export async function fetchAlerts(wallet: string, hours: number = 24): Promise<{
  wallet: string; hours: number; alerts: PortfolioAlert[];
}> {
  const res = await fetch(`${API_BASE_URL}/api/portfolio/alerts?wallet=${wallet}&hours=${hours}`);
  if (!res.ok) throw new Error(`alerts HTTP ${res.status}`);
  return res.json();
}

export async function forceSnapshot(wallet: string): Promise<{ n_positions: number; n_alerts: number; summary: unknown }> {
  const res = await fetch(`${API_BASE_URL}/api/portfolio/snapshot?wallet=${wallet}`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(`snapshot HTTP ${res.status}`);
  return res.json();
}
