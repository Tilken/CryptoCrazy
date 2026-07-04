"""Matemática Uniswap V3 para IL concentrado + hedge (ferramenta pessoal).

Todas as funções trabalham em unidades HUMANAS (preço = token1 por token0,
ex.: USDC por cbBTC; quantidades em tokens inteiros). As fórmulas de
liquidez V3 são consistentes sob qualquer convenção de unidade uniforme.

Referência (whitepaper V3):
    posição com range [Pa, Pb] e liquidez L, no preço P:
      P <= Pa: amt0 = L*(√Pb-√Pa)/(√Pa·√Pb),  amt1 = 0
      P >= Pb: amt0 = 0,                       amt1 = L*(√Pb-√Pa)
      dentro:  amt0 = L*(√Pb-√P)/(√P·√Pb),     amt1 = L*(√P-√Pa)
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def lp_amounts(price: float, lower: float, upper: float, liquidity: float) -> tuple[float, float]:
    """(amt0, amt1) de uma posição V3 com liquidez L no preço dado."""
    if lower <= 0 or upper <= lower or liquidity <= 0:
        return 0.0, 0.0
    sa, sb = math.sqrt(lower), math.sqrt(upper)
    sp = math.sqrt(max(price, 1e-18))
    if sp <= sa:
        return liquidity * (sb - sa) / (sa * sb), 0.0
    if sp >= sb:
        return 0.0, liquidity * (sb - sa)
    return liquidity * (sb - sp) / (sp * sb), liquidity * (sp - sa)


def liquidity_from_amounts(price: float, lower: float, upper: float,
                           amt0: float, amt1: float) -> float:
    """Liquidez implícita de uma posição observada (amt0, amt1) no preço atual.

    Dentro do range usa o MENOR dos dois L implícitos (posição consistente);
    fora do range só um lado carrega informação.
    """
    if lower <= 0 or upper <= lower:
        return 0.0
    sa, sb = math.sqrt(lower), math.sqrt(upper)
    sp = math.sqrt(max(price, 1e-18))
    if sp <= sa:
        return amt0 * sa * sb / (sb - sa) if amt0 > 0 else 0.0
    if sp >= sb:
        return amt1 / (sb - sa) if amt1 > 0 else 0.0
    candidates = []
    if amt0 > 0 and sb > sp:
        candidates.append(amt0 * sp * sb / (sb - sp))
    if amt1 > 0 and sp > sa:
        candidates.append(amt1 / (sp - sa))
    return min(candidates) if candidates else 0.0


def lp_value(price: float, lower: float, upper: float, liquidity: float) -> float:
    """Valor da posição LP em unidades de token1 (USD se token1 ≈ USDC)."""
    amt0, amt1 = lp_amounts(price, lower, upper, liquidity)
    return amt0 * price + amt1


def il_vs_hold(entry_price: float, current_price: float,
               lower: float, upper: float) -> float:
    """IL fracional (<= 0) de uma LP concentrada aberta em entry_price,
    avaliada em current_price, vs segurar a composição de entrada.

    Retorna lp_value/hold_value - 1 (ex.: -0.062 = -6.2%). Fees não inclusas.
    """
    L = 1.0  # escala cancela na razão
    a0, a1 = lp_amounts(entry_price, lower, upper, L)
    hold = a0 * current_price + a1
    if hold <= 0:
        return 0.0
    lp = lp_value(current_price, lower, upper, L)
    return lp / hold - 1.0


@dataclass
class IlProjectionPoint:
    price_move_pct: float
    price_usd: float
    lp_value_usd: float
    hold_value_usd: float
    il_pct: float          # (lp/hold - 1) * 100

    def to_dict(self) -> dict:
        return {
            "price_move_pct": self.price_move_pct,
            "price_usd": round(self.price_usd, 2),
            "lp_value_usd": round(self.lp_value_usd, 2),
            "hold_value_usd": round(self.hold_value_usd, 2),
            "il_pct": round(self.il_pct, 2),
        }


DEFAULT_MOVES = (-30.0, -20.0, -10.0, 0.0, 10.0, 20.0, 30.0)


def hedge_projection(
    amt0: float, amt1: float,
    current_price: float, lower: float, upper: float,
    moves: tuple[float, ...] = DEFAULT_MOVES,
) -> list[IlProjectionPoint]:
    """Projeção de IL da posição ATUAL (amt0, amt1) para movimentos de preço.

    "hold" = manter a composição atual sem LP; a diferença lp - hold é o IL
    incremental a partir de agora (o que um hedge delta-neutro protegeria).

    A liquidez é ancorada pelo VALOR total atual (lp == hold no movimento 0
    por construção): a composição de um hypervisor Gamma (base + limit +
    saldos ociosos) nunca é exatamente uma LP de range único, então usamos
    o range base como forma da curva e o valor real como escala.
    """
    hold_now = amt0 * current_price + amt1
    unit_value = lp_value(current_price, lower, upper, 1.0)
    L = hold_now / unit_value if unit_value > 0 else 0.0
    out: list[IlProjectionPoint] = []
    for mv in moves:
        p = current_price * (1 + mv / 100.0)
        if p <= 0:
            continue
        hold = amt0 * p + amt1
        lp = lp_value(p, lower, upper, L) if L > 0 else hold
        il_pct = ((lp / hold - 1.0) * 100.0) if hold > 0 else 0.0
        out.append(IlProjectionPoint(
            price_move_pct=mv, price_usd=p,
            lp_value_usd=lp, hold_value_usd=hold, il_pct=il_pct,
        ))
    return out
