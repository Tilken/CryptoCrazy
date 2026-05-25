"""Testes para as features v2 2026-05-25 (confidence_floor, min_hold, turnover penalty,
TF=4h, CPCV alt)."""
from __future__ import annotations

import time
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

import pytest

from backend.evolution.core.genome import GENOME_BOUNDS, StrategyGenome
from backend.evolution.validation.cpcv_alt import (
    CpcvAltConfig, generate_cpcv_alt_folds, _block_ranges, _purge,
)


# ── Feature A: confidence_floor min 0.85 ──────────────────────────────────────


def test_confidence_floor_bound_minimum_085():
    lo, hi = GENOME_BOUNDS["leverage_confidence_floor"]
    assert lo >= 0.85, f"confidence_floor mínimo deveria ser ≥0.85, got {lo}"
    assert hi <= 1.0, f"confidence_floor máximo deveria ser ≤1.0, got {hi}"


def test_genome_default_confidence_floor_within_bound():
    g = StrategyGenome()
    lo, _ = GENOME_BOUNDS["leverage_confidence_floor"]
    assert g.leverage_confidence_floor >= lo


# ── Feature B: MIN_HOLD_HOURS gate ────────────────────────────────────────────


def test_min_hold_setting_default_4h_in_production():
    """Em PRODUÇÃO settings.min_hold_hours=4 (default). Em teste, o conftest
    sobrescreve para 0 via fixture autouse — verificamos o default da class."""
    from backend.config.settings import Settings
    assert Settings().min_hold_hours == 4.0  # default da class, ignora .env override


def test_paper_executor_rejects_signal_close_before_min_hold(monkeypatch):
    from backend.config.settings import settings
    from backend.core.execution.paper_executor import PaperExecutor
    monkeypatch.setattr(settings, "min_hold_hours", 4.0)
    px = PaperExecutor(initial_capital=10000.0)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    px.open_position(direction="long", current_price=100.0,
                     position_size=10.0, position_size_type="percent", leverage=1.0)
    trade = px.close_position(current_price=101.0, reason="signal")
    assert trade is None, "signal-close cedo deveria ser rejeitado"
    assert not px.is_flat


def test_paper_executor_allows_signal_close_after_min_hold(monkeypatch):
    from backend.config.settings import settings
    from backend.core.execution.paper_executor import PaperExecutor
    monkeypatch.setattr(settings, "min_hold_hours", 4.0)
    px = PaperExecutor(initial_capital=10000.0)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    px.open_position(direction="long", current_price=100.0,
                     position_size=10.0, position_size_type="percent", leverage=1.0)
    px.position.entry_time = datetime.now(timezone.utc) - timedelta(hours=5)
    trade = px.close_position(current_price=101.0, reason="signal")
    assert trade is not None
    assert px.is_flat


def test_paper_executor_allows_sl_close_anytime(monkeypatch):
    """SL/TP nunca são gated pelo min_hold (segurança crítica)."""
    from backend.config.settings import settings
    from backend.core.execution.paper_executor import PaperExecutor
    monkeypatch.setattr(settings, "min_hold_hours", 4.0)
    px = PaperExecutor(initial_capital=10000.0)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    px.open_position(direction="long", current_price=100.0,
                     position_size=10.0, position_size_type="percent", leverage=1.0)
    trade = px.close_position(current_price=98.0, reason="sl")
    assert trade is not None
    assert px.is_flat


# ── Feature C: turnover penalty ──────────────────────────────────────────────


def test_turnover_penalty_constants_in_settings():
    from backend.config.settings import settings
    assert settings.target_trades_per_year == 360
    assert settings.turnover_penalty_alpha > 0


# ── Feature D: timeframe_idx restrict ─────────────────────────────────────────


def test_timeframe_idx_bound_is_4h_only():
    """v2: timeframe_idx restrito a 4h (índice 3 = '240' min). Bound [3.0, 3.49] →
    int(x) sempre = 3 (consistente com mapping usado no engine)."""
    lo, hi = GENOME_BOUNDS["timeframe_idx"]
    assert int(lo) == 3
    assert int(hi) == 3


def test_genome_default_timeframe_idx_is_3():
    from backend.evolution.core.genome import timeframe_idx_to_minutes
    g = StrategyGenome()
    assert timeframe_idx_to_minutes(g.timeframe_idx) == "240", \
        f"default TF deveria ser 240min (4h), got {timeframe_idx_to_minutes(g.timeframe_idx)}"


# ── Feature E: CPCV alt ───────────────────────────────────────────────────────


def test_block_ranges_evenly_split_with_remainder_to_last():
    rs = _block_ranges(100, 4)
    assert len(rs) == 4
    assert rs == [(0, 25), (25, 50), (50, 75), (75, 100)]
    rs = _block_ranges(103, 4)
    assert rs[-1][1] == 103   # último absorve sobra


def test_purge_removes_train_blocks_adjacent_to_oos():
    """_purge remove qualquer bloco a ≤ purge_blocks de algum OOS, inclusive
    o próprio bloco se constar em train (idempotente)."""
    train = [0, 1, 2, 4, 5]   # caller já tirou bloco 3 (OOS)
    oos = [3]
    new_train, purged = _purge(train, oos, n_blocks=6, purge_blocks=1)
    assert 2 not in new_train and 4 not in new_train  # vizinhos diretos
    assert sorted(purged) == [2, 4]


def test_cpcv_alternating_generates_2_folds():
    cfg = CpcvAltConfig(n_blocks=24, n_folds=8, mode="alternating", purge_blocks=0)
    folds = generate_cpcv_alt_folds(total_bars=2400, cfg=cfg)
    assert len(folds) == 2
    # Fold 0: OOS = ímpares
    assert all(b % 2 == 1 for b in folds[0].oos_block_ids)
    # Fold 1: OOS = pares
    assert all(b % 2 == 0 for b in folds[1].oos_block_ids)


def test_cpcv_random_reproducible_with_seed():
    cfg = CpcvAltConfig(n_blocks=24, n_folds=4, mode="random", purge_blocks=1, seed=123)
    f1 = generate_cpcv_alt_folds(total_bars=2400, cfg=cfg)
    f2 = generate_cpcv_alt_folds(total_bars=2400, cfg=cfg)
    for a, b in zip(f1, f2):
        assert a.oos_block_ids == b.oos_block_ids
        assert a.train_block_ids == b.train_block_ids


def test_cpcv_random_different_seeds_yield_different_folds():
    cfg1 = CpcvAltConfig(n_blocks=24, n_folds=4, mode="random", seed=1)
    cfg2 = CpcvAltConfig(n_blocks=24, n_folds=4, mode="random", seed=2)
    f1 = generate_cpcv_alt_folds(2400, cfg1)
    f2 = generate_cpcv_alt_folds(2400, cfg2)
    # Pelo menos um fold deve diferir
    diff = any(f1[i].oos_block_ids != f2[i].oos_block_ids for i in range(len(f1)))
    assert diff


def test_cpcv_purge_respects_gap():
    cfg = CpcvAltConfig(n_blocks=12, n_folds=1, mode="random", purge_blocks=2, seed=7)
    folds = generate_cpcv_alt_folds(1200, cfg)
    f = folds[0]
    # Nenhum bloco de treino deve estar a ≤2 blocos de algum OOS
    for tb in f.train_block_ids:
        for ob in f.oos_block_ids:
            assert abs(tb - ob) > 2, f"train={tb} oos={ob} dist≤2"


def test_validation_settings_defaults_v2():
    from backend.config.settings import settings
    assert settings.validation_mode == "random"
    assert settings.validation_folds == 8
    assert settings.validation_purge_days == 3
    assert settings.evolution_days_default == 730


def test_physics_timeframe_setting_default_1h():
    """v2 fix #2 2026-05-25: physics roda em 1h (default), antes era 15m."""
    from backend.config.settings import Settings
    assert Settings().physics_timeframe == "1h"


def test_engine_uses_physics_timeframe_from_settings():
    """Engine pre-compute deve ler settings.physics_timeframe e mapear para
    df_phys, não usar df_15m hard-coded."""
    import inspect
    from backend.evolution.core import engine
    src = inspect.getsource(engine.run_evolution)
    # Sinais textuais do fix
    assert "physics_timeframe" in src, "engine não lê settings.physics_timeframe"
    assert "_phys_df_map" in src or "df_phys" in src, "engine não mapeia TF→df"
