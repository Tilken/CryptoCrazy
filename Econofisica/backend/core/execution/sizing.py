"""
Sizing e alavancagem — fonte ÚNICA para backtest e execução.

Fase 0 (2026-09-28). O backtest (`evolution/fitness.py`) e o `PaperExecutor`
tinham contabilidades incompatíveis, e por isso todo Sortino/max_drawdown/DSR
da leva v2 foi medido sobre uma estratégia que NÃO é a que executa:

  backtest : usdt = min(position_size_USDT * eff_lev * risk_mult, cap)
             cap -= usdt              <- debita o NOTIONAL INTEIRO
             => margem == notional, exposição limitada a 1,0x o capital,
                e `genome.position_size_pct` era IGNORADO (usava 100 USDT fixo).

  paper    : notional = capital * lev * (pos_pct/100)
             margin   = notional / lev   <- debita só a MARGEM
             => exposição até lev * pos_pct, SEM teto.

Medido nos 5 trades reais de 2026-05-27: notional/capital de 0,87x a 11,05x,
contra o teto de 1,0x do backtest. O ETH_r3 perdeu 17,9% do capital em duas
operações que o backtest jamais teria simulado.

A semântica correta é a de MARGEM (é como perp funciona de fato). Este módulo
implementa isso uma vez; ambos os lados chamam daqui. O teste de paridade em
backend/tests/test_backtest_paper_parity.py falha se divergirem.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# Teto duro de alavancagem efetiva (TIER 2 roadmap). Vale para os dois lados.
MAX_EFFECTIVE_LEVERAGE = 10.0


@dataclass(frozen=True)
class PositionSizing:
    notional: float   # exposição total em USDT
    margin: float     # capital bloqueado = notional / leverage
    leverage: float   # alavancagem efetiva aplicada
    quantity: float   # notional / preço de execução
    rejected: bool = False
    reject_reason: Optional[str] = None


def effective_leverage(
    p_win: float,
    max_leverage: float,
    confidence_floor: float,
    cap: float = MAX_EFFECTIVE_LEVERAGE,
) -> float:
    """
    eff_lev = 1 + (max_lev - 1) * clamp((p_win - floor) / (1 - floor), 0, 1)

    Com `confidence_floor` nos bounds v2 (0,85-0,95), eff_lev fica ~1,0 na
    quase totalidade dos sinais — é por isso que o notional real dos genomas
    v2 é pequeno mesmo com max_leverage evoluído em 14-18x.
    """
    if max_leverage <= 1.01:
        return 1.0
    max_allowed = min(float(max_leverage), cap)
    p_excess = max(0.0, float(p_win) - float(confidence_floor))
    p_range = max(0.01, 1.0 - float(confidence_floor))
    ratio = min(1.0, p_excess / p_range)
    lev = 1.0 + (max_allowed - 1.0) * ratio
    return float(min(max(lev, 1.0), cap))


def size_position(
    capital: float,
    position_size_pct: float,
    leverage: float,
    execution_price: float,
    risk_mult: float = 1.0,
    lev_cap: float = MAX_EFFECTIVE_LEVERAGE,
) -> PositionSizing:
    """
    Semântica de margem, idêntica nos dois lados.

        lev      = clamp(leverage, 1, lev_cap)
        margin   = capital * (position_size_pct/100) * risk_mult
        notional = margin * lev
        quantity = notional / execution_price

    `risk_mult` (skew/VPIN/illiquidez) escala a MARGEM, não o notional — reduzir
    risco tem que reduzir o capital exposto, não só a alavancagem.

    Rejeita quando a margem excede o capital livre ou o notional é irrisório.
    """
    lev = float(min(max(float(leverage), 1.0), lev_cap))
    pct = max(0.0, float(position_size_pct)) / 100.0
    margin = float(capital) * pct * max(0.0, float(risk_mult))
    notional = margin * lev

    if execution_price <= 0:
        return PositionSizing(0.0, 0.0, lev, 0.0, True, "preco de execucao invalido")
    if notional <= 1.0:
        return PositionSizing(0.0, 0.0, lev, 0.0, True, "notional <= 1 USDT")
    if margin > float(capital) + 1e-9:
        return PositionSizing(
            0.0, 0.0, lev, 0.0, True,
            f"margem {margin:.2f} > capital livre {float(capital):.2f}",
        )

    return PositionSizing(
        notional=notional,
        margin=margin,
        leverage=lev,
        quantity=notional / float(execution_price),
    )


def equity(free_capital: float, margin: float, unrealized_pnl: float) -> float:
    """Equity = capital livre + margem bloqueada + P&L não realizado."""
    return float(free_capital) + float(margin) + float(unrealized_pnl)


def is_liquidated(free_capital: float, margin: float, unrealized_pnl: float) -> bool:
    """Liquidação forçada quando o equity zera. Idêntico nos dois lados."""
    return equity(free_capital, margin, unrealized_pnl) <= 0.0
