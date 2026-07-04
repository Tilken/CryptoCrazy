/**
 * Client API para /api/portfolio/* (personal DeFi portfolio tracker).
 *
 * Fluxo normal do frontend:
 *   - GET  /latest    → snapshot mais recente (rápido, SQLite)
 *   - POST /snapshot  → scan live completo (10-30s), rodado em background
 *   - GET  /history, /alerts, /hedge → dados derivados
 *
 * /positions e /summary (scan live) existem no backend mas NÃO são usados aqui.
 */

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";

/** fetch + extração de `detail` de erros FastAPI. */
async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch {
    throw new Error(`backend indisponível em ${API_BASE}`);
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body: unknown = await res.json();
      if (
        body !== null &&
        typeof body === "object" &&
        "detail" in body &&
        typeof (body as { detail: unknown }).detail === "string"
      ) {
        detail = (body as { detail: string }).detail;
      }
    } catch {
      // corpo não-JSON — mantém HTTP status
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

// ────────────────────────────────────────────────────────────────────────
// Tipos
// ────────────────────────────────────────────────────────────────────────

/** Campos opcionais conhecidos dentro de raw_data (varia por detector). */
export interface PositionRawData {
  /** Por que a posição está UNKNOWN (ex.: "rpc_err", "placeholder address"). */
  reason?: string;
  /** Origem do APY: leitura live ou valor de fallback estimado. */
  apy_source?: "live" | "fallback";
  // Gamma hypervisor:
  user_amt0?: number;
  user_amt1?: number;
  price0?: number;
  price1?: number;
  in_range?: boolean;
  base_lower_price?: number;
  base_upper_price?: number;
  current_price?: number;
  [key: string]: unknown;
}

export type PositionStatus =
  | "healthy"
  | "warning"
  | "critical"
  | "expired"
  | "unknown";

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
  status: PositionStatus;
  last_updated: string;
  label: string;
  raw_data: PositionRawData;
}

export interface PortfolioSummary {
  wallet: string;
  timestamp?: string;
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
  /** Capital de posições sem leitura (status unknown) — fora dos totais. */
  untracked_capital_usd?: number;
  /** Quantas posições entraram nos totais. */
  tracked_count?: number;
  chains_active: string[];
  protocols_active: string[];
}

export interface LatestResponse {
  wallet: string;
  /** null se nunca houve snapshot. */
  timestamp: string | null;
  positions: Position[];
  summary: PortfolioSummary | null;
}

export interface SnapshotResponse {
  n_positions: number;
  n_alerts: number;
  summary: PortfolioSummary | null;
}

export interface EquityPoint {
  timestamp: string;
  total_current_value_usd: number;
  total_principal_usd: number;
  total_pnl_usd: number;
  total_pnl_pct: number;
}

export interface HistoryResponse {
  wallet: string;
  period: string;
  points: EquityPoint[];
}

export interface PortfolioAlert {
  id?: number;
  wallet?: string;
  position_id: string;
  kind: string;
  severity: "warning" | "critical";
  message: string;
  triggered_at: string;
  details_json?: string;
}

export interface AlertsResponse {
  wallet: string;
  hours: number;
  alerts: PortfolioAlert[];
}

export interface HedgeInfo {
  /** Exposição direcional em token0 (ex.: cbBTC). */
  delta_qty_token0: number;
  delta_notional_usd: number;
  /** Short perp sugerido para delta-neutro. */
  suggested_short_qty: number;
  /** % do valor da LP exposto ao token0. */
  hedge_ratio_pct: number;
}

export interface IlProjectionPoint {
  price_move_pct: number;
  price_usd: number;
  lp_value_usd: number;
  hold_value_usd: number;
  il_pct: number;
}

export interface HedgeResponse {
  position_id: string;
  label: string;
  available: boolean;
  /** Explicação quando available=false. */
  note: string | null;
  current_price_usd?: number | null;
  in_range?: boolean | null;
  base_lower_price?: number | null;
  base_upper_price?: number | null;
  token0_qty?: number | null;
  token1_qty?: number | null;
  lp_value_usd?: number | null;
  hedge?: HedgeInfo | null;
  il_projection?: IlProjectionPoint[] | null;
}

// ────────────────────────────────────────────────────────────────────────
// Endpoints
// ────────────────────────────────────────────────────────────────────────

export function fetchLatest(wallet: string): Promise<LatestResponse> {
  return apiFetch(`/api/portfolio/latest?wallet=${wallet}`);
}

/** Scan live completo (10-30s). Persiste snapshot + roda alertas. */
export function forceSnapshot(wallet: string): Promise<SnapshotResponse> {
  return apiFetch(`/api/portfolio/snapshot?wallet=${wallet}`, {
    method: "POST",
  });
}

export function fetchHistory(
  wallet: string,
  period: string,
): Promise<HistoryResponse> {
  return apiFetch(`/api/portfolio/history?wallet=${wallet}&period=${period}`);
}

export function fetchAlerts(
  wallet: string,
  hours: number = 24,
): Promise<AlertsResponse> {
  return apiFetch(`/api/portfolio/alerts?wallet=${wallet}&hours=${hours}`);
}

export function fetchHedge(wallet: string): Promise<HedgeResponse> {
  return apiFetch(`/api/portfolio/hedge?wallet=${wallet}`);
}
