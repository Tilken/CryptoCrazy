/**
 * Client API para /api/simulate/* (simulador de LP concentrada + hedge).
 *
 * Fluxo do frontend:
 *   - GET  /api/simulate/meta → pares, pools, janelas históricas e defaults
 *   - POST /api/simulate      → simulação completa (~50ms), re-rodada com
 *                               debounce a cada mudança de input
 *
 * Ambas as funções aceitam AbortSignal para cancelar respostas obsoletas.
 */
import { API_BASE } from "./portfolio-api";

/** true se o erro veio de um AbortController (resposta obsoleta, ignorar). */
export function isAbortError(e: unknown): boolean {
  return e instanceof DOMException && e.name === "AbortError";
}

/** fetch + extração de `detail` de erros FastAPI (400/502). */
async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch (e) {
    if (isAbortError(e)) throw e;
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
// Tipos — request
// ────────────────────────────────────────────────────────────────────────

export interface SimulationCosts {
  pool_fee_pct: number;
  slippage_pct: number;
  rebalance_cost_pct: number;
  perp_fee_pct: number;
  gas_per_tx_usd: number;
  min_order_usd: number;
  margin_frac: number;
  delta_drift_max_pct: number;
}

export interface SimulationRequest {
  pair: string;
  pool: string;
  capital_usd: number;
  range_width_pct: number;
  hedge_enabled: boolean;
  hedge_ratio_pct: number;
  window: string;
  fee_haircut_pct: number;
  costs: SimulationCosts;
}

// ────────────────────────────────────────────────────────────────────────
// Tipos — meta
// ────────────────────────────────────────────────────────────────────────

export interface PoolMeta {
  key: string;
  label: string;
  /** "univ3" (CL tick-based) ou "dlmm" (bins Meteora). */
  model?: string;
  chain?: string;
  /** Janelas disponíveis PARA ESTE POOL (fee history varia por fonte). */
  windows?: WindowMeta[];
  /** Limitações de dados (ex.: Meteora 90d) — exibir ao usuário. */
  data_notes?: string[];
}

export interface WindowMeta {
  key: string;
  label: string;
  start: string;
  end: string;
  days: number;
  asset_move_pct: number;
  fee_apr_mean_pct: number;
  funding_ann_pct: number;
}

export interface PairMeta {
  key: string;
  pools: PoolMeta[];
  /** Nem todo par tem todas as janelas — o seletor deve usar esta lista. */
  windows: WindowMeta[];
}

export interface SimulatorMeta {
  pairs: PairMeta[];
  defaults: SimulationRequest;
  disclaimer: string;
}

// ────────────────────────────────────────────────────────────────────────
// Tipos — response
// ────────────────────────────────────────────────────────────────────────

export interface EquityCurvePoint {
  date: string;
  equity: number;
  price: number;
}

/** Resultado sem equity_curve — shape usado em `comparison`. */
export interface SimulationResultCore {
  final_usd: number;
  net_pnl_usd: number;
  net_return_pct: number;
  annualized_pct: number;
  days: number;
  lp_fees_usd: number;
  funding_usd: number;
  il_gamma_usd: number;
  perp_fees_usd: number;
  rebalance_costs_usd: number;
  gas_usd: number;
  entry_costs_usd: number;
  n_rebalances: number;
  n_hedge_adjusts: number;
  n_skipped_min_order: number;
  n_margin_topups: number;
  min_margin_ratio_pct: number | null; // null quando não há hedge
  liquidated: boolean;
}

export interface SimulationResult extends SimulationResultCore {
  /** <=201 pontos. */
  equity_curve: EquityCurvePoint[];
}

export interface ScenarioPoint {
  price_move_pct: number;
  price: number;
  lp_pnl_usd: number;
  hedge_pnl_usd: number;
  combined_pnl_usd: number;
  residual_delta_usd: number;
}

export interface WindowComparison extends WindowMeta {
  lp_only_ann_pct: number;
  lp_hedge_ann_pct: number;
  carry_ann_pct: number;
}

export interface BreakevenPoint {
  capital: number;
  net_return_pct: number;
  annualized_pct: number;
}

export interface Breakeven {
  points: BreakevenPoint[];
  breakeven_capital: number | null;
  note: string;
}

export interface MarketInfo {
  pair: string;
  pool: string;
  pool_label: string;
  window: WindowMeta;
  data_fetched_at: string;
  sources: unknown;
}

export interface StrategyComparison {
  lp_only: SimulationResultCore;
  lp_hedge: SimulationResultCore;
  carry: SimulationResultCore;
}

export interface SimulationResponse {
  disclaimer: string;
  market: MarketInfo;
  result: SimulationResult;
  /** -30..+30 de 5 em 5. */
  scenarios: ScenarioPoint[];
  windows: WindowComparison[];
  breakeven: Breakeven;
  comparison: StrategyComparison;
}

// ────────────────────────────────────────────────────────────────────────
// Endpoints
// ────────────────────────────────────────────────────────────────────────

export function fetchSimulatorMeta(
  signal?: AbortSignal,
): Promise<SimulatorMeta> {
  return apiFetch("/api/simulate/meta", { signal });
}

export function runSimulation(
  req: SimulationRequest,
  signal?: AbortSignal,
): Promise<SimulationResponse> {
  return apiFetch("/api/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
    signal,
  });
}
