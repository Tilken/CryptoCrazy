"""Cenários estáticos de preço (-30%..+30%) para LP + hedge parcial."""
from __future__ import annotations

from core.uniswap_math import lp_amounts, lp_value

SCENARIO_MOVES = tuple(range(-30, 31, 5))


def scenario_table(
    lp_usd: float,
    entry_price: float,
    range_width: float,
    hedge_ratio: float = 1.0,
) -> list[dict]:
    """P&L instantâneo por cenário de preço, LP vs LP+hedge.

    hedge = short estático de hedge_ratio × delta do entry (fees/funding
    não incluídos — isso é o custo de convexidade puro).
    """
    lower, upper = entry_price * (1 - range_width), entry_price * (1 + range_width)
    L = lp_usd / lp_value(entry_price, lower, upper, 1.0)
    a0, _ = lp_amounts(entry_price, lower, upper, L)
    qty_s = hedge_ratio * a0

    out = []
    for mv in SCENARIO_MOVES:
        P1 = entry_price * (1 + mv / 100.0)
        lp_pnl = lp_value(P1, lower, upper, L) - lp_usd
        hedge_pnl = qty_s * (entry_price - P1)
        a0_now, _ = lp_amounts(P1, lower, upper, L)
        out.append({
            "price_move_pct": mv,
            "price": round(P1, 2),
            "lp_pnl_usd": round(lp_pnl, 2),
            "hedge_pnl_usd": round(hedge_pnl, 2),
            "combined_pnl_usd": round(lp_pnl + hedge_pnl, 2),
            "residual_delta_usd": round((a0_now - qty_s) * P1, 2),
        })
    return out
