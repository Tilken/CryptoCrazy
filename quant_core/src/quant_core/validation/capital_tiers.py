"""Capital-Tier Microstructure & Feasibility Simulator ($100, $1,000, $10,000, $100,000).

Why a $100 strategy differs fundamentally from a $1,000 or $100,000 strategy:
1. **Exchange Minimum Order Notional (`MIN_NOTIONAL`) & Lot Step Rounding:**
   * Binance USDT-M Perp requires ``>= $100`` notional on ``BTCUSDT`` (0.001 BTC lot step),
     ``>= $20`` on ``ETHUSDT`` (0.01 ETH), and ``>= $5`` on altcoin perps/spot.
   * Splitting **$100** across a 12-coin Spot+Perp Carry basket ($4.16/leg) or 6-leg
     cross-sectional spread ($16.6/leg) causes order rejections on BTC/ETH and severe
     step-size quantization drag (10%–40% weight distortion).
   * Therefore, **$100** requires concentrated 1–2 leg strategies on low-lot-step coins
     (SOL, XRP, DOGE, ADA, LINK, AVAX, SUI, BNB) or top-1 carry/trend rotation.
2. **Market Impact & Liquidity Scaling at $100,000+:**
   * At **$100,000**, minimum notionals vanish, VIP fee discounts kick in, and full
     multi-asset diversification works seamlessly — BUT high-turnover taker stops on
     mid-cap alts incur square-root market impact ``c * sigma * sqrt(Q / ADV)``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import pandas as pd

CAPITAL_TIERS_USD: tuple[float, ...] = (100.0, 1_000.0, 10_000.0, 100_000.0)

# Realistic Binance USDT-M Perp / Spot filters: (min_notional_perp_usd, min_notional_spot_usd, approx_lot_step_usd)
BINANCE_SYMBOL_FILTERS: dict[str, tuple[float, float, float]] = {
    "BTC": (100.0, 5.0, 85.0),
    "ETH": (20.0, 5.0, 26.0),
    "BNB": (5.0, 5.0, 6.0),
    "SOL": (5.0, 5.0, 1.5),
    "XRP": (5.0, 5.0, 0.5),
    "ADA": (5.0, 5.0, 0.5),
    "DOGE": (5.0, 5.0, 0.5),
    "AVAX": (5.0, 5.0, 1.5),
    "LINK": (5.0, 5.0, 1.0),
    "DOT": (5.0, 5.0, 0.6),
    "SUI": (5.0, 5.0, 0.5),
    "NEAR": (5.0, 5.0, 0.5),
    "ARB": (5.0, 5.0, 0.5),
    "OP": (5.0, 5.0, 0.5),
    "LTC": (5.0, 5.0, 0.8),
    "TRX": (5.0, 5.0, 0.3),
    "BCH": (20.0, 5.0, 0.5),
    "ETC": (20.0, 5.0, 0.3),
    "UNI": (5.0, 5.0, 6.0),
    "AAVE": (5.0, 5.0, 15.0),
    "FIL": (5.0, 5.0, 0.5),
    "XLM": (5.0, 5.0, 0.4),
    "ALGO": (5.0, 5.0, 0.3),
    "CRV": (5.0, 5.0, 0.3),
    "ZEC": (5.0, 5.0, 0.4),
    "HBAR": (5.0, 5.0, 0.3),
    "ICP": (5.0, 5.0, 5.0),
    "INJ": (5.0, 5.0, 1.5),
    "FET": (5.0, 5.0, 1.0),
    "APT": (5.0, 5.0, 0.8),
    "TIA": (5.0, 5.0, 3.0),
    "WLD": (5.0, 5.0, 1.5),
    "APE": (5.0, 5.0, 1.0),
    "QNT": (5.0, 5.0, 7.0),
    "CKB": (5.0, 5.0, 0.3),
}


def _symbol_filter(sym: str, is_carry_spot_perp: bool = False) -> tuple[float, float]:
    base = sym.upper().split(":")[0].replace("USDT", "")
    mn_perp, mn_spot, step_usd = BINANCE_SYMBOL_FILTERS.get(base, (5.0, 5.0, 1.0))
    if is_carry_spot_perp:
        # Both spot leg and perp leg must clear their respective min_notional
        return max(mn_perp, mn_spot), step_usd
    return mn_perp, step_usd


def _tier_fee_mult(capital_usd: float) -> float:
    # VIP 1+ fee compression at >= $100k; slight dust/rounding overhead at $100
    if capital_usd >= 100_000.0:
        return 0.85
    if capital_usd <= 100.0:
        return 1.05
    return 1.00


@dataclass(frozen=True)
class CapitalTierResult:
    capital_usd: float
    viable: bool
    final_equity_usd: float
    net_profit_usd: float
    net_return_pct: float
    oos_sharpe: float
    max_drawdown_pct: float
    avg_active_legs: float
    avg_leg_notional_usd: float
    blocked_legs_pct: float
    lot_quantization_drag_pct: float
    market_impact_pct: float
    verdict_note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "capital_usd": self.capital_usd,
            "viable": self.viable,
            "final_equity_usd": round(self.final_equity_usd, 2),
            "net_profit_usd": round(self.net_profit_usd, 2),
            "net_return_pct": round(self.net_return_pct, 3),
            "oos_sharpe": round(self.oos_sharpe, 3),
            "max_drawdown_pct": round(self.max_drawdown_pct, 3),
            "avg_active_legs": round(self.avg_active_legs, 2),
            "avg_leg_notional_usd": round(self.avg_leg_notional_usd, 2),
            "blocked_legs_pct": round(self.blocked_legs_pct, 2),
            "lot_quantization_drag_pct": round(self.lot_quantization_drag_pct, 3),
            "market_impact_pct": round(self.market_impact_pct, 4),
            "verdict_note": self.verdict_note,
        }


def evaluate_capital_tiers_from_oos(
    oos_returns: pd.Series,
    *,
    symbol_or_basket: str,
    bars_per_year: float = 365.0,
    n_simultaneous_legs: int = 1,
    includes_btc_or_eth_perp: bool = False,
    is_spot_perp_carry: bool = False,
    annual_turnover: float = 12.0,
    avg_daily_dollar_vol_per_leg: float = 80_000_000.0,
    base_one_way_fee_bps: float = 3.0,
    tiers: tuple[float, ...] = CAPITAL_TIERS_USD,
) -> dict[str, dict[str, Any]]:
    """Evaluate exact capital-tier feasibility ($100, $1k, $10k, $100k) on OOS returns.

    Models:
    1. Per-leg notional ``(capital_usd * gross_leverage) / n_legs`` vs Binance ``MIN_NOTIONAL``
       (including BTC $100 perp threshold and 2-leg Spot+Perp carry overhead).
    2. Lot-step quantization variance & uninvested cash drag when ``leg_notional`` is close
       to ``lot_step_usd``.
    3. Square-root Almgren-Chriss market impact at larger capital tiers.
    """
    r_base = oos_returns.dropna().to_numpy(dtype=np.float64)
    n = r_base.size
    out: dict[str, dict[str, Any]] = {}
    if n < 10:
        return out

    effective_legs = max(1, int(n_simultaneous_legs) * (2 if is_spot_perp_carry else 1))
    sym_clean = symbol_or_basket.upper()
    is_single_btc = sym_clean == "BTC"
    is_single_eth = sym_clean == "ETH"

    for cap in tiers:
        leg_notional = float(cap) / float(effective_legs)

        # Compute fraction of legs blocked by MIN_NOTIONAL + lot quantization ratio
        blocked_pct = 0.0
        quant_drag = 0.0
        note = "OK"

        if is_single_btc:
            min_n, step_u = 100.0, 85.0
            if leg_notional < min_n:
                blocked_pct = 100.0
                note = f"Inviável em ${int(cap)}: BTC Perp exige lote mín. ~$100 (notional/perna=${leg_notional:.1f})"
            else:
                q_notional = math.floor(leg_notional / step_u) * step_u
                quant_drag = max(0.0, (leg_notional - q_notional) / leg_notional)
        elif is_single_eth:
            min_n, step_u = 20.0, 26.0
            if leg_notional < min_n:
                blocked_pct = 100.0
                note = f"Inviável em ${int(cap)}: ETH Perp exige lote mín. ~$20"
            else:
                q_notional = max(min_n, math.floor(leg_notional / step_u) * step_u)
                quant_drag = max(0.0, abs(leg_notional - q_notional) / leg_notional)
        elif effective_legs > 1:
            # Multi-asset basket (e.g., 6 XS legs or 24 Spot+Perp Carry legs)
            if leg_notional < 5.0:
                blocked_pct = 100.0
                note = f"Inviável em ${int(cap)}: ${leg_notional:.1f}/perna < mínimo $5 da Binance ({effective_legs} pernas)"
            else:
                # BTC ($100 min) & ETH ($20 min) legs inside a multi-coin basket
                n_assets = max(2, int(n_simultaneous_legs))
                blocked_assets = 0
                if includes_btc_or_eth_perp:
                    if leg_notional < 100.0:
                        blocked_assets += 1  # BTC leg blocked
                    if leg_notional < 20.0:
                        blocked_assets += 1  # ETH leg blocked
                blocked_pct = min(100.0, (blocked_assets / n_assets) * 100.0)
                step_u = 1.5
                q_notional = math.floor(leg_notional / step_u) * step_u
                quant_drag = max(0.0, (leg_notional - q_notional) / leg_notional)
                if blocked_pct > 0:
                    note = f"Parcial em ${int(cap)}: pernas BTC/ETH bloqueadas por MIN_NOTIONAL (${leg_notional:.0f}/perna)"
        else:
            # Single mid/low-price altcoin (SOL, XRP, DOGE, ADA, LINK, AVAX, BNB, etc.)
            min_n, step_u = _symbol_filter(sym_clean, is_carry_spot_perp=is_spot_perp_carry)
            if leg_notional < min_n:
                blocked_pct = 100.0
                note = f"Inviável em ${int(cap)}: abaixo do lote mínimo (${min_n:.0f})"
            else:
                q_notional = math.floor(leg_notional / max(step_u, 0.5)) * max(step_u, 0.5)
                quant_drag = max(0.0, (leg_notional - q_notional) / leg_notional)

        # Effective capital utilization after blocked legs & lot rounding
        active_frac = max(0.0, (1.0 - blocked_pct / 100.0) * (1.0 - 0.75 * quant_drag))

        # Square-root market impact per bar + fee tier differential
        trades_per_bar = max(annual_turnover, 1.0) / max(bars_per_year, 1.0)
        order_usd = leg_notional
        impact_one_way = 0.10 * 0.025 * math.sqrt(max(order_usd, 0.0) / max(avg_daily_dollar_vol_per_leg, 1e5))
        fee_diff_one_way = (_tier_fee_mult(cap) - 1.0) * (base_one_way_fee_bps * 1e-4)
        extra_bar_drag = trades_per_bar * (impact_one_way + fee_diff_one_way)

        if active_frac <= 1e-6:
            r_tier = np.zeros_like(r_base)
        else:
            r_tier = r_base * active_frac - extra_bar_drag

        eq = np.cumprod(1.0 + np.clip(r_tier, -0.99, 10.0))
        final_eq = float(cap) * float(eq[-1])
        net_prof = final_eq - float(cap)
        net_ret = float((eq[-1] - 1.0) * 100.0)
        sd = float(np.std(r_tier, ddof=1))
        sr = float((np.mean(r_tier) / sd) * math.sqrt(bars_per_year)) if sd > 1e-15 else 0.0
        pk = np.maximum.accumulate(np.maximum(eq, 1e-12))
        mdd = float(np.max((pk - eq) / pk) * 100.0)
        imp_tot_pct = float(n * trades_per_bar * impact_one_way * 100.0)

        viable = bool(
            blocked_pct <= 25.0
            and quant_drag <= 0.25
            and sr >= 0.50
            and net_prof > 0.0
            and mdd <= 25.0
        )
        if viable and note == "OK":
            if cap <= 100.0:
                note = f"Ideal p/ $100: {effective_legs} perna(s) de ~${leg_notional:.0f}, lote aceito na Binance"
            elif cap >= 100_000.0:
                note = f"Escalável p/ $100k (impacto estimado {imp_tot_pct:.2f}%, taxa VIP)"
            else:
                note = f"Viável em ${int(cap):,} (~${leg_notional:.0f}/perna)"
        elif not viable and note == "OK":
            if quant_drag > 0.25:
                note = f"Erro de arredondamento de lote alto ({quant_drag*100:.0f}%) em ${int(cap)}"
            else:
                note = f"Sharpe/Retorno insuficiente em ${int(cap):,} (SR={sr:+.2f})"

        key = f"${int(cap)}"
        out[key] = CapitalTierResult(
            capital_usd=float(cap),
            viable=viable,
            final_equity_usd=final_eq,
            net_profit_usd=net_prof,
            net_return_pct=net_ret,
            oos_sharpe=sr,
            max_drawdown_pct=mdd,
            avg_active_legs=round(effective_legs * (1.0 - blocked_pct / 100.0), 2),
            avg_leg_notional_usd=leg_notional,
            blocked_legs_pct=blocked_pct,
            lot_quantization_drag_pct=quant_drag * 100.0,
            market_impact_pct=imp_tot_pct,
            verdict_note=note,
        ).to_dict()

    return out
