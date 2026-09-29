"""
Paridade backtest <-> PaperExecutor (Fase 0, 2026-09-28).

Antes da Fase 0 as duas contabilidades de alavancagem eram incompatíveis:

  backtest : usdt = min(position_size_USDT * eff_lev * risk_mult, cap); cap -= usdt
             -> margem == notional, exposição limitada a 1,0x o capital,
                genome.position_size_pct IGNORADO.
  paper    : notional = capital * lev * pos_pct/100; margin = notional/lev
             -> exposição até lev * pos_pct, sem teto.

Nos 5 trades reais de 2026-05-27 o notional/capital foi de 0,87x a 11,05x,
contra o teto de 1,0x do backtest. Logo todo Sortino/max_dd/DSR da leva v2 foi
medido sobre uma estratégia diferente da que executava.

Estes testes falham se as duas voltarem a divergir.
"""
import math

import pytest

from backend.core.execution.paper_executor import PaperExecutor
from backend.core.execution.sizing import (
    MAX_EFFECTIVE_LEVERAGE,
    effective_leverage,
    equity,
    is_liquidated,
    size_position,
)


# ─── size_position: a fórmula compartilhada ────────────────────────────────
def test_margin_is_pct_of_capital_and_notional_is_levered():
    s = size_position(capital=10_000, position_size_pct=15.0, leverage=4.0,
                      execution_price=100.0)
    assert not s.rejected
    assert s.margin == pytest.approx(1_500.0)          # 15% do capital
    assert s.notional == pytest.approx(6_000.0)        # margem x 4
    assert s.quantity == pytest.approx(60.0)           # notional / preço
    assert s.leverage == pytest.approx(4.0)


def test_leverage_is_hard_capped():
    s = size_position(10_000, 10.0, leverage=99.0, execution_price=100.0)
    assert s.leverage == pytest.approx(MAX_EFFECTIVE_LEVERAGE)
    assert s.notional == pytest.approx(1_000.0 * MAX_EFFECTIVE_LEVERAGE)


def test_risk_mult_reduces_margin_not_only_leverage():
    """Reduzir risco tem que reduzir o CAPITAL exposto, não só a alavancagem."""
    full = size_position(10_000, 20.0, 5.0, 100.0, risk_mult=1.0)
    half = size_position(10_000, 20.0, 5.0, 100.0, risk_mult=0.5)
    assert half.margin == pytest.approx(full.margin / 2)
    assert half.notional == pytest.approx(full.notional / 2)
    assert half.leverage == pytest.approx(full.leverage)


def test_rejects_when_margin_exceeds_free_capital():
    s = size_position(capital=100.0, position_size_pct=150.0, leverage=2.0,
                      execution_price=10.0)
    assert s.rejected and "margem" in (s.reject_reason or "")


def test_rejects_dust_notional():
    s = size_position(capital=10.0, position_size_pct=1.0, leverage=1.0,
                      execution_price=100.0)
    assert s.rejected


# ─── effective_leverage ───────────────────────────────────────────────────
def test_effective_leverage_is_one_below_confidence_floor():
    assert effective_leverage(p_win=0.60, max_leverage=15.0,
                              confidence_floor=0.90) == pytest.approx(1.0)


def test_effective_leverage_saturates_at_p_win_one():
    lev = effective_leverage(p_win=1.0, max_leverage=8.0, confidence_floor=0.90)
    assert lev == pytest.approx(8.0)


def test_high_confidence_floor_keeps_leverage_near_one():
    """
    Os bounds v2 (floor 0.85-0.95) fazem eff_lev ~1 na quase totalidade dos
    sinais — é por isso que o notional real dos genomas v2 é pequeno mesmo com
    max_leverage evoluído em 14-18x.
    """
    lev = effective_leverage(p_win=0.88, max_leverage=18.0, confidence_floor=0.947)
    assert lev == pytest.approx(1.0)


def test_no_leverage_when_max_is_one():
    assert effective_leverage(0.99, 1.0, 0.5) == pytest.approx(1.0)


# ─── equity / liquidação ──────────────────────────────────────────────────
def test_equity_sums_free_margin_and_unrealized():
    assert equity(8_000, 2_000, -500) == pytest.approx(9_500)


def test_liquidation_when_equity_hits_zero():
    assert is_liquidated(0.0, 1_000, -1_000)
    assert not is_liquidated(0.0, 1_000, -999)


# ─── PARIDADE: PaperExecutor usa a mesma fórmula ──────────────────────────
@pytest.mark.parametrize(
    "capital,pos_pct,lev",
    [(10_000, 10.0, 1.0), (10_000, 15.0, 4.0), (12_500, 14.98, 2.23),
     (8_725.31, 10.4, 6.6), (1_000, 20.0, 10.0)],
)
def test_paper_executor_matches_size_position(capital, pos_pct, lev):
    px = PaperExecutor(initial_capital=capital)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    price = 100.0
    expected = size_position(capital, pos_pct, lev, price)

    px.open_position("long", price, position_size=pos_pct,
                     position_size_type="percent", leverage=lev)
    assert px.position is not None, "paper executor recusou um sizing que size_position aceita"

    assert px.position.quantity == pytest.approx(expected.quantity, rel=1e-9)
    assert px.position.usdt_in == pytest.approx(expected.margin, rel=1e-9)
    # capital livre pós-abertura = capital - margem
    assert px.capital == pytest.approx(capital - expected.margin, rel=1e-9)
    # notional implícito
    assert px.position.quantity * price == pytest.approx(expected.notional, rel=1e-9)


@pytest.mark.parametrize("lev", [1.0, 2.0, 5.0, 10.0])
def test_paper_pnl_scales_with_leverage_on_equity(lev):
    """
    Move o preço 1% e confere que o P&L sobre o EQUITY escala com a alavancagem.
    Este é o comportamento que o backtest NÃO tinha (teto de 1,0x) e que fez o
    ETH_r3 perder 17,9% do capital em duas operações.
    """
    capital, pct, price = 10_000.0, 10.0, 100.0
    px = PaperExecutor(initial_capital=capital)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    px.open_position("long", price, position_size=pct,
                     position_size_type="percent", leverage=lev)
    res = px.close_position(price * 1.01, reason="tp")
    assert res is not None
    got = (px.capital - capital) / capital
    # notional = capital * pct/100 * lev  ->  ganho = 1% do notional
    expected = 0.01 * (pct / 100.0) * lev
    assert got == pytest.approx(expected, rel=1e-6)


def test_backtest_kernel_uses_margin_semantics():
    """
    Assinatura do kernel Numba: recebe `pos_pct_frac` (fração do capital
    CORRENTE), não um valor fixo em USDT. Guarda contra regressão da
    contabilidade antiga.
    """
    import inspect

    from backend.evolution import fitness

    src = inspect.getsource(fitness)
    assert "pos_pct_frac" in src, "kernel voltou a receber position_size absoluto"
    assert "margin = cap * pos_pct_frac * risk_mult" in src, \
        "kernel nao esta calculando margem sobre o capital corrente"
    assert "cap += pos_margin + pnl" in src, \
        "kernel voltou a devolver o notional inteiro ao capital"
    assert "usdt_in" not in src, \
        "fitness.py voltou a usar usdt_in (notional debitado como margem)"


def test_backtest_uses_genome_position_size_pct():
    """O backtest ignorava genome.position_size_pct e usava 100 USDT fixo."""
    import inspect

    from backend.evolution import fitness

    src = inspect.getsource(fitness)
    assert src.count("position_size_pct") >= 2, \
        "fitness.py nao esta lendo genome.position_size_pct"
