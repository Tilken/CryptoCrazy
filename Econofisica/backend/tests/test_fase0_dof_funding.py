"""
Parte 3 da Fase 0: reducao de graus de liberdade + funding.

Cobre os mecanismos que impedem a leva v2 de se repetir:
  - genoma v3 com 8 genes evoluiveis (era 44, com 1-4 obs/param)
  - budget de busca honesto (a v2 rodava ~3520 avaliacoes acreditando 600)
  - DoF de 10 trades/param (era 2, um selo de aprovacao para overfitting)
  - funding de perp cobrado no backtest (estava totalmente ausente)
"""
import numpy as np
import pytest

from backend.evolution.core.genome import (
    EVOLVABLE_KEYS_V3,
    FROZEN_V3,
    GENOME_BOUNDS,
    GENOME_KEYS,
    StrategyGenome,
)
from backend.evolution.fitness import (
    _DOF_TRADES_PER_PARAM,
    _dof_param_count,
    funding_per_bar,
    trades_per_year,
)


# ─── genoma v3 ────────────────────────────────────────────────────────────
def test_v3_has_at_most_8_evolvable_genes():
    assert len(EVOLVABLE_KEYS_V3) <= 8


def test_v3_partitions_all_44_genes():
    """Nenhum gene pode ficar sem destino: ou evolui, ou esta congelado."""
    assert set(EVOLVABLE_KEYS_V3) | set(FROZEN_V3) == set(GENOME_KEYS)
    assert not (set(EVOLVABLE_KEYS_V3) & set(FROZEN_V3))


def test_v3_bounds_are_reduced_not_just_locked():
    """
    O mecanismo antigo (lock_params/SIMPLIFICATION_PRESETS) deixava a DE
    explorando todos os 44 dims e so fixava os valores no scorer — o espaco de
    busca continuava de 44 dimensoes e o envelope de ruido de selecao tambem.
    """
    assert len(StrategyGenome.bounds(EVOLVABLE_KEYS_V3)) == len(EVOLVABLE_KEYS_V3)
    assert len(StrategyGenome.bounds()) == len(GENOME_KEYS)


def test_v3_from_vector_applies_frozen_values():
    vec = np.array([1.5, 1.4, 0.55, 2.5, 9.0, 12.0, 6.0, 0.72])
    g = StrategyGenome.from_vector(vec, keys=EVOLVABLE_KEYS_V3, frozen=FROZEN_V3)
    # evoluidos vieram do vetor
    assert g.w_kalman == pytest.approx(1.5)
    assert g.position_size_pct == pytest.approx(12.0)
    # congelados vieram do dict
    assert g.w_entropy == pytest.approx(FROZEN_V3["w_entropy"])
    assert g.w_vpin == pytest.approx(FROZEN_V3["w_vpin"])
    assert g.use_psd == pytest.approx(0.0)
    assert g.timeframe_idx == pytest.approx(3.0)
    assert g.get_timeframe_minutes() == "240"


def test_v3_frozen_weights_keep_the_converged_signs():
    """
    Os 6 pesos com consenso unanime entre os 15 genomas v2 definem a tese:
    Kalman/stability/Ising positivos, entropy/vol/vpin negativos.
    """
    assert FROZEN_V3["w_ising_chi"] > 0
    assert FROZEN_V3["w_entropy"] < 0
    assert FROZEN_V3["w_vol"] < 0
    assert FROZEN_V3["w_vpin"] < 0
    # os dois que sobraram como evoluiveis sao os centrais
    assert "w_kalman" in EVOLVABLE_KEYS_V3
    assert "w_stability" in EVOLVABLE_KEYS_V3


def test_v3_from_vector_clips_to_bounds():
    vec = np.array([99.0] * len(EVOLVABLE_KEYS_V3))
    g = StrategyGenome.from_vector(vec, keys=EVOLVABLE_KEYS_V3, frozen=FROZEN_V3)
    for k in EVOLVABLE_KEYS_V3:
        lo, hi = GENOME_BOUNDS[k]
        assert lo <= getattr(g, k) <= hi


# ─── graus de liberdade ───────────────────────────────────────────────────
def test_dof_threshold_is_at_least_10():
    """Era 2,0 — a v2 tinha 1,11 a 4,25 obs/param e a penalidade nao mordia."""
    assert _DOF_TRADES_PER_PARAM >= 10.0


def test_dof_param_count_falls_back_without_context():
    assert _dof_param_count() > 0
    assert _dof_param_count(fallback=8) == 8 or _dof_param_count() == 28


def test_v3_needs_reachable_trade_count():
    """
    Com 8 genes + ~2 flags ativas, min_trades = 10 * 10 = 100 — alcancavel em
    770 dias. Com os 44 genes da v2 seria 310, que a v2 nunca atingiu
    (49 a 187 trades) e por isso pagava a penalidade de DoF sempre.
    """
    v3_effective = len(EVOLVABLE_KEYS_V3) + 2
    assert _DOF_TRADES_PER_PARAM * v3_effective <= 120


# ─── anualizacao ──────────────────────────────────────────────────────────
def test_trades_per_year_matches_hand_calculation():
    # 100 trades em 730 dias de barras de 4h = 4380 barras
    tpy = trades_per_year(n_trades=100, n_bars=4380, bar_minutes=240)
    assert tpy == pytest.approx(100 / 2.0, rel=0.01)  # ~50/ano


def test_trades_per_year_zero_when_undeterminable():
    assert trades_per_year(1, 1000, 240) == 0.0
    assert trades_per_year(100, 0, 240) == 0.0
    assert trades_per_year(100, 1000, 0) == 0.0


# ─── funding ──────────────────────────────────────────────────────────────
def test_funding_is_prorata_of_the_8h_rate():
    from backend.config.settings import settings

    # barra de 8h paga a taxa inteira; 4h paga metade
    assert funding_per_bar(480) == pytest.approx(settings.funding_rate_8h)
    assert funding_per_bar(240) == pytest.approx(settings.funding_rate_8h / 2)
    assert funding_per_bar(60) == pytest.approx(settings.funding_rate_8h / 8)


def test_funding_annualized_is_material_vs_fee():
    """
    O ponto economico: funding em long persistente e da ordem de 11%/ano no
    piso da faixa observada (0,01%/8h) e 77%/ano no teto (0,07%/8h), contra
    fee drag de 0,5-7,6%/ano no turnover da v2. Estava ausente do backtest.
    """
    from backend.config.settings import settings

    annual = settings.funding_rate_8h * 3 * 365
    assert annual >= 0.10, "funding anualizado deveria ser material (>=10%)"


def test_funding_can_be_disabled():
    from backend.config.settings import settings

    original = settings.funding_enabled
    try:
        settings.funding_enabled = False
        assert funding_per_bar(240) == 0.0
    finally:
        settings.funding_enabled = original


def test_kernel_accepts_funding_and_min_hold():
    """
    min_hold_bars NUNCA era passado ao kernel (usava o default 0), entao o gate
    de min_hold da v2 existia so no PaperExecutor — apesar do paper v2 secao
    10.2 afirmar que era aplicado no kernel.
    """
    import inspect

    from backend.evolution import fitness

    src = inspect.getsource(fitness)
    assert "funding_per_bar=0.0" in src, "kernel sem parametro de funding"
    assert "pos_funding += funding_per_bar * pos_notional * pos_dir" in src, \
        "funding nao esta sendo acumulado por barra sobre o notional"
    assert "_min_hold_bars," in src, "min_hold_bars nao esta sendo passado ao kernel"
    assert "_funding_per_bar," in src, "funding nao esta sendo passado ao kernel"
