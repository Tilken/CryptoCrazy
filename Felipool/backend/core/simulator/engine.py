"""Engine de backtest LP concentrado + hedge — validada em 2026-07-04.

Verificações da validação (docs/VALIDACAO_BACKTEST_20260704.md):
- matemática V3 = 0.000% vs LiquidityAmounts.sol; tick→preço 0.075% vs on-chain
- comportamento = teoria de opções: perda ∝ variância realizada
  (movimento suave +10% ≈ -0.5%; ida-e-volta ±10% ≈ -2.4%)

A engine NÃO recomenda nada — só calcula. Números negativos saem negativos.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict, field
from typing import Any, Optional

from core.uniswap_math import lp_amounts, lp_value
from core.simulator.dlmm_math import DlmmPosition


class Univ3Position:
    """Posição CL contínua (Uniswap v3/v4, Orca Whirlpools, Aerodrome
    Slipstream — todos tick-based com a mesma matemática, validada on-chain)."""

    def __init__(self, entry_price: float, lower: float, upper: float, value_usd: float):
        self.lower, self.upper = lower, upper
        unit = lp_value(entry_price, lower, upper, 1.0)
        if unit <= 0:
            raise ValueError("range inválido")
        self.L = value_usd / unit

    def in_range(self, price: float) -> bool:
        return self.lower <= price <= self.upper

    def value(self, price: float) -> float:
        return lp_value(price, self.lower, self.upper, self.L)

    def amt_base(self, price: float) -> float:
        return lp_amounts(price, self.lower, self.upper, self.L)[0]

    def rescale(self, price: float, new_value: float) -> None:
        """Re-ancora o valor mantendo o range (saque parcial p/ margem)."""
        unit = lp_value(price, self.lower, self.upper, 1.0)
        self.L = new_value / unit if unit > 0 else 0.0


def open_position(model: str, model_params: Optional[dict],
                  price: float, range_width: float, value_usd: float,
                  bounds: Optional[tuple[float, float]] = None):
    """Factory: posição ancorada em `price`.

    Simétrica (bounds=None): [P·(1−w), P·(1+w)].
    Assimétrica: bounds=(down, up) frações → [P·(1−down), P·(1+up)].
    """
    down, up = (range_width, range_width) if bounds is None else bounds
    if not (0 < down < 1) or up <= 0:
        raise ValueError(f"bounds inválidos: down={down}, up={up}")
    lower, upper = price * (1 - down), price * (1 + up)
    if model == "dlmm":
        step = int((model_params or {}).get("bin_step_bps", 20))
        return DlmmPosition.open(price, lower, upper, step, value_usd)
    if model == "univ3":
        return Univ3Position(price, lower, upper, value_usd)
    raise ValueError(f"modelo de pool desconhecido: {model}")


def concentration_factor(down: float, up: float) -> float:
    """Eficiência de capital de um range [P(1−down), P(1+up)] vs full-range (V2).

    Do whitepaper V3: V = L·(2√P − √Pa − P/√Pb); full range → V = L·2√P.
    Logo o ganho de concentração é 2 / (2 − √(1−down) − 1/√(1+up)).
    ±10% ≈ 20x, ±50% ≈ 4.2x.
    """
    a = math.sqrt(max(1.0 - down, 1e-12))
    b = 1.0 / math.sqrt(1.0 + up)
    denom = 2.0 - a - b
    return 2.0 / denom if denom > 1e-12 else 1e6


def fee_concentration_multiplier(down: float, up: float, ref_half_width: float) -> float:
    """Quanto ESTA posição captura do apyBase do pool.

    O apyBase do DeFiLlama é fees/TVL do pool inteiro — ou seja, o rendimento
    do LP MÉDIO daquele pool, que já está concentrado. Uma posição mais larga
    que a média captura MENOS que o apyBase; mais estreita, mais.

    Sem este ajuste, uma varredura de ranges é inútil: todo range ganharia a
    mesma taxa de fee e o mais largo venceria sempre (fica em range e não
    paga re-range). `ref_half_width` é a concentração média presumida do pool
    — parâmetro explícito porque NÃO é observável no apyBase.
    """
    if ref_half_width <= 0:
        return 1.0
    return concentration_factor(down, up) / concentration_factor(ref_half_width, ref_half_width)


@dataclass
class CostParams:
    """Custos ajustáveis pelo usuário (defaults = medidos em 2026-07)."""
    pool_fee_pct: float = 0.05        # fee tier do pool (swap de entrada/rebalanço)
    slippage_pct: float = 0.05
    rebalance_cost_pct: float = 0.15  # custo total de re-range (% do valor da LP)
    perp_fee_pct: float = 0.045       # taker Hyperliquid
    gas_per_tx_usd: float = 0.03      # Base pós-4844
    min_order_usd: float = 10.0       # ordem mínima HL
    margin_frac: float = 0.20         # fração do capital reservada p/ margem
    delta_drift_max_pct: float = 25.0 # rebalanceia hedge além deste drift

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SimResult:
    final_usd: float
    net_pnl_usd: float
    net_return_pct: float
    annualized_pct: float
    days: int
    lp_fees_usd: float
    funding_usd: float
    il_gamma_usd: float
    perp_fees_usd: float
    rebalance_costs_usd: float
    gas_usd: float
    entry_costs_usd: float
    n_rebalances: int
    n_hedge_adjusts: int
    n_skipped_min_order: int
    n_margin_topups: int
    min_margin_ratio_pct: Optional[float]
    liquidated: bool
    days_in_range: int = 0
    fee_concentration_mult: float = 1.0
    # P&L de PREÇO da perna perp (sem funding/fees). Diagnóstico: já está
    # embutido no resíduo il_gamma_usd, que é (exposição da LP − hedge).
    hedge_price_pnl_usd: float = 0.0
    equity_curve: list[dict] = field(default_factory=list)

    def to_dict(self, include_curve: bool = True) -> dict:
        d = asdict(self)
        if not include_curve:
            d.pop("equity_curve")
        return d


def _annualize(pnl: float, capital: float, days: int) -> float:
    if capital <= 0 or days <= 0:
        return 0.0
    return pnl / capital * (365.0 / days) * 100.0


def run_lp_hedge(
    capital: float,
    range_width: float,          # fração (0.10 = ±10%)
    series: list[dict],          # [{date, close, fee_apr(%), funding(fração diária)}]
    costs: Optional[CostParams] = None,
    hedge_ratio: float = 1.0,    # 0.0 = LP nua .. 1.0 = delta-neutro
    fee_haircut: float = 1.0,
    model: str = "univ3",        # "univ3" (tick CL) | "dlmm" (bins Meteora)
    model_params: Optional[dict] = None,
    bounds: Optional[tuple[float, float]] = None,  # (down, up) → range assimétrico
    concentration_ref: Optional[float] = None,     # meia-largura do LP médio do pool
    hedge_schedule: Optional[list[float]] = None,  # fração por dia (hedge dinâmico)
) -> SimResult:
    """Backtest diário de LP concentrada com hedge short parcial/total.

    `concentration_ref`: se informado, escala as fees pela concentração desta
    posição vs a do LP médio do pool (ver fee_concentration_multiplier).
    None = comportamento legado (toda posição captura o apyBase cheio).

    `hedge_schedule`: fração de hedge POR DIA (mesmo comprimento de `series`),
    para estratégias que mudam a exposição ao longo do tempo. Aceita valores
    NEGATIVOS = long no perp (estados HALF_LONG/FULL_LONG do hedge dinâmico).
    Quando presente, ignora `hedge_ratio` e reserva a margem cheia — o
    schedule pode chegar a |1.0| e a estratégia não sabe o futuro.
    """
    if not series or len(series) < 2:
        raise ValueError("série precisa de >= 2 dias")
    if hedge_schedule is not None:
        if len(hedge_schedule) != len(series):
            raise ValueError("hedge_schedule precisa ter o tamanho da série")
        if any(not -1.0 <= h <= 1.0 for h in hedge_schedule):
            raise ValueError("hedge_schedule deve estar em [-1, 1]")
    elif not 0.0 <= hedge_ratio <= 1.0:
        raise ValueError("hedge_ratio deve estar em [0, 1]")
    if bounds is None and (range_width <= 0 or range_width >= 1):
        raise ValueError("range_width deve estar em (0, 1)")
    c = costs or CostParams()

    dynamic = hedge_schedule is not None
    ratio_0 = hedge_schedule[0] if dynamic else hedge_ratio
    hedged = dynamic or hedge_ratio > 0
    # A margem acompanha o NOTIONAL do hedge: um hedge de 30% precisa de 30%
    # da margem de um delta-neutro. Reservar a margem cheia para todo
    # hedge_ratio > 0 penalizaria artificialmente o hedge parcial.
    lp_frac = 1.0 - c.margin_frac * (1.0 if dynamic else hedge_ratio)
    lp_cash = capital * lp_frac
    margin = capital - capital * lp_frac

    P = series[0]["close"]
    gas_usd = 3 * c.gas_per_tx_usd
    entry_swap = lp_cash * 0.5 * (c.pool_fee_pct + c.slippage_pct) / 100.0
    lp_cash -= entry_swap + gas_usd

    down_f, up_f = (range_width, range_width) if bounds is None else bounds
    conc_mult = (fee_concentration_multiplier(down_f, up_f, concentration_ref)
                 if concentration_ref else 1.0)

    pos = open_position(model, model_params, P, range_width, lp_cash, bounds)
    qty_s = ratio_0 * pos.amt_base(P)
    perp_fees = abs(qty_s) * P * c.perp_fee_pct / 100.0
    margin -= perp_fees

    fees_earned = funding_net = lp_costs = hedge_price_pnl = 0.0
    n_rebal = n_adj = n_skipped = n_topups = 0
    days_in_range = 0
    min_margin_ratio = None
    liquidated = False
    curve = []

    for i, day in enumerate(series):
        P_prev, P = P, day["close"]
        ratio_t = hedge_schedule[i] if dynamic else hedge_ratio
        lp_val = pos.value(P)
        in_range = pos.in_range(P)

        if in_range:
            days_in_range += 1
            fees_earned += lp_val * (day["fee_apr"] / 100.0) / 365.0 * fee_haircut * conc_mult

        if qty_s != 0:
            pnl = qty_s * (P_prev - P)
            hedge_price_pnl += pnl
            margin += pnl
            fnd = qty_s * P * day["funding"]
            funding_net += fnd
            margin += fnd
            notion = abs(qty_s) * P
            mr = margin / notion
            min_margin_ratio = mr if min_margin_ratio is None else min(min_margin_ratio, mr)
            if mr < 0.15:
                # top-up puxando da LP (saque parcial 0.05% + 2 tx)
                need = 0.30 * notion - margin
                avail = max(0.0, lp_val - 1.0)
                take = min(need, avail)
                cost = take * 0.0005 + 2 * c.gas_per_tx_usd
                lp_val -= take + cost
                lp_costs += cost
                gas_usd += 2 * c.gas_per_tx_usd
                margin += take
                pos.rescale(P, max(lp_val, 0.0))
                n_topups += 1
                if margin < 0.05 * notion:
                    margin = max(0.0, margin)
                    qty_s = 0.0
                    liquidated = True

        if not in_range:
            cost = lp_val * c.rebalance_cost_pct / 100.0
            lp_costs += cost
            gas_usd += 3 * c.gas_per_tx_usd
            lp_val -= cost + 3 * c.gas_per_tx_usd
            pos = open_position(model, model_params, P, range_width,
                                max(lp_val, 1e-9), bounds)
            target = ratio_t * pos.amt_base(P)
            if hedged and not liquidated:
                dn = abs(target - qty_s) * P
                if dn >= c.min_order_usd:
                    fee = dn * c.perp_fee_pct / 100.0
                    perp_fees += fee
                    margin -= fee
                    qty_s = target
                else:
                    n_skipped += 1
            n_rebal += 1
        elif hedged and not liquidated:
            target = ratio_t * pos.amt_base(P)
            drift = abs(target - qty_s) * P
            ref = max(abs(qty_s) * P, 1e-9)
            if drift / ref > c.delta_drift_max_pct / 100.0:
                if drift >= c.min_order_usd:
                    fee = drift * c.perp_fee_pct / 100.0
                    perp_fees += fee
                    margin -= fee
                    qty_s = target
                    n_adj += 1
                else:
                    n_skipped += 1

        curve.append({"date": day["date"], "equity": lp_val + margin + fees_earned,
                      "price": P})

    final = curve[-1]["equity"]
    pnl = final - capital
    days = len(series)
    explained = fees_earned + funding_net - perp_fees - lp_costs - gas_usd - entry_swap
    il_gamma = pnl - explained

    return SimResult(
        final_usd=round(final, 2), net_pnl_usd=round(pnl, 2),
        net_return_pct=round(pnl / capital * 100, 2),
        annualized_pct=round(_annualize(pnl, capital, days), 2),
        days=days,
        lp_fees_usd=round(fees_earned, 2), funding_usd=round(funding_net, 2),
        il_gamma_usd=round(il_gamma, 2), perp_fees_usd=round(perp_fees, 2),
        rebalance_costs_usd=round(lp_costs, 2), gas_usd=round(gas_usd, 2),
        entry_costs_usd=round(entry_swap, 2),
        n_rebalances=n_rebal, n_hedge_adjusts=n_adj,
        n_skipped_min_order=n_skipped, n_margin_topups=n_topups,
        min_margin_ratio_pct=round(min_margin_ratio * 100, 1) if min_margin_ratio is not None else None,
        liquidated=liquidated,
        days_in_range=days_in_range,
        fee_concentration_mult=round(conc_mult, 4),
        hedge_price_pnl_usd=round(hedge_price_pnl, 2),
        equity_curve=curve,
    )


def run_carry(
    capital: float,
    series: list[dict],
    costs: Optional[CostParams] = None,
) -> SimResult:
    """Cash-and-carry puro: spot + short 1:1 (sem LP, sem IL).

    Ganha funding no notional; preço neutro por construção. Assunções:
    30% do capital em margem, sem modelagem de liquidação (gestão ativa /
    portfolio margin) — carry é neutro, margem só quebra com negligência.
    """
    if not series or len(series) < 2:
        raise ValueError("série precisa de >= 2 dias")
    c = costs or CostParams()
    spot_frac = 0.70
    P = series[0]["close"]
    entry_swap = capital * spot_frac * (c.pool_fee_pct + c.slippage_pct) / 100.0
    gas_usd = 2 * c.gas_per_tx_usd
    qty = (capital * spot_frac - entry_swap - gas_usd) / P
    margin = capital * (1 - spot_frac)
    perp_fees = qty * P * c.perp_fee_pct / 100.0
    margin -= perp_fees

    funding_net = 0.0
    curve = []
    for day in series:
        P_prev, P = P, day["close"]
        margin += qty * (P_prev - P)
        fnd = qty * P * day["funding"]
        funding_net += fnd
        margin += fnd
        curve.append({"date": day["date"], "equity": qty * P + margin, "price": P})

    final = curve[-1]["equity"]
    pnl = final - capital
    days = len(series)
    return SimResult(
        final_usd=round(final, 2), net_pnl_usd=round(pnl, 2),
        net_return_pct=round(pnl / capital * 100, 2),
        annualized_pct=round(_annualize(pnl, capital, days), 2),
        days=days,
        lp_fees_usd=0.0, funding_usd=round(funding_net, 2),
        il_gamma_usd=0.0, perp_fees_usd=round(perp_fees, 2),
        rebalance_costs_usd=0.0, gas_usd=round(gas_usd, 2),
        entry_costs_usd=round(entry_swap, 2),
        n_rebalances=0, n_hedge_adjusts=0, n_skipped_min_order=0,
        n_margin_topups=0, min_margin_ratio_pct=None, liquidated=False,
        equity_curve=curve,
    )


BREAKEVEN_CAPITALS = (50, 100, 250, 500, 1000, 2500, 5000)


def breakeven_curve(
    range_width: float, series: list[dict], costs: Optional[CostParams],
    hedge_ratio: float, fee_haircut: float = 1.0,
    capitals: tuple = BREAKEVEN_CAPITALS,
    model: str = "univ3", model_params: Optional[dict] = None,
) -> dict:
    """Retorno líquido × capital com o MESMO config — mostra onde os custos
    fixos/granularidade comem o retorno, e se existe capital com retorno > 0."""
    points = []
    for cap in capitals:
        r = run_lp_hedge(cap, range_width, series, costs, hedge_ratio, fee_haircut,
                         model=model, model_params=model_params)
        points.append({"capital": cap, "net_return_pct": r.net_return_pct,
                       "annualized_pct": r.annualized_pct})
    positive = [p for p in points if p["annualized_pct"] > 0]
    breakeven_capital = min((p["capital"] for p in positive), default=None)
    if breakeven_capital is None:
        note = ("Nenhum capital testado fica positivo com este config neste "
                "período — o problema não é escala, é o config/regime.")
    else:
        big = points[-1]["annualized_pct"]
        small = points[0]["annualized_pct"]
        note = (f"Positivo a partir de ~${breakeven_capital}. Penalidade de "
                f"escala ({points[0]['capital']}→{points[-1]['capital']}): "
                f"{big - small:.1f} p.p. (granularidade do hedge + gas).")
    return {"points": points, "breakeven_capital": breakeven_capital, "note": note}
