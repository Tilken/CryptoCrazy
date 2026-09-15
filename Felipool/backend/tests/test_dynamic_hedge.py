"""Tests do hedge dinâmico — state machine, sinais e integração com o motor.

Valida o que o porte precisa garantir: convenção de sinal do hedge,
anti-whipsaw (cooldown + confiança), ausência de look-ahead, suporte a
posição long no motor, e que o schedule realmente muda a exposição.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))

from core.simulator.dynamic_hedge import (
    PARAM_VARIANTS, DynamicHedgeConfig, HedgeState, STATE_DELTA, build_hedge_schedule,
    classify_regime, detect_regime, schedule_summary, signal_ema_cross,
    signal_funding_trend, signal_hurst, signal_momentum, state_to_hedge_ratio,
)
from core.simulator.engine import CostParams, run_lp_hedge
from core.simulator.hurst import calculate_hurst, calculate_hurst_dfa, calculate_hurst_rs
from core.simulator.lab import (
    LabConfig, RangeSpec, dynamic_analysis, dynamic_variant_sweep, run_dynamic,
)


def _series(closes, fee_apr=20.0, funding=0.0001):
    return [{"date": f"d{i:04d}", "close": float(c), "fee_apr": fee_apr,
             "funding": funding} for i, c in enumerate(closes)]


def _gbm(n=400, p0=1000.0, mu=0.0, sigma=0.03, seed=7):
    rng = np.random.default_rng(seed)
    return list(p0 * np.exp(np.cumsum(rng.normal(mu, sigma, n))))


SPEC = RangeSpec("sym_10", "sym", 0.10, 0.10, "±10%")


# ───── 1. convenção de sinal (o erro mais caro possível) ─────

def test_state_to_hedge_ratio_sign_convention():
    """FULL_SHORT (delta −1 no original) = hedge_ratio +1 neste motor."""
    assert state_to_hedge_ratio(HedgeState.FULL_SHORT) == 1.0
    assert state_to_hedge_ratio(HedgeState.HALF_SHORT) == 0.5
    assert state_to_hedge_ratio(HedgeState.NO_HEDGE) == 0.0
    assert state_to_hedge_ratio(HedgeState.HALF_LONG) == -0.5
    assert state_to_hedge_ratio(HedgeState.FULL_LONG) == -1.0
    for st, delta in STATE_DELTA.items():
        assert state_to_hedge_ratio(st) == -delta


def test_full_short_schedule_equals_static_full_hedge():
    """Schedule constante em +1.0 reproduz o hedge estático de 100%."""
    s = _series(_gbm(200, seed=3))
    static = run_lp_hedge(1000, 0.10, s, CostParams(), 1.0)
    dyn = run_lp_hedge(1000, 0.10, s, CostParams(), 0.0,
                       hedge_schedule=[1.0] * len(s))
    assert dyn.final_usd == pytest.approx(static.final_usd, rel=1e-9)


def test_no_hedge_schedule_is_not_naked_because_margin_is_reserved():
    """Schedule em 0 ≠ LP nua: o dinâmico reserva margem (pode precisar dela)."""
    s = _series(_gbm(200, seed=4))
    naked = run_lp_hedge(1000, 0.10, s, CostParams(), 0.0)
    dyn = run_lp_hedge(1000, 0.10, s, CostParams(), 0.0,
                       hedge_schedule=[0.0] * len(s))
    assert dyn.lp_fees_usd < naked.lp_fees_usd          # menos capital na LP
    assert dyn.net_pnl_usd != pytest.approx(naked.net_pnl_usd)


def test_long_state_doubles_directional_exposure():
    """FULL_LONG ganha numa alta MAIS que a LP nua (perp long + LP)."""
    up = _series([1000 * 1.004 ** i for i in range(120)], fee_apr=0.0, funding=0.0)
    naked = run_lp_hedge(1000, 0.30, up, CostParams(), 0.0)
    long_all = run_lp_hedge(1000, 0.30, up, CostParams(), 0.0,
                            hedge_schedule=[-1.0] * len(up))
    assert long_all.net_pnl_usd > naked.net_pnl_usd
    assert long_all.hedge_price_pnl_usd > 0


def test_short_makes_money_when_price_falls():
    down = _series([1000 * 0.996 ** i for i in range(120)], fee_apr=0.0, funding=0.0)
    r = run_lp_hedge(1000, 0.30, down, CostParams(), 0.0,
                     hedge_schedule=[1.0] * len(down))
    assert r.hedge_price_pnl_usd > 0


def test_engine_rejects_bad_schedule():
    s = _series(_gbm(60, seed=5))
    with pytest.raises(ValueError):
        run_lp_hedge(1000, 0.10, s, CostParams(), 0.0, hedge_schedule=[1.0] * 10)
    with pytest.raises(ValueError):
        run_lp_hedge(1000, 0.10, s, CostParams(), 0.0,
                     hedge_schedule=[1.5] * len(s))


# ───── 2. classificação e sinais ─────

def test_classify_regime_thresholds_match_original():
    cfg = DynamicHedgeConfig()
    assert classify_regime(0.8, cfg) == HedgeState.FULL_LONG
    assert classify_regime(0.3, cfg) == HedgeState.HALF_LONG
    assert classify_regime(0.0, cfg) == HedgeState.NO_HEDGE
    assert classify_regime(-0.3, cfg) == HedgeState.HALF_SHORT
    assert classify_regime(-0.8, cfg) == HedgeState.FULL_SHORT


def test_ema_cross_bullish_and_bearish():
    cfg = DynamicHedgeConfig()
    up = np.array([100 * 1.01 ** i for i in range(120)])
    down = np.array([100 * 0.99 ** i for i in range(120)])
    assert signal_ema_cross(up, cfg) > 0.5
    assert signal_ema_cross(down, cfg) < -0.5


def test_ema_cross_insufficient_data_is_neutral():
    cfg = DynamicHedgeConfig()
    assert signal_ema_cross(np.array([100.0, 101.0]), cfg) == 0.0


def test_funding_signal_extreme_is_contrarian():
    """Funding muito alto = mercado superaquecido → sinal negativo."""
    assert signal_funding_trend(np.array([0.002] * 20)) < 0
    assert signal_funding_trend(np.array([0.0005] * 20)) > 0
    assert signal_funding_trend(np.array([-0.001] * 20)) < 0


def test_momentum_follows_direction():
    cfg = DynamicHedgeConfig()
    up = np.array([100 * 1.02 ** i for i in range(30)])
    down = np.array([100 * 0.98 ** i for i in range(30)])
    assert signal_momentum(up, cfg) > 0
    assert signal_momentum(down, cfg) < 0


def test_hurst_signal_trending_up_is_bullish():
    cfg = DynamicHedgeConfig()
    trend = np.array([100 * 1.008 ** i for i in range(120)])
    assert signal_hurst(trend, cfg) > 0


def test_hurst_math_recovers_known_series():
    """Passeio aleatório → H ≈ 0.5; tendência COM ruído → H > 0.5."""
    rng = np.random.default_rng(3)
    rw = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 500)))
    assert 0.35 < calculate_hurst(rw) < 0.65
    # O DFA remove tendência linear em cada janela por construção: o que ele
    # mede é PERSISTÊNCIA. Série com retornos autocorrelacionados → H > 0.5.
    eps = rng.normal(0, 0.01, 500)
    r = np.zeros(500)
    for i in range(1, 500):
        r[i] = 0.6 * r[i - 1] + eps[i]
    assert calculate_hurst(100 * np.exp(np.cumsum(r))) > 0.6
    assert 0.0 < calculate_hurst_rs(rw[:80]) < 1.0
    assert 0.0 < calculate_hurst_dfa(rw) < 1.0


def test_hurst_zero_variance_returns_neutral():
    """Série sem ruído nenhum não tem flutuação a medir → 0.5 (neutro)."""
    smooth = np.array([100 * 1.004 ** i for i in range(300)])
    assert calculate_hurst(smooth) == 0.5


def test_detect_regime_returns_all_four_signals():
    closes = np.array(_gbm(300, seed=11))
    fund = np.full(300, 0.0001)
    state, score, conf, sigs = detect_regime(closes, fund, DynamicHedgeConfig())
    assert set(sigs) == {"ema_cross", "funding_trend", "momentum", "hurst"}
    assert -1.0 <= score <= 1.0
    assert 0.0 <= conf <= 1.0
    assert isinstance(state, HedgeState)


def test_bull_market_leans_long_bear_leans_short():
    cfg = DynamicHedgeConfig()
    bull = np.array([100 * 1.01 ** i for i in range(200)])
    bear = np.array([100 * 0.99 ** i for i in range(200)])
    fund = np.full(200, 0.0002)
    _, score_bull, _, _ = detect_regime(bull, fund, cfg)
    _, score_bear, _, _ = detect_regime(bear, fund, cfg)
    assert score_bull > 0 > score_bear


# ───── 3. anti-whipsaw ─────

def test_cooldown_blocks_rapid_state_changes():
    """Com cooldown alto, o número de trocas cai."""
    s = _series(_gbm(400, sigma=0.05, seed=21))
    _, r_free = build_hedge_schedule(s, DynamicHedgeConfig(cooldown_cycles=0,
                                                           confidence_threshold=0.0))
    _, r_slow = build_hedge_schedule(s, DynamicHedgeConfig(cooldown_cycles=30,
                                                           confidence_threshold=0.0))
    assert sum(1 for x in r_slow if x.changed) < sum(1 for x in r_free if x.changed)
    assert any("cooldown" in x.reason for x in r_slow)


def test_confidence_threshold_blocks_low_conviction_changes():
    s = _series(_gbm(400, sigma=0.05, seed=22))
    _, r_low = build_hedge_schedule(s, DynamicHedgeConfig(confidence_threshold=0.0,
                                                          cooldown_cycles=0))
    _, r_high = build_hedge_schedule(s, DynamicHedgeConfig(confidence_threshold=0.99,
                                                           cooldown_cycles=0))
    assert sum(1 for x in r_high if x.changed) <= sum(1 for x in r_low if x.changed)
    assert any("confiança" in x.reason for x in r_high)


def test_check_interval_reduces_evaluations():
    s = _series(_gbm(300, seed=23))
    _, weekly = build_hedge_schedule(s, DynamicHedgeConfig(check_interval_days=7))
    n_evaluated = sum(1 for x in weekly if x.reason != "sem reavaliação neste dia")
    assert n_evaluated == pytest.approx(len(s) / 7, rel=0.2)


# ───── 4. sem look-ahead ─────

def test_schedule_has_no_lookahead():
    """Mudar o FUTURO não pode alterar decisões passadas."""
    base = _gbm(300, seed=31)
    s1 = _series(base)
    altered = list(base)
    altered[200:] = [x * 3 for x in altered[200:]]   # futuro radicalmente diferente
    s2 = _series(altered)
    sch1, _ = build_hedge_schedule(s1)
    sch2, _ = build_hedge_schedule(s2)
    assert sch1[:200] == sch2[:200]


def test_warmup_days_are_excluded_from_result():
    """start_idx recua só o histórico dos sinais — o schedule tem o tamanho certo."""
    s = _series(_gbm(300, seed=32))
    sch, readings = build_hedge_schedule(s, start_idx=100)
    assert len(sch) == 200 == len(readings)
    assert readings[0].index == 100


def test_warmup_makes_signals_live_from_day_one():
    """Sem aquecimento os sinais do primeiro dia são cegos (EMA/Hurst sem
    histórico → score 0). Com aquecimento, já valem no dia 1."""
    s = _series(_gbm(400, seed=33))
    cfg = LabConfig(n_paths=20, horizon_days=60)
    r_cold, sch_cold, rd_cold = run_dynamic(s[200:], SPEC, cfg)
    r_warm, sch_warm, rd_warm = run_dynamic(s[200:], SPEC, cfg, warmup=s[:200])
    assert len(sch_cold) == len(sch_warm) == 200
    assert r_cold.days == r_warm.days
    # os sinais de PREÇO são os que dependem de histórico
    for sig in ("ema_cross", "momentum", "hurst"):
        assert rd_cold[0].signals[sig] == 0.0, f"{sig} deveria estar cego sem warmup"
    assert rd_warm[0].signals["ema_cross"] != 0.0
    assert rd_warm[0].signals["hurst"] != 0.0


# ───── 5. schedule realmente mexe a exposição ─────

def test_schedule_summary_counts_states():
    s = _series(_gbm(400, sigma=0.04, seed=41))
    sch, readings = build_hedge_schedule(s, DynamicHedgeConfig(confidence_threshold=0.0,
                                                               cooldown_cycles=0))
    summ = schedule_summary(sch, readings)
    assert summ["n_days"] == len(sch)
    assert summ["pct_days_short"] + summ["pct_days_long"] + summ["pct_days_flat"] \
        == pytest.approx(100.0, abs=0.2)
    assert sum(summ["dwell_pct"].values()) == pytest.approx(100.0, abs=0.2)


def test_state_machine_follows_regime_when_gates_are_open():
    """Com os portões desligados, alta→long e baixa→short: a leitura de
    regime funciona. (Com os portões do original ela quase nunca dispara —
    ver o teste seguinte.)"""
    rng = np.random.default_rng(42)
    up = list(1000 * np.exp(np.cumsum(rng.normal(0.010, 0.02, 150))))
    down = list(up[-1] * np.exp(np.cumsum(rng.normal(-0.010, 0.02, 150))))
    s = _series(up + down)
    open_cfg = DynamicHedgeConfig(confidence_threshold=0.0, cooldown_cycles=0)
    sch, readings = build_hedge_schedule(s, open_cfg, start_idx=60)
    assert len(set(sch)) > 1, "schedule constante = state machine inerte"
    mid = len(sch) // 2
    # trecho de alta tende a long (ratio < 0), trecho de baixa a short (> 0)
    assert float(np.mean(sch[:mid])) < float(np.mean(sch[mid:]))


def test_original_confidence_gate_makes_strategy_very_slow():
    """O threshold de 0.70 do original raramente é atingido: a estratégia
    troca de estado pouquíssimas vezes. Está documentado porque muda a
    interpretação — com 2-3 decisões não há amostra estatística."""
    rng = np.random.default_rng(43)
    s = _series(list(1000 * np.exp(np.cumsum(rng.normal(0.0, 0.03, 400)))))
    _, rd_default = build_hedge_schedule(s, DynamicHedgeConfig(), start_idx=60)
    _, rd_open = build_hedge_schedule(
        s, DynamicHedgeConfig(confidence_threshold=0.0, cooldown_cycles=0), start_idx=60)
    n_default = sum(1 for r in rd_default if r.changed)
    n_open = sum(1 for r in rd_open if r.changed)
    assert n_default < n_open / 3
    assert sum(1 for r in rd_default if "confiança" in r.reason) > 100


# ───── 6. integração no lab ─────

def test_dynamic_analysis_full_shape():
    s = _series(_gbm(420, seed=51), fee_apr=25.0, funding=0.0002)
    cfg = LabConfig(widths_pct=(10.0,), hedge_ratios=(0.0, 0.5, 1.0),
                    include_asym=False, n_paths=30, horizon_days=60,
                    dynamic_warmup_days=60)
    out = dynamic_analysis(s[120:], SPEC, cfg, warmup=s[:120])
    assert out["available"]
    for k in ("window", "schedule", "comparison", "bootstrap", "regimes",
              "variants", "dsr", "warnings"):
        assert k in out
    assert out["bootstrap"]["available"]
    assert out["regimes"]["available"]
    assert out["variants"]["n_variants"] == len(PARAM_VARIANTS)


def test_variant_sweep_reports_default_not_best():
    """A varredura de variantes existe para MEDIR overfit, não para escolher."""
    s = _series(_gbm(420, seed=52), fee_apr=25.0)
    cfg = LabConfig(n_paths=20, horizon_days=60)
    sweep = dynamic_variant_sweep(s[120:], SPEC, cfg, warmup=s[:120])
    default = [v for v in sweep["variants"] if v["is_default"]]
    assert len(default) == 1
    assert default[0]["variant"] == "porte_4h_para_diario"
    assert sweep["default_ann_pct"] == default[0]["annualized_pct"]
    assert sweep["spread_pp"] >= 0
    assert sweep["pbo_across_variants"]["pbo"] is not None


def test_dynamic_bootstrap_compares_on_same_paths():
    s = _series(_gbm(420, seed=53), fee_apr=25.0)
    cfg = LabConfig(n_paths=25, horizon_days=60, dynamic_warmup_days=60)
    out = dynamic_analysis(s[120:], SPEC, cfg, warmup=s[:120])
    b = out["bootstrap"]
    assert b["n_paths"] == 25
    assert set(b["static"]) == {"0%", "50%", "100%"}
    assert 0 <= b["beats_naked_pct"] <= 100
    assert 0 <= b["beats_full_pct"] <= 100
