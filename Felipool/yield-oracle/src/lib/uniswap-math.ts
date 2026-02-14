/**
 * Uniswap V3 math utilities — pure functions, zero dependencies.
 *
 * Core formulas:
 *   tick = floor( log(price_adjusted) / log(1.0001) )
 *   sqrtPriceX96 = sqrt(1.0001^tick) * 2^96
 *
 * "price" here always means token1-per-token0 in human-readable form.
 */

// ─── Tick spacing per fee tier ───────────────────────────────────────────────
export const FEE_TICK_SPACING: Record<number, number> = {
  100: 1, // 0.01%
  500: 10, // 0.05%
  3000: 60, // 0.3%
  10000: 200, // 1%
};

// Map basis-point labels to Solidity fee values
export const BPS_TO_FEE: Record<number, number> = {
  1: 100,
  5: 500,
  30: 3000,
  100: 10000,
};

const MIN_TICK = -887272;
const MAX_TICK = 887272;
const Q96 = 2n ** 96n;

// ─── Price ↔ Tick ────────────────────────────────────────────────────────────

/**
 * Convert a human-readable price to a Uniswap V3 tick.
 *
 * @param price   - token1 per token0 (e.g. 2000 USDC per WETH)
 * @param d0      - decimals of token0
 * @param d1      - decimals of token1
 * @returns int24 tick
 */
export function priceToTick(price: number, d0: number, d1: number): number {
  // Uniswap stores price as token1/token0 adjusted for decimals
  const adjusted = price * 10 ** (d0 - d1);
  const raw = Math.floor(Math.log(adjusted) / Math.log(1.0001));
  return Math.max(MIN_TICK, Math.min(MAX_TICK, raw));
}

/**
 * Snap a tick to the nearest valid tick for a given fee tier.
 */
export function nearestUsableTick(tick: number, fee: number): number {
  const spacing = FEE_TICK_SPACING[fee] ?? 60;
  return Math.round(tick / spacing) * spacing;
}

/**
 * Convert a tick back to a human-readable price.
 */
export function tickToPrice(tick: number, d0: number, d1: number): number {
  const adjusted = 1.0001 ** tick;
  return adjusted / 10 ** (d0 - d1);
}

// ─── SqrtPriceX96 ────────────────────────────────────────────────────────────

/**
 * Compute sqrtPriceX96 from a tick.
 *
 * sqrtPriceX96 = sqrt(1.0001^tick) * 2^96
 *
 * We use Number for the intermediate math (fine for tick range)
 * then convert to bigint for the final Q96 multiplication.
 */
export function getSqrtRatioAtTick(tick: number): bigint {
  const sqrtPrice = Math.sqrt(1.0001 ** tick);
  // Multiply by 2^96 — use BigInt for precision
  return BigInt(Math.floor(sqrtPrice * Number(Q96)));
}

// ─── Token amount helpers ────────────────────────────────────────────────────

/**
 * Convert a human amount (e.g. 0.5 ETH) to the raw uint256 value
 * that Solidity expects, accounting for token decimals.
 */
export function parseTokenAmount(amount: number, decimals: number): bigint {
  // Avoid floating-point dust: work with string split
  const [whole, frac = ""] = amount.toString().split(".");
  const padded = (frac + "0".repeat(decimals)).slice(0, decimals);
  return BigInt(whole + padded);
}

/**
 * Apply slippage to an amount (returns the minimum acceptable amount).
 *
 * @param amount      raw bigint amount
 * @param slippageBps slippage in basis points (e.g. 50 = 0.5%)
 */
export function applySlippage(amount: bigint, slippageBps: number): bigint {
  return (amount * BigInt(10000 - slippageBps)) / 10000n;
}

// ─── Token ordering ──────────────────────────────────────────────────────────

/**
 * Uniswap V3 requires token0 < token1 by address.
 * Returns [token0, token1, inverted] where inverted = true if we swapped.
 */
export function sortTokens(
  addressA: `0x${string}`,
  addressB: `0x${string}`
): { token0: `0x${string}`; token1: `0x${string}`; inverted: boolean } {
  const a = BigInt(addressA);
  const b = BigInt(addressB);
  if (a < b) {
    return { token0: addressA, token1: addressB, inverted: false };
  }
  return { token0: addressB, token1: addressA, inverted: true };
}
