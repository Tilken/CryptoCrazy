"""
Infra da busca larga (Semana 2): backtester, contabilidade de n_trials, famílias.

Cobre principalmente as armadilhas que esta sessão já viu de perto:
  * look-ahead (o deslocamento de 1 barra tem que estar em um lugar só);
  * contagem de trades inflada por sizing contínuo;
  * n_trials que não chega ao DSR e deixa a barra no chão.
"""
import numpy as np
import pytest

from backend.search.backtest import (
    apply_rebalance_band,
    pct_change,
    run_backtest,
)
from backend.search.families.base import finalize, vol_target_scale
from backend.search.families.directional import DIRECTIONAL_FAMILIES
from backend.search.stats import (
    TrialCounter,
    deflated_sharpe,
    expected_max_sharpe_h0,
    min_sharpe_to_pass,
)


# ─── backtester ───────────────────────────────────────────────────────────
def test_flat_position_yields_zero_return():
    pct = np.random.default_rng(1).normal(0, 0.01, 500)
    r = run_backtest(pct, np.zeros(500), bar_minutes=240)
    assert r.total_return_pct == pytest.approx(0.0, abs=1e-9)
    assert r.n_trades == 0
    assert r.exposure == 0.0


def test_long_only_matches_buy_and_hold_before_costs():
    pct = np.zeros(100)
    pct[1:] = 0.01  # +1% por barra
    r = run_backtest(pct, np.ones(100), bar_minutes=240,
                     fee_per_side=0.0, slippage_per_side=0.0, funding_8h=0.0)
    esperado = (1.01 ** 99 - 1) * 100
    assert r.total_return_pct == pytest.approx(esperado, rel=1e-6)


def test_short_profits_when_price_falls():
    pct = np.zeros(100)
    pct[1:] = -0.01
    r = run_backtest(pct, -np.ones(100), bar_minutes=240,
                     fee_per_side=0.0, slippage_per_side=0.0, funding_8h=0.0)
    assert r.total_return_pct > 0


def test_costs_charged_on_position_change_only():
    pct = np.zeros(200)
    pos = np.zeros(200)
    pos[50:150] = 1.0  # uma entrada e uma saida
    r = run_backtest(pct, pos, bar_minutes=240, fee_per_side=0.001,
                     slippage_per_side=0.0, funding_8h=0.0, rebalance_band=0.0)
    # 2 mudancas de posicao x 0,1% = ~0,2%
    assert r.cost_drag_pct == pytest.approx(0.2, rel=1e-6)


def test_flip_costs_double_a_single_entry():
    pct = np.zeros(300)
    a = np.zeros(300); a[100:] = 1.0                  # 1 mudanca de tamanho 1
    b = np.zeros(300); b[:100] = 1.0; b[100:] = -1.0  # 1 mudanca de tamanho 2
    ra = run_backtest(pct, a, bar_minutes=240, fee_per_side=0.001,
                      slippage_per_side=0.0, funding_8h=0.0, rebalance_band=0.0)
    rb = run_backtest(pct, b, bar_minutes=240, fee_per_side=0.001,
                      slippage_per_side=0.0, funding_8h=0.0, rebalance_band=0.0)
    # b tem a entrada inicial (1) + a inversao (2) = 3 unidades vs 1 em a
    assert rb.cost_drag_pct == pytest.approx(3 * ra.cost_drag_pct, rel=1e-6)


def test_long_pays_funding_short_receives():
    pct = np.zeros(500)
    rl = run_backtest(pct, np.ones(500), bar_minutes=480, fee_per_side=0.0,
                      slippage_per_side=0.0, funding_8h=0.0001, rebalance_band=0.0)
    rs = run_backtest(pct, -np.ones(500), bar_minutes=480, fee_per_side=0.0,
                      slippage_per_side=0.0, funding_8h=0.0001, rebalance_band=0.0)
    assert rl.funding_pct > 0 and rl.total_return_pct < 0   # long paga
    assert rs.funding_pct < 0 and rs.total_return_pct > 0   # short recebe


def test_trade_count_groups_by_side_not_by_size():
    """
    Bug real: o sizing continuo mudava o valor da posicao a cada barra e cada
    mudanca contava como trade novo — ma_cross aparecia com 4.418 trades em
    5.705 barras.
    """
    pct = np.zeros(300)
    pos = np.zeros(300)
    pos[100:200] = np.linspace(0.2, 1.0, 100)  # mesmo lado, tamanho variando
    r = run_backtest(pct, pos, bar_minutes=240, rebalance_band=0.0)
    assert r.n_trades == 1


def test_rebalance_band_suppresses_micro_churn():
    pos = 0.5 + 0.01 * np.sin(np.arange(500))  # oscilacao pequena em torno de 0,5
    out = apply_rebalance_band(pos, band=0.10, grid=0.05)
    assert len(np.unique(out)) <= 3


def test_pct_change_starts_at_zero():
    c = np.array([100.0, 110.0, 99.0])
    p = pct_change(c)
    assert p[0] == 0.0
    assert p[1] == pytest.approx(0.10)
    assert p[2] == pytest.approx(-0.10)


# ─── ausência de look-ahead ───────────────────────────────────────────────
def test_finalize_shifts_signal_by_one_bar():
    raw = np.array([1.0, 1.0, -1.0, 0.0])
    out = finalize(raw, 4)
    assert out[0] == 0.0          # nada pode ser decidido antes da 1a barra
    assert out[1] == 1.0          # decisao da barra 0 vale na barra 1
    assert out[3] == -1.0


def test_perfect_foresight_is_impossible_through_finalize():
    """
    Um sinal que 'sabe' o retorno da propria barra nao deve lucrar depois do
    deslocamento — e a checagem de que o viés não entra pelo framework.
    """
    rng = np.random.default_rng(7)
    pct = rng.normal(0, 0.01, 2000)
    cheat = np.sign(pct)                       # olha o futuro
    honest = finalize(cheat, pct.size)         # deslocado
    r_cheat = run_backtest(pct, cheat, bar_minutes=240, fee_per_side=0.0,
                           slippage_per_side=0.0, funding_8h=0.0, rebalance_band=0.0)
    r_honest = run_backtest(pct, honest, bar_minutes=240, fee_per_side=0.0,
                            slippage_per_side=0.0, funding_8h=0.0, rebalance_band=0.0)
    assert r_cheat.sharpe > 10          # o trapaceiro e absurdo
    assert abs(r_honest.sharpe) < 2.0   # o honesto volta para o ruido


def test_all_families_use_finalize():
    import inspect

    from backend.search.families import directional

    src = inspect.getsource(directional)
    for fam in DIRECTIONAL_FAMILIES:
        assert f"def {fam.signal_fn.__name__}" in src
    # toda funcao de sinal termina devolvendo finalize(...)
    assert src.count("return finalize(") == len(DIRECTIONAL_FAMILIES)


# ─── n_trials e a barra que sobe ──────────────────────────────────────────
def test_envelope_grows_with_n_trials():
    a = expected_max_sharpe_h0(100, 1000)
    b = expected_max_sharpe_h0(10_000, 1000)
    c = expected_max_sharpe_h0(1_000_000, 1000)
    assert a < b < c


def test_bar_to_pass_rises_with_search_size():
    """O requisito central: testar mais hipoteses TEM que subir a barra."""
    small = min_sharpe_to_pass(1000, 100, 2190)
    big = min_sharpe_to_pass(1000, 100_000, 2190)
    assert big > small * 1.3


def test_dsr_falls_as_search_grows_for_same_sharpe():
    sr = 0.10  # sharpe por observacao
    d1 = deflated_sharpe(sr, 2000, 1)
    d2 = deflated_sharpe(sr, 2000, 50_000)
    assert d1 > d2
    assert d2 < 0.5


def test_trial_counter_totals_and_merges():
    a = TrialCounter(); a.add(100, family="breakout", symbol="BTCUSDT")
    b = TrialCounter(); b.add(250, family="momentum", symbol="ETHUSDT")
    b.add(50, family="breakout", symbol="ETHUSDT")
    a.merge(b)
    assert a.total == 400
    assert a.by_family["breakout"] == 150
    assert a.by_symbol["ETHUSDT"] == 300


def test_envelope_report_has_the_three_numbers():
    tc = TrialCounter(); tc.add(25_000, family="x", symbol="y")
    env = tc.envelope(n_obs=2000, bars_per_year=2190)
    assert env["n_trials_total"] == 25_000
    assert env["e_max_sharpe_annualized_h0"] > 0
    assert env["min_sharpe_ann_to_pass_dsr95"] > env["e_max_sharpe_annualized_h0"]


# ─── famílias ─────────────────────────────────────────────────────────────
def test_families_are_structurally_distinct():
    names = {f.name for f in DIRECTIONAL_FAMILIES}
    assert {"breakout", "momentum", "meanrev_z", "ma_cross"} <= names


def test_breakout_and_meanrev_disagree_on_same_data():
    """
    Se as familias concordassem, o portfolio nao diversificaria nada — foi o
    diagnostico da leva v2 (6 dos 15 pesos com consenso unanime).
    """
    import pandas as pd

    from backend.search.features import compute_features

    rng = np.random.default_rng(3)
    n = 1500
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    df = pd.DataFrame({
        "timestamp": np.arange(n) * 240 * 60_000,
        "open": close, "high": close * 1.002, "low": close * 0.998,
        "close": close, "volume": np.ones(n),
    })
    feats = compute_features(df)

    from backend.search.families.directional import BREAKOUT, MEANREV_Z

    pb = BREAKOUT.signal_fn(feats, {**BREAKOUT.configs()[0], "_bar_minutes": 240.0})
    pm = MEANREV_Z.signal_fn(feats, {**MEANREV_Z.configs()[0], "_bar_minutes": 240.0})
    both = (np.abs(pb) > 0) & (np.abs(pm) > 0)
    if both.sum() >= 20:
        corr = np.corrcoef(np.sign(pb[both]), np.sign(pm[both]))[0, 1]
        assert corr < 0.9, f"familias quase identicas (corr={corr:.2f})"


def test_config_enumeration_is_deterministic():
    for fam in DIRECTIONAL_FAMILIES:
        assert fam.configs() == fam.configs()
        assert len(fam.configs()) == fam.n_configs()
