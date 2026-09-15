/**
 * Client API para /api/strategy-lab — bateria de testes LP+hedge.
 *
 *   GET  /api/strategy-lab/meta → eixos varridos + defaults
 *   POST /api/strategy-lab      → matriz (range × hedge ratio) + robustez
 *
 * A chamada é pesada (varre centenas de configs + bootstrap), então a UI
 * roda sob demanda — não em cada tecla como o simulador.
 */
import { API_BASE } from "./portfolio-api";
import { isAbortError } from "./simulator-api";

export { isAbortError };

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
        body !== null && typeof body === "object" && "detail" in body &&
        typeof (body as { detail: unknown }).detail === "string"
      ) {
        detail = (body as { detail: string }).detail;
      }
    } catch {
      // corpo não-JSON
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

// ───── request ─────

export interface LabCosts {
  pool_fee_pct: number;
  slippage_pct: number;
  rebalance_cost_pct: number;
  perp_fee_pct: number;
  gas_per_tx_usd: number;
  min_order_usd: number;
  margin_frac: number;
  delta_drift_max_pct: number;
}

export interface LabRequest {
  pair: string;
  pool: string;
  capital_usd: number;
  window: string;
  fee_haircut_pct: number;
  include_asymmetric: boolean;
  n_paths: number;
  horizon_days: number;
  segment_days: number;
  seed: number;
  concentration_ref_pct: number;
  include_dynamic: boolean;
  dynamic_warmup_days: number;
  selected_range_key?: string | null;
  costs: LabCosts;
}

export interface LabMeta {
  widths_pct: number[];
  hedge_ratios: number[];
  defaults: LabRequest;
  min_days: number;
  disclaimer: string;
}

// ───── response ─────

export interface RangeSpecDto {
  key: string;
  kind: "sym" | "asym_grid" | "asym_heuristic";
  down_pct: number;
  up_pct: number;
  width_pct: number;
  skew: number;
  label: string;
}

export interface Cell {
  range: RangeSpecDto;
  range_key: string;
  hedge_ratio: number;
  net_return_pct: number;
  annualized_pct: number;
  sharpe: number;
  sortino: number;
  max_dd_pct: number;
  vol_ann_pct: number;
  time_in_range_pct: number;
  lp_fees_ann_pct: number;
  funding_ann_pct: number;
  il_gamma_ann_pct: number;
  costs_ann_pct: number;
  n_rebalances: number;
  n_skipped_min_order: number;
  liquidated: boolean;
}

export interface Band {
  p10: number;
  p50: number;
  p90: number;
}

export interface BootstrapPoint {
  hedge_ratio: number;
  return_ann_pct: Band;
  sharpe: Band;
  prob_positive_pct: number;
}

export interface OptimalHedge {
  by_sharpe_p50: number;
  by_sharpe_band_p10_p90: [number, number];
  by_return_p50: number;
  argmax_of_median_sharpe: number;
  sharpe_spread_across_ratios: number;
  stability_note: string;
}

export interface Bootstrap {
  available: boolean;
  reason?: string;
  points: BootstrapPoint[];
  optimal_hedge_ratio?: OptimalHedge;
  n_paths?: number;
  horizon_days?: number;
}

export interface Scenario {
  asset_move_pct: number;
  annualized_pct: number;
  net_return_pct: number;
  max_dd_pct: number;
  time_in_range_pct: number;
  lp_fees_usd: number;
  funding_usd: number;
  il_gamma_usd: number;
  costs_usd: number;
  n_rebalances: number;
  liquidated: boolean;
}

export interface Scenarios {
  available: boolean;
  reason?: string;
  pessimista: Scenario;
  realista: Scenario;
  otimista: Scenario;
  prob_positive_pct: number;
  method: string;
}

export interface Segment {
  key: string;
  regime: "bull" | "bear" | "range";
  regime_label: string;
  start: string;
  end: string;
  days: number;
  move_pct: number;
  vol_ann_pct: number;
  drift_t_stat: number;
  fee_apr_mean_pct: number;
  funding_ann_pct: number;
  best_hedge_ratio_by_sharpe: number;
  best_sharpe: number;
  best_hedge_ratio_by_return: number;
  best_return_ann_pct: number;
  naked_ann_pct: number;
  naked_sharpe: number;
  full_hedge_ann_pct: number;
  full_hedge_sharpe: number;
  partial_beats_both: boolean;
  curve: Cell[];
}

export interface RegimeAgg {
  n_segments: number;
  median_best_hedge_ratio: number;
  best_hedge_ratios: number[];
  median_naked_ann_pct: number;
  median_full_hedge_ann_pct: number;
  median_best_ann_pct: number;
  n_partial_beats_both: number;
}

export interface Regimes {
  available: boolean;
  reason?: string;
  segments: Segment[];
  by_regime: Partial<Record<"bull" | "bear" | "range", RegimeAgg>>;
  optimum_is_regime_stable?: boolean;
  note?: string;
}

export interface Dsr {
  dsr: number | null;
  expected_max_sharpe_daily: number | null;
  expected_max_sharpe_ann?: number;
  n_trials?: number;
  note: string;
}

export interface Pbo {
  pbo: number | null;
  n_combinations: number;
  n_blocks?: number;
  median_oos_rank?: number;
  is_sharpe_mean_daily?: number;
  oos_sharpe_mean_daily?: number;
  degradation_ann?: number;
  note: string;
}

export interface Robustness {
  dsr: Dsr;
  pbo: Pbo;
  n_trials: number;
  sharpe_std_across_trials_ann: number;
  verdict: string;
}

export interface FeeModel {
  concentration_ref_half_width: number | null;
  multipliers: { range: RangeSpecDto; fee_multiplier: number }[];
  note: string;
  without_adjustment?: {
    best_range: string;
    best_hedge_ratio: number;
    annualized_pct: number;
  };
  ranking_is_assumption_sensitive?: boolean;
}

export interface CarryMetrics {
  annualized_pct: number;
  sharpe: number;
  sortino: number;
  max_dd_pct: number;
  vol_ann_pct: number;
  n_obs: number;
}

export interface Comparison {
  lp_naked: Cell;
  lp_partial_hedge: Cell;
  lp_full_hedge: Cell;
  cash_and_carry: CarryMetrics;
  lp_dynamic_hedge: Cell | null;
  partial_beats_naked: boolean;
  partial_beats_full: boolean;
  partial_beats_carry: boolean;
}

// ───── hedge dinâmico ─────

export interface ScheduleSummary {
  n_days: number;
  n_state_changes: number;
  mean_hedge_ratio: number;
  pct_days_short: number;
  pct_days_long: number;
  pct_days_flat: number;
  dwell_pct: Record<string, number>;
  blocked_by_cooldown: number;
  blocked_by_confidence: number;
}

export interface DynamicBand {
  p10: number;
  p50: number;
  p90: number;
  prob_positive_pct: number;
}

export interface DynamicBootstrap {
  available: boolean;
  reason?: string;
  n_paths: number;
  horizon_days: number;
  warmup_days: number;
  dynamic: DynamicBand & { sharpe_p50: number };
  static: Record<string, DynamicBand>;
  beats_naked_pct: number;
  beats_full_pct: number;
}

export interface DynamicSegment {
  key: string;
  regime: "bull" | "bear" | "range";
  regime_label: string;
  start: string;
  end: string;
  move_pct: number;
  vol_ann_pct: number;
  dynamic: Cell;
  naked_ann_pct: number;
  full_hedge_ann_pct: number;
  dynamic_beats_naked: boolean;
  dynamic_beats_full: boolean;
  dynamic_beats_both: boolean;
  schedule: ScheduleSummary;
}

export interface DynamicRegimeAgg {
  n_segments: number;
  median_dynamic_ann_pct: number;
  median_naked_ann_pct: number;
  median_full_ann_pct: number;
  n_positive: number;
  n_beats_both: number;
}

export interface DynamicVariant {
  variant: string;
  is_default: boolean;
  params: Record<string, number> | string;
  annualized_pct: number;
  sharpe: number;
  max_dd_pct: number;
  schedule: ScheduleSummary;
}

export interface DynamicHedge {
  available: boolean;
  reason?: string;
  config: Record<string, unknown>;
  window: Cell;
  schedule: ScheduleSummary;
  readings_sample: {
    date: string;
    state: string;
    score: number;
    confidence: number;
    hedge_ratio: number;
    changed: boolean;
    reason: string;
  }[];
  comparison: {
    dynamic_ann_pct: number;
    naked_ann_pct: number;
    full_hedge_ann_pct: number;
    best_static_ann_pct: number | null;
    best_static_hedge_ratio: number | null;
    beats_naked: boolean;
    beats_full: boolean;
    beats_best_static: boolean;
  };
  bootstrap: DynamicBootstrap;
  regimes: {
    available: boolean;
    reason?: string;
    segments: DynamicSegment[];
    by_regime: Partial<Record<"bull" | "bear" | "range", DynamicRegimeAgg>>;
    n_segments_positive: number;
    n_segments: number;
    n_regimes_positive: number;
    n_regimes: number;
    positive_in_multiple_regimes: boolean;
  };
  variants: {
    variants: DynamicVariant[];
    pbo_across_variants: Pbo;
    default_ann_pct: number;
    best_variant: string;
    best_ann_pct: number;
    spread_pp: number;
    default_is_best: boolean;
    n_variants_positive: number;
    n_variants: number;
    tuning_sensitivity_note: string;
  };
  dsr: Dsr;
  warnings: string[];
}

export interface WindowMetaDto {
  key: string;
  label: string;
  start: string;
  end: string;
  days: number;
  asset_move_pct: number;
  fee_apr_mean_pct: number;
  funding_ann_pct: number;
}

export interface LvrCurvePoint {
  width_pct: number;
  concentration: number;
  time_in_range: number;
  fee_apr_pct: number;
  lvr_ann_pct: number;
  net_pct: number;
}

export interface Lvr {
  sigma_ann_pct: number;
  fee_apr_pct: number;
  concentration_ref_half_width: number;
  concentration_ref: number;
  lvr_full_range_pct: number;
  lvr_at_ref_pct: number;
  net_at_ref_pct: number;
  profitable_by_construction: boolean;
  fee_over_lvr: number | null;
  breakeven_concentration: number | null;
  breakeven_half_width_pct: number | null;
  curve: LvrCurvePoint[];
  n_days: number;
  notes: string[];
}

export interface LabResponse {
  disclaimer: string;
  inputs: LabRequest;
  market: {
    pair: string;
    pool: string;
    pool_label: string;
    model: string;
    chain: string;
    window: WindowMetaDto;
    window_fallback: boolean;
    data_notes: string[];
    data_fetched_at: string;
    sources: Record<string, string>;
  };
  window_days: number;
  n_configs_tested: number;
  range_specs: RangeSpecDto[];
  asym_heuristic: {
    down: number;
    up: number;
    down_source: string;
    up_source: string;
    width_pct: number;
    skew: number;
    method: string;
  } | null;
  focus_range: RangeSpecDto;
  matrix: Cell[];
  surface_symmetric: Cell[];
  best: {
    by_sharpe: Cell;
    by_return: Cell;
    best_symmetric: Cell | null;
    best_asymmetric: Cell | null;
    asymmetric_beats_symmetric: boolean;
  };
  hedge_curve: { window: Cell[]; bootstrap: Bootstrap };
  comparison: Comparison;
  scenarios: Scenarios;
  regimes: Regimes;
  robustness: Robustness;
  fee_model: FeeModel;
  dynamic_hedge: DynamicHedge | null;
  lvr: Lvr;
  warnings: string[];
}

export function fetchLabMeta(signal?: AbortSignal): Promise<LabMeta> {
  return apiFetch<LabMeta>("/api/strategy-lab/meta", { signal });
}

export function runLab(req: LabRequest, signal?: AbortSignal): Promise<LabResponse> {
  return apiFetch<LabResponse>("/api/strategy-lab", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
    signal,
  });
}
