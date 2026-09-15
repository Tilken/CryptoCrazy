/**
 * Client de /api/mint/* — plano de transação não-custodial.
 *
 * O backend verifica os endereços on-chain e devolve o que precisa ser
 * assinado. Nenhuma função aqui envia transação.
 */
import { API_BASE } from "./portfolio-api";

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
      if (body && typeof body === "object" && "detail" in body &&
          typeof (body as { detail: unknown }).detail === "string") {
        detail = (body as { detail: string }).detail;
      }
    } catch {
      /* corpo não-JSON */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export interface MintablePoolDto {
  key: string;
  label: string;
  chain_id: number;
  chain: string;
  is_testnet: boolean;
  token_a: string;
  token_b: string;
  fee_tier: number;
  pair_key: string;
  pool_key: string;
}

export interface MintPoolsResponse {
  pools: MintablePoolDto[];
  fee: {
    bps: number;
    max_bps: number;
    min_usd: number;
    configured_chains: number[];
    model: string;
  };
}

export interface PlanCallDto {
  kind: "fee_transfer" | "approve" | "mint";
  token?: string;
  to?: string;
  spender?: string;
  amount_raw?: string;
  human?: number;
  why: string;
  params?: Record<string, unknown>;
}

export interface VerificationCheck {
  check: string;
  ok: boolean;
  got?: string | number;
  want?: string | number;
}

export interface MintPlanResponse {
  pool: {
    key: string; label: string; chain_id: number; chain: string;
    is_testnet: boolean; position_manager: string; explorer: string;
    pair_key: string; pool_key: string;
  };
  verification: {
    ok: boolean; pool_address: string; token0: string; token1: string;
    dec0: number; dec1: number; fee_tier: number; tick_spacing: number;
    current_tick: number; liquidity: string;
    checks: VerificationCheck[]; error: string;
  };
  range: {
    tick_lower: number; tick_upper: number;
    price_lower01: number; price_upper01: number; tick_spacing: number;
    requested_down_pct: number; requested_up_pct: number;
    volatile_is_token0: boolean; price01_now: number;
    usd_price_onchain: number; usd_price_hint: number | null;
    usd_lower: number; usd_upper: number;
  };
  amounts: {
    amount0_human: number; amount1_human: number;
    amount0_raw: string; amount1_raw: string;
    amount0_min_raw: string; amount1_min_raw: string;
    slippage_bps: number; capital_usd: number;
  };
  fee: {
    bps: number; amount0_raw: number; amount1_raw: number;
    amount0_human: number; amount1_human: number; usd_estimate: number;
    recipient: string | null; waived: boolean; waived_reason: string;
  };
  calls: PlanCallDto[];
  notes: string[];
  disclaimer: string;
}

export interface MintPlanRequest {
  pool_key: string;
  capital_usd: number;
  range_down_pct: number;
  range_up_pct: number;
  recipient: string;
  usd_price_hint?: number | null;
  slippage_bps?: number;
}

export function fetchMintPools(signal?: AbortSignal): Promise<MintPoolsResponse> {
  return apiFetch<MintPoolsResponse>("/api/mint/pools", { signal });
}

export function fetchMintPlan(
  req: MintPlanRequest, signal?: AbortSignal,
): Promise<MintPlanResponse> {
  return apiFetch<MintPlanResponse>("/api/mint/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
    signal,
  });
}
