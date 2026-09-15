"""Tests do Strategy Lab — matemática nova validada contra casos conhecidos.

Cobre: bounds assimétricos (v3 e DLMM), margem proporcional ao hedge,
Sharpe/drawdown, DSR, PBO (CSCV), classificação de regime, value area e
a integração do lab + endpoint.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))

from core.simulator.asym_range import (
    compute_asym_range, fractal_pivots, time_value_area, asym_grid,
)
from core.simulator.engine import (
    CostParams, concentration_factor, fee_concentration_multiplier,
    open_position, run_lp_hedge,
)
from core.simulator.lab import LabConfig, build_range_specs, run_lab, run_matrix
from core.simulator.metrics import (
    curve_returns, deflated_sharpe, max_drawdown_pct, pbo_cscv, sharpe, summarize_curve,
)
from core.simulator.regimes import segment_series
from core.uniswap_math import lp_value


# ───── séries sintéticas ─────

def _series(closes, fee_apr=20.0, funding=0.0001):
    return [{"date": f"d{i:04d}", "close": c, "fee_apr": fee_apr, "funding": funding}
            for i, c in enumerate(closes)]


def _gbm(n=400, p0=1000.0, mu=0.0, sigma=0.03, seed=7):
    rng = np.random.default_rng(seed)
    r = rng.normal(mu, sigma, n)
    return list(p0 * np.exp(np.cumsum(r)))


# ───── 1. bounds assimétricos ─────

def test_asymmetric_bounds_place_range_where_asked():
    """bounds=(0.05, 0.30) → [P·0.95, P·1.30] no modelo contínuo."""
    pos = open_position("univ3", None, 1000.0, 0.10, 1000.0, bounds=(0.05, 0.30))
    assert pos.lower == pytest.approx(950.0)
    assert pos.upper == pytest.approx(1300.0)


def test_asymmetric_bounds_dlmm_covers_requested_span():
    """DLMM discretiza em bins: o span coberto contém o range pedido."""
    pos = open_position("dlmm", {"bin_step_bps": 20}, 100.0, 0.10, 1000.0,
                        bounds=(0.05, 0.30))
    assert pos.p_min == pytest.approx(95.0)
    assert pos.p_max >= 130.0                  # ceil de bins nunca corta o topo
    assert pos.p_max <= 130.0 * (1 + 20 / 10_000)   # e não estoura mais que 1 bin


def test_symmetric_bounds_equal_legacy_width():
    """bounds=(w,w) reproduz exatamente o caminho simétrico antigo."""
    s = _series(_gbm(200, seed=3))
    a = run_lp_hedge(1000, 0.10, s, CostParams(), 0.5)
    b = run_lp_hedge(1000, 0.10, s, CostParams(), 0.5, bounds=(0.10, 0.10))
    assert a.final_usd == pytest.approx(b.final_usd)
    assert a.n_rebalances == b.n_rebalances


def test_asymmetric_up_range_survives_uptrend_longer():
    """Range esticado pra cima sai menos vezes numa alta que o simétrico
    de mesma largura total — teste de que os bounds realmente atuam."""
    up = _series([1000 * (1 + 0.003) ** i for i in range(300)], fee_apr=0.0, funding=0.0)
    sym = run_lp_hedge(1000, 0.125, up, CostParams(), 0.0, bounds=(0.125, 0.125))
    asym = run_lp_hedge(1000, 0.125, up, CostParams(), 0.0, bounds=(0.05, 0.20))
    assert asym.n_rebalances < sym.n_rebalances
    assert asym.days_in_range > sym.days_in_range


def test_asymmetric_value_matches_uniswap_formula():
    """Valor da posição assimétrica bate com lp_value direto (mesma L)."""
    pos = open_position("univ3", None, 2000.0, 0.10, 5000.0, bounds=(0.08, 0.25))
    for price in (1700.0, 1900.0, 2000.0, 2300.0, 2600.0):
        assert pos.value(price) == pytest.approx(
            lp_value(price, 1840.0, 2500.0, pos.L), rel=1e-12)


def test_open_position_rejects_bad_bounds():
    with pytest.raises(ValueError):
        open_position("univ3", None, 100.0, 0.1, 100.0, bounds=(0.0, 0.2))
    with pytest.raises(ValueError):
        open_position("univ3", None, 100.0, 0.1, 100.0, bounds=(0.2, 0.0))


# ───── 2. margem proporcional ao hedge ─────

def test_margin_scales_with_hedge_ratio():
    """Hedge de 20% reserva 20% da margem de um delta-neutro — sem isso o
    hedge parcial seria penalizado por capital ocioso que ele não usa."""
    flat = _series([1000.0] * 200, fee_apr=36.5, funding=0.0)
    c = CostParams(margin_frac=0.20)
    r_full = run_lp_hedge(1000, 0.10, flat, c, 1.0)
    r_part = run_lp_hedge(1000, 0.10, flat, c, 0.2)
    r_none = run_lp_hedge(1000, 0.10, flat, c, 0.0)
    # fees ∝ capital na LP: full=80%, parcial=96%, nua=100%
    assert r_part.lp_fees_usd > r_full.lp_fees_usd
    assert r_none.lp_fees_usd > r_part.lp_fees_usd
    assert r_part.lp_fees_usd / r_full.lp_fees_usd == pytest.approx(0.96 / 0.80, rel=0.02)


# ───── 2b. concentração de fees ─────

def test_concentration_factor_matches_v3_formula():
    """E = 2/(2 − √(1−d) − 1/√(1+u)) — conferido à mão em dois pontos."""
    assert concentration_factor(0.10, 0.10) == pytest.approx(
        2 / (2 - math.sqrt(0.90) - 1 / math.sqrt(1.10)), rel=1e-12)
    assert concentration_factor(0.10, 0.10) == pytest.approx(20.5, abs=0.3)
    assert concentration_factor(0.50, 0.50) == pytest.approx(4.2, abs=0.1)


def test_concentration_factor_is_monotone_in_width():
    """Range mais estreito = mais concentrado, sempre."""
    fs = [concentration_factor(w, w) for w in (0.025, 0.05, 0.10, 0.20, 0.50)]
    assert all(a > b for a, b in zip(fs, fs[1:]))


def test_full_range_limit_tends_to_one():
    """down→1, up→∞ é a posição full-range (V2): fator → 1."""
    assert concentration_factor(0.999, 1000.0) == pytest.approx(1.0, abs=0.05)


def test_fee_multiplier_is_one_at_reference():
    assert fee_concentration_multiplier(0.175, 0.175, 0.175) == pytest.approx(1.0)


def test_fee_multiplier_penalizes_wide_and_rewards_tight():
    assert fee_concentration_multiplier(0.50, 0.50, 0.175) < 1.0
    assert fee_concentration_multiplier(0.05, 0.05, 0.175) > 1.0


def test_concentration_changes_fees_in_engine():
    """Mesma série, ranges diferentes: com ajuste, o estreito ganha mais fee
    por dólar; sem ajuste, ganham a mesma taxa (o viés que o ajuste corrige)."""
    flat = _series([1000.0] * 200, fee_apr=50.0, funding=0.0)
    tight_adj = run_lp_hedge(1000, 0.05, flat, CostParams(), 0.0, concentration_ref=0.175)
    wide_adj = run_lp_hedge(1000, 0.50, flat, CostParams(), 0.0, concentration_ref=0.175)
    tight_raw = run_lp_hedge(1000, 0.05, flat, CostParams(), 0.0)
    wide_raw = run_lp_hedge(1000, 0.50, flat, CostParams(), 0.0)
    assert tight_adj.lp_fees_usd > wide_adj.lp_fees_usd * 2
    assert tight_raw.lp_fees_usd == pytest.approx(wide_raw.lp_fees_usd, rel=1e-6)
    assert tight_adj.fee_concentration_mult > 1.0 > wide_adj.fee_concentration_mult


def test_concentration_ref_none_is_legacy_behaviour():
    s = _series(_gbm(200, seed=41))
    a = run_lp_hedge(1000, 0.10, s, CostParams(), 0.5)
    b = run_lp_hedge(1000, 0.10, s, CostParams(), 0.5, concentration_ref=None)
    assert a.final_usd == pytest.approx(b.final_usd)


# ───── 2c. por que o ótimo cai nos extremos ─────

def test_pnl_is_near_linear_in_hedge_ratio():
    """O P&L do short é h × qty × Δpreço → o total é quase LINEAR em h.

    É por isso que o ótimo de RETORNO quase sempre cai num extremo (0% ou
    100%): uma função linear não tem máximo interior. Os desvios da linha
    vêm só de efeitos de 2ª ordem (margem, ordem mínima, re-range).
    """
    s = _series(_gbm(365, seed=77), fee_apr=30.0, funding=0.0001)
    c = CostParams()
    rs = [run_lp_hedge(10_000, 0.10, s, c, h / 10) for h in range(11)]
    pnl = [r.net_pnl_usd for r in rs]
    # interpolação linear entre os extremos
    lin = [pnl[0] + (pnl[-1] - pnl[0]) * i / 10 for i in range(11)]
    scale = max(abs(pnl[0]), abs(pnl[-1]), 1.0)
    max_dev = max(abs(a - b) for a, b in zip(pnl, lin)) / scale
    assert max_dev < 0.06, f"desvio da linearidade {max_dev:.1%} maior que o esperado"


def test_no_interior_optimum_on_monotone_window():
    """Numa janela de tendência definida, o melhor h é 0% ou 100% — nunca no meio."""
    down = _series([1000 * 0.997 ** i for i in range(200)], fee_apr=20.0, funding=0.0001)
    rets = [run_lp_hedge(10_000, 0.10, down, CostParams(), h / 10).annualized_pct
            for h in range(11)]
    assert rets.index(max(rets)) in (0, 10)


# ───── 3. métricas de risco ─────

def test_sharpe_matches_manual_formula():
    r = np.array([0.01, -0.005, 0.02, 0.0, -0.01, 0.015])
    expected = r.mean() / r.std(ddof=1) * math.sqrt(365)
    assert sharpe(r) == pytest.approx(expected)


def test_sharpe_zero_variance_is_zero():
    assert sharpe(np.array([0.01] * 10)) == 0.0


def test_max_drawdown_known_curve():
    """100 → 120 → 60 → 90: DD máximo = (120-60)/120 = 50%."""
    curve = [{"equity": v} for v in (100, 120, 60, 90)]
    assert max_drawdown_pct(curve) == pytest.approx(50.0)


def test_curve_returns_length_and_values():
    curve = [{"equity": 100.0}, {"equity": 110.0}, {"equity": 99.0}]
    r = curve_returns(curve)
    assert r.size == 2
    assert r[0] == pytest.approx(0.10)
    assert r[1] == pytest.approx(-0.10)


def test_summarize_curve_flat_is_zero_risk():
    s = summarize_curve([{"equity": 100.0} for _ in range(50)])
    assert s["sharpe"] == 0.0 and s["max_dd_pct"] == 0.0


# ───── 4. DSR ─────

def test_dsr_penalizes_more_trials():
    """Mesmo Sharpe, mais tentativas → DSR menor (correção de selection bias)."""
    d10 = deflated_sharpe(0.08, 365, 0.0, 0.0, 10, 0.04)["dsr"]
    d1000 = deflated_sharpe(0.08, 365, 0.0, 0.0, 1000, 0.04)["dsr"]
    assert d10 > d1000


def test_dsr_single_trial_is_plain_sharpe_pvalue():
    """1 trial → E[max]=0 → DSR = Φ(SR·√(n-1)/√(1+SR²/2)) do Sharpe puro."""
    sr, n = 0.10, 200
    out = deflated_sharpe(sr, n, 0.0, 0.0, 1, 0.0)
    from scipy.stats import norm
    expected = norm.cdf(sr / math.sqrt((1 + 0.5 * sr ** 2) / (n - 1)))
    assert out["dsr"] == pytest.approx(float(expected), rel=1e-9)
    assert out["expected_max_sharpe_daily"] == 0.0


def test_dsr_negative_sharpe_is_low():
    assert deflated_sharpe(-0.05, 365, 0.0, 0.0, 50, 0.03)["dsr"] < 0.05


def test_dsr_insufficient_sample_returns_none():
    assert deflated_sharpe(0.1, 4, 0.0, 0.0, 10, 0.02)["dsr"] is None


# ───── 5. PBO (CSCV) ─────

def _pbo_mean(builder, n_seeds=15):
    """PBO médio sobre várias amostras.

    Uma única amostra tem desvio grande (σ≈0.17 medido sob a hipótese nula,
    porque as 70 combinações CSCV são fortemente dependentes entre si), então
    a propriedade estatística só é testável na média.
    """
    return float(np.mean([pbo_cscv(builder(s), n_blocks=8)["pbo"] for s in range(n_seeds)]))


def test_pbo_pure_noise_is_near_half():
    """N configs de ruído iid: o vencedor IS é aleatório OOS → PBO ≈ 0.5."""
    def build(seed):
        return np.random.default_rng(seed).normal(0, 0.01, size=(480, 40))
    assert _pbo_mean(build) == pytest.approx(0.5, abs=0.1)
    assert pbo_cscv(build(11), n_blocks=8)["n_combinations"] == 70


def test_pbo_one_genuinely_better_config_is_low():
    """Um config com edge REAL e persistente → PBO baixo."""
    def build(seed):
        R = np.random.default_rng(seed).normal(0, 0.01, size=(480, 20))
        R[:, 5] += 0.004          # edge constante em toda a série
        return R
    assert _pbo_mean(build) < 0.15


def test_pbo_edge_only_in_first_half_is_higher_than_noise():
    """Edge que existe só na 1ª metade (o caso clássico de overfitting):
    quando essa metade é IS, o vencedor desaba OOS → PBO acima do ruído."""
    def noise(seed):
        return np.random.default_rng(seed).normal(0, 0.01, size=(480, 20))

    def overfit(seed):
        R = noise(seed)
        R[:240, 7] += 0.02
        R[240:, 7] -= 0.02
        return R
    assert _pbo_mean(overfit) > _pbo_mean(noise) + 0.1


def test_pbo_rejects_small_input():
    assert pbo_cscv(np.zeros((10, 3)))["pbo"] is None


# ───── 6. regimes ─────

def test_regime_classification_trend_vs_chop():
    bull = _series([1000 * 1.004 ** i for i in range(180)])
    segs = segment_series(bull, segment_days=90)
    assert segs and all(s["regime"] == "bull" for s in segs)

    rng = np.random.default_rng(5)
    chop = _series(list(1000 * np.exp(np.cumsum(rng.normal(0, 0.02, 180)))))
    segs_chop = segment_series(chop, segment_days=90)
    assert segs_chop and any(s["regime"] == "range" for s in segs_chop)


def test_regime_bear_is_negative_t_stat():
    bear = _series([1000 * 0.996 ** i for i in range(180)])
    segs = segment_series(bear, segment_days=90)
    assert all(s["regime"] == "bear" and s["drift_t_stat"] < -1 for s in segs)


def test_segments_are_non_overlapping_and_cover():
    s = _series(_gbm(360, seed=9))
    segs = segment_series(s, segment_days=90)
    assert len(segs) == 4
    assert sum(x["days"] for x in segs) == 360


# ───── 7. range assimétrico heurístico ─────

def test_value_area_finds_dense_zone():
    """80% dos dias em 100±2, cauda em 130 → VAH bem abaixo de 130."""
    closes = np.array([100.0 + (i % 5) * 0.5 for i in range(160)] + [130.0] * 40)
    val, poc, vah = time_value_area(closes)
    assert 99 <= val <= poc <= vah
    assert vah < 130.0


def test_fractal_pivots_find_local_extremes():
    closes = np.array([10, 11, 12, 13, 20, 13, 12, 11, 10, 9, 5, 9, 10, 11, 12, 13, 14],
                      dtype=float)
    sup, res = fractal_pivots(closes, k=3)
    assert 20.0 in res
    assert 5.0 in sup


def test_asym_range_respects_bounds_and_reports_sources():
    s = _series(_gbm(400, seed=21))
    ar = compute_asym_range(s)
    assert 0.02 <= ar.down <= 0.60 and 0.02 <= ar.up <= 0.60
    assert ar.down_source and ar.up_source
    assert ar.to_dict()["width_pct"] == pytest.approx((ar.down + ar.up) * 100, abs=0.01)


def test_asym_grid_excludes_nothing_and_is_square():
    g = asym_grid((0.05, 0.10))
    assert len(g) == 4 and (0.05, 0.10) in g and (0.10, 0.05) in g


# ───── 8. lab integrado ─────

def test_matrix_covers_every_range_hedge_combination():
    s = _series(_gbm(300, seed=31))
    cfg = LabConfig(widths_pct=(5.0, 10.0), hedge_ratios=(0.0, 0.5, 1.0),
                    asym_sides=(0.05, 0.20), n_paths=60, horizon_days=90)
    specs, heuristic = build_range_specs(s, cfg)
    cells, R = run_matrix(s, specs, cfg)
    assert len(cells) == len(specs) * 3
    assert R.shape[1] == len(cells)
    assert heuristic is not None
    assert {c["hedge_ratio"] for c in cells} == {0.0, 0.5, 1.0}


def test_run_lab_full_shape_and_honesty_fields():
    s = _series(_gbm(400, seed=33), fee_apr=25.0, funding=0.0002)
    cfg = LabConfig(widths_pct=(5.0, 10.0, 20.0), hedge_ratios=(0.0, 0.25, 0.5, 0.75, 1.0),
                    asym_sides=(0.05, 0.20), n_paths=60, horizon_days=90)
    out = run_lab(s, cfg)
    for key in ("matrix", "hedge_curve", "comparison", "scenarios", "regimes",
                "robustness", "warnings", "best"):
        assert key in out
    assert out["robustness"]["pbo"]["pbo"] is not None
    assert out["robustness"]["dsr"]["dsr"] is not None
    assert out["hedge_curve"]["bootstrap"]["available"]
    assert len(out["hedge_curve"]["bootstrap"]["points"]) == 5
    assert set(out["scenarios"]) >= {"pessimista", "realista", "otimista"}
    assert out["scenarios"]["pessimista"]["annualized_pct"] <= \
           out["scenarios"]["realista"]["annualized_pct"] <= \
           out["scenarios"]["otimista"]["annualized_pct"]


def test_run_lab_rejects_short_window():
    with pytest.raises(ValueError):
        run_lab(_series(_gbm(60)), LabConfig())


def test_hedge_ratio_zero_is_naked_in_comparison():
    s = _series(_gbm(300, seed=35))
    cfg = LabConfig(widths_pct=(10.0,), hedge_ratios=(0.0, 0.5, 1.0),
                    include_asym=False, n_paths=60, horizon_days=90)
    out = run_lab(s, cfg)
    assert out["comparison"]["lp_naked"]["hedge_ratio"] == 0.0
    assert out["comparison"]["lp_full_hedge"]["hedge_ratio"] == 1.0
    assert 0.0 < out["comparison"]["lp_partial_hedge"]["hedge_ratio"] < 1.0


# ───── 9. endpoint ─────

@pytest.fixture
def client():
    from routes.strategy_lab import router
    app = FastAPI()
    app.include_router(router, prefix="/api/strategy-lab")
    return TestClient(app)


def test_meta_endpoint(client):
    r = client.get("/api/strategy-lab/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["hedge_ratios"][0] == 0.0 and body["hedge_ratios"][-1] == 1.0
    assert "disclaimer" in body


def test_endpoint_rejects_bad_pair(client):
    r = client.post("/api/strategy-lab", json={"pair": "FOO/BAR", "pool": "x"})
    assert r.status_code == 400


def test_endpoint_validates_ranges(client):
    r = client.post("/api/strategy-lab", json={"pair": "ETH/USDC",
                                               "pool": "uniswap_v3_base",
                                               "capital_usd": 5, "n_paths": 10})
    assert r.status_code == 422
