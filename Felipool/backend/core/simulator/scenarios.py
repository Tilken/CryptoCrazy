"""Cenários estáticos de preço (-30%..+30%) para LP + hedge parcial.

Suporta os dois modelos de pool: "univ3" (CL contínua tick-based) e
"dlmm" (bins discretos Meteora).
"""
from __future__ import annotations

from typing import Optional

from core.simulator.engine import open_position

SCENARIO_MOVES = tuple(range(-30, 31, 5))


def scenario_table(
    lp_usd: float,
    entry_price: float,
    range_width: float,
    hedge_ratio: float = 1.0,
    model: str = "univ3",
    model_params: Optional[dict] = None,
) -> list[dict]:
    """P&L instantâneo por cenário de preço, LP vs LP+hedge.

    hedge = short estático de hedge_ratio × delta do entry (fees/funding
    não incluídos — isso é o custo de convexidade puro).
    """
    pos = open_position(model, model_params, entry_price, range_width, lp_usd)
    qty_s = hedge_ratio * pos.amt_base(entry_price)

    out = []
    for mv in SCENARIO_MOVES:
        P1 = entry_price * (1 + mv / 100.0)
        lp_pnl = pos.value(P1) - lp_usd
        hedge_pnl = qty_s * (entry_price - P1)
        out.append({
            "price_move_pct": mv,
            "price": round(P1, 2),
            "lp_pnl_usd": round(lp_pnl, 2),
            "hedge_pnl_usd": round(hedge_pnl, 2),
            "combined_pnl_usd": round(lp_pnl + hedge_pnl, 2),
            "residual_delta_usd": round((pos.amt_base(P1) - qty_s) * P1, 2),
        })
    return out
