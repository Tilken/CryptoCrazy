"""
Módulo de carry / funding arb (Semana 2, req. 7).

O backtest do carry é estruturalmente diferente do direcional: fluxo de caixa,
não previsão de preço. Estes testes fixam a semântica do sinal (quem paga quem)
e a ausência de look-ahead na série de funding — que é a armadilha específica
aqui, porque o funding de um período só é conhecido no FIM dele.
"""
import numpy as np
import pytest

from backend.search.carry import (
    DEFAULT_ROUND_TRIP_COST,
    PERIODS_PER_YEAR,
    carry_configs,
    carry_positions,
    run_carry_backtest,
)


def _p(**kw):
    base = {"lookback": 1, "threshold": 0.0, "allow_reverse": False, "persist": False}
    base.update(kw)
    return base


# ─── semântica: quem recebe o funding ─────────────────────────────────────
def test_short_perp_receives_positive_funding():
    """pos=+1 e short perp / long spot: RECEBE quando o funding e positivo."""
    rate = np.full(500, 0.0001)
    r = run_carry_backtest(rate, np.ones(500), round_trip_cost=0.0)
    assert r.gross_funding_pct > 0
    assert r.net_return_pct > 0


def test_long_perp_pays_positive_funding():
    rate = np.full(500, 0.0001)
    r = run_carry_backtest(rate, -np.ones(500), round_trip_cost=0.0)
    assert r.gross_funding_pct < 0
    assert r.net_return_pct < 0


def test_reverse_carry_profits_from_negative_funding():
    rate = np.full(500, -0.0001)
    r = run_carry_backtest(rate, -np.ones(500), round_trip_cost=0.0)
    assert r.net_return_pct > 0


def test_flat_earns_nothing():
    rate = np.full(500, 0.0001)
    r = run_carry_backtest(rate, np.zeros(500), round_trip_cost=0.01)
    assert r.net_return_pct == pytest.approx(0.0, abs=1e-12)
    assert r.n_changes == 0
    assert r.exposure == 0.0


# ─── custos ───────────────────────────────────────────────────────────────
def test_cost_charged_per_position_change():
    rate = np.zeros(300)
    pos = np.zeros(300)
    pos[100:200] = 1.0  # entra e sai
    r = run_carry_backtest(rate, pos, round_trip_cost=0.004)
    assert r.n_changes == 2
    assert r.cost_pct == pytest.approx(2 * 0.002 * 100, rel=1e-6)


def test_churn_destroys_the_carry_edge():
    """
    Alternar a estrutura a cada periodo torra o funding em custo — o carry
    depende de FICAR montado.
    """
    rate = np.full(600, 0.0001)          # ~11%/ano bruto
    hold = np.ones(600)
    churn = np.tile([1.0, 0.0], 300)
    r_hold = run_carry_backtest(rate, hold, round_trip_cost=DEFAULT_ROUND_TRIP_COST)
    r_churn = run_carry_backtest(rate, churn, round_trip_cost=DEFAULT_ROUND_TRIP_COST)
    assert r_hold.net_return_pct > 0
    assert r_churn.net_return_pct < r_hold.net_return_pct
    assert r_churn.net_return_pct < 0


# ─── ausência de look-ahead ───────────────────────────────────────────────
def test_signal_never_uses_current_period_funding():
    """
    O funding de um periodo so e conhecido no fim dele. Um sinal que reagisse ao
    proprio periodo seria look-ahead puro.

    Construcao: funding zero em tudo menos um pico isolado. Se o sinal olhasse o
    periodo corrente, abriria exatamente NO pico e capturaria.
    """
    rate = np.zeros(200)
    rate[100] = 0.01  # pico de 1%
    pos = carry_positions(rate, _p(lookback=1, threshold=0.001))
    assert pos[100] == 0.0, "o sinal abriu no periodo do pico — look-ahead"
    assert pos[101] != 0.0, "o sinal deveria reagir no periodo seguinte"


def test_lookback_mean_is_lagged():
    rate = np.concatenate([np.zeros(50), np.full(50, 0.0002)])
    pos = carry_positions(rate, _p(lookback=3, threshold=0.0001))
    # nao pode estar posicionado antes de a media defasada subir acima do limiar
    assert pos[50] == 0.0
    assert pos[:50].sum() == 0.0


# ─── espaço de parâmetros ─────────────────────────────────────────────────
def test_threshold_reduces_exposure():
    rng = np.random.default_rng(5)
    rate = rng.normal(0.00005, 0.0002, 2000)
    lo = carry_positions(rate, _p(lookback=9, threshold=0.0))
    hi = carry_positions(rate, _p(lookback=9, threshold=0.0002))
    assert np.mean(np.abs(hi) > 0) < np.mean(np.abs(lo) > 0)


def test_allow_reverse_opens_short_side():
    rate = np.full(300, -0.0002)
    sem = carry_positions(rate, _p(lookback=3, threshold=0.0001, allow_reverse=False))
    com = carry_positions(rate, _p(lookback=3, threshold=0.0001, allow_reverse=True))
    assert np.all(sem == 0.0)
    assert (com < 0).any()


def test_configs_are_deterministic_and_complete():
    a, b = carry_configs(), carry_configs()
    assert a == b
    assert len(a) == 5 * 4 * 2 * 2  # lookback x threshold x reverse x persist


def test_periods_per_year_matches_8h_funding():
    assert PERIODS_PER_YEAR == pytest.approx(1095.0, rel=1e-3)


# ─── métricas ─────────────────────────────────────────────────────────────
def test_apr_scales_with_holding_period():
    rate = np.full(int(PERIODS_PER_YEAR), 0.0001)  # exatamente 1 ano
    r = run_carry_backtest(rate, np.ones(rate.size), round_trip_cost=0.0)
    # ~0,01% x 1095 periodos ~ 11,6% composto
    assert 10.0 < r.net_apr_pct < 13.0


def test_drawdown_zero_when_funding_never_negative():
    rate = np.full(400, 0.0001)
    r = run_carry_backtest(rate, np.ones(400), round_trip_cost=0.0)
    assert r.max_drawdown_pct == pytest.approx(0.0, abs=1e-9)
