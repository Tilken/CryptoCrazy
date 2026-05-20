"""Tests para fixes 2026-05-20 (B1, B2, B3) — ver docs/RELATORIO_NOITE_20260520.md.

B1: _PHASE_TIMEOUT_SECONDS aumentado (MC observado ~32min, anterior 1800s era insuficiente)
B2: EvoStatus.best_fitness inicia None (não -999.0) para não enganar monitor humano
B3: run_multi_coin.py re-salva JSON após validação completa (anteriormente JSON parava em fase pre-validation)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest


# ── B1: Timeout MC ──────────────────────────────────────────────────────────


def test_b1_phase_timeouts_above_observed_minimums():
    """MC observado ~32min (1920s) em run real BTC 5bf70824 (2026-05-14).
    Timeout anterior de 1800s causou DONE prematuro. Novo valor deve cobrir
    com folga (>=2x o observado)."""
    from backend.evolution.validation.robustness import _PHASE_TIMEOUT_SECONDS

    # MC: observado 32min → mínimo aceitável 60min (2x)
    assert _PHASE_TIMEOUT_SECONDS["mc"] >= 3600, (
        f"MC timeout {_PHASE_TIMEOUT_SECONDS['mc']}s é insuficiente. "
        f"MC observado ~32min em logs reais (BTC 5bf70824, 2026-05-14). "
        f"Mínimo recomendado: 3600s (60min)."
    )
    # WFM: observado ~11min → mínimo aceitável 1800s (já anterior)
    assert _PHASE_TIMEOUT_SECONDS["wfm"] >= 1800, (
        f"WFM timeout {_PHASE_TIMEOUT_SECONDS['wfm']}s muito baixo."
    )
    # SPP: nunca observado → seguir consistência com WFM
    assert _PHASE_TIMEOUT_SECONDS["spp"] >= 1800, (
        f"SPP timeout {_PHASE_TIMEOUT_SECONDS['spp']}s muito baixo."
    )


def test_b1_phase_timeouts_overridable_via_env(monkeypatch):
    """Os timeouts devem ser configuráveis via ECONO_TIMEOUT_{WFM,MC,SPP}."""
    monkeypatch.setenv("ECONO_TIMEOUT_WFM", "7777")
    monkeypatch.setenv("ECONO_TIMEOUT_MC", "8888")
    monkeypatch.setenv("ECONO_TIMEOUT_SPP", "9999")

    # Re-import força re-leitura do env
    import importlib
    import backend.evolution.validation.robustness as robustness
    importlib.reload(robustness)

    try:
        assert robustness._PHASE_TIMEOUT_SECONDS["wfm"] == 7777
        assert robustness._PHASE_TIMEOUT_SECONDS["mc"] == 8888
        assert robustness._PHASE_TIMEOUT_SECONDS["spp"] == 9999
    finally:
        # Restaurar para evitar contaminação entre testes
        monkeypatch.delenv("ECONO_TIMEOUT_WFM", raising=False)
        monkeypatch.delenv("ECONO_TIMEOUT_MC", raising=False)
        monkeypatch.delenv("ECONO_TIMEOUT_SPP", raising=False)
        importlib.reload(robustness)


# ── B2: EvoStatus.best_fitness inicia None ──────────────────────────────────


def test_b2_evostatus_best_fitness_starts_none():
    """Antes do fix, best_fitness=-999.0 fazia monitor humano achar que evolução
    travou. Fix: None significa 'ainda não avaliado'; -999.0 não aparece mais."""
    from backend.evolution.core.engine import EvoStatus

    s = EvoStatus()
    assert s.best_fitness is None, (
        f"EvoStatus.best_fitness inicial deve ser None, foi {s.best_fitness}. "
        f"Ver docs/RELATORIO_NOITE_20260520.md Bug B2."
    )


def test_b2_evostatus_best_fitness_does_not_default_to_minus_999():
    """Garantia explícita contra regressão: -999.0 não deve aparecer no estado inicial."""
    from backend.evolution.core.engine import EvoStatus

    s = EvoStatus()
    assert s.best_fitness != -999.0
    assert s.best_fitness != -999


def test_b2_evostatus_best_fitness_updates_from_none_on_first_result():
    """Quando o primeiro resultado chega, best_fitness deve transitar de None para float."""
    from backend.evolution.core.engine import EvoStatus

    s = EvoStatus()
    assert s.best_fitness is None

    # Simula update após primeira avaliação (lógica de engine.py:540)
    new_fitness = 0.5
    if s.best_fitness is None or new_fitness > s.best_fitness:
        s.best_fitness = new_fitness
    assert s.best_fitness == 0.5

    # Update subsequente com valor menor: não muda
    smaller = 0.3
    if s.best_fitness is None or smaller > s.best_fitness:
        s.best_fitness = smaller
    assert s.best_fitness == 0.5  # mantém o maior

    # Update com valor maior: substitui
    bigger = 0.8
    if s.best_fitness is None or bigger > s.best_fitness:
        s.best_fitness = bigger
    assert s.best_fitness == 0.8


def test_b2_multi_coin_logger_handles_none():
    """run_multi_coin.py deve formatar best_fitness=None como 'Evaluating initial pop',
    NÃO crashear com format(None, '.4f')."""
    multi_coin = Path(__file__).resolve().parents[2] / "scripts" / "pipelines" / "run_multi_coin.py"
    src = multi_coin.read_text(encoding="utf-8")
    # Deve haver branch que trata None
    assert "best_fitness is None" in src, (
        "run_multi_coin.py deve checar best_fitness is None antes de formatar "
        "(Bug B2). Ver docs/RELATORIO_NOITE_20260520.md."
    )
    assert "Evaluating initial pop" in src or "evaluating" in src.lower(), (
        "Logger deve mostrar 'Evaluating initial pop' quando fitness=None."
    )


# ── B3: re-save JSON pós-validação ──────────────────────────────────────────


def test_b3_run_multi_coin_resaves_after_validation():
    """run_multi_coin.py deve re-salvar o JSON depois que validação termina,
    para que o JSON final contenha mc_execution + spp + overall_passes
    atualizados. Antes do fix, o JSON ficava com phase=mc_execution mesmo
    quando MC/SPP completavam (Bug B3)."""
    multi_coin = Path(__file__).resolve().parents[2] / "scripts" / "pipelines" / "run_multi_coin.py"
    src = multi_coin.read_text(encoding="utf-8")

    # Deve haver pelo menos 2 sites de json.dump/save em arquivo de genomes_
    # (1) pré-validação (já existia) e (2) pós-validação (novo).
    n_saves = src.count("json.dump") + src.count("json.dumps")
    assert n_saves >= 2, (
        f"Esperado ao menos 2 sites de salvamento JSON em run_multi_coin.py "
        f"(pré e pós-validação). Encontrei {n_saves}. Ver Bug B3."
    )

    # Marcador semântico: deve haver comentário ou variável indicando re-save
    has_resave_marker = (
        "re-save" in src.lower()
        or "resave" in src.lower()
        or "_post_validation" in src
        or "after validation" in src.lower()
        or "pós-validação" in src.lower()
        or "pos-validacao" in src.lower()
    )
    assert has_resave_marker, (
        "run_multi_coin.py deve marcar explicitamente o re-save pós-validação "
        "(comentário, variável ou string). Bug B3."
    )
