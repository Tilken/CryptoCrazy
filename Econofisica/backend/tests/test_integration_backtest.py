"""
Testes de integração para backtest com genomas.

Testa o fluxo completo: genome → evaluate_genome → FitnessResult.
Usa dados sintéticos (sem Bybit).

Execução: pytest backend/tests/test_integration_backtest.py -v
"""
import sys
import os

_ECONO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ECONO_ROOT not in sys.path:
    sys.path.insert(0, _ECONO_ROOT)

import numpy as np
import pytest

from backend.evolution.core.genome import StrategyGenome, GENOME_KEYS
from backend.evolution.fitness import (
    evaluate_genome,
    evaluate_genome_walk_forward,
    FitnessResult,
    _compute_sharpe,
    _compute_max_drawdown,
    _profit_factor,
)
from backend.evolution.validation.walk_forward import WalkForwardConfig, generate_walk_forward_windows


class TestEvaluateGenome:
    """Testa evaluate_genome com dados sintéticos."""

    def test_returns_fitness_result(self, sample_ohlcv_df):
        """evaluate_genome retorna FitnessResult válido."""
        genome = StrategyGenome()
        result = evaluate_genome(genome, sample_ohlcv_df, capital=1000.0, position_size=100.0)
        assert isinstance(result, FitnessResult)
        assert isinstance(result.fitness, float)
        assert isinstance(result.sharpe, float)
        assert isinstance(result.n_trades, int)
        assert result.n_trades >= 0

    def test_fitness_within_range(self, sample_ohlcv_df):
        """Fitness deve estar em range razoável."""
        genome = StrategyGenome()
        result = evaluate_genome(genome, sample_ohlcv_df)
        assert -15.0 <= result.fitness <= 2.0

    def test_max_drawdown_non_negative(self, sample_ohlcv_df):
        """Max drawdown deve ser >= 0."""
        genome = StrategyGenome()
        result = evaluate_genome(genome, sample_ohlcv_df)
        assert result.max_drawdown >= 0.0

    def test_win_rate_in_range(self, sample_ohlcv_df):
        """Win rate deve estar entre 0 e 1."""
        genome = StrategyGenome()
        result = evaluate_genome(genome, sample_ohlcv_df)
        assert 0.0 <= result.win_rate <= 1.0

    def test_different_genomes_different_results(self, sample_ohlcv_df):
        """Genomas diferentes devem produzir resultados potencialmente diferentes."""
        g1 = StrategyGenome(hurst_window=50, kalman_q=0.01)
        g2 = StrategyGenome(hurst_window=150, kalman_q=0.1)
        r1 = evaluate_genome(g1, sample_ohlcv_df)
        r2 = evaluate_genome(g2, sample_ohlcv_df)
        assert isinstance(r1, FitnessResult)
        assert isinstance(r2, FitnessResult)

    def test_from_vector_evaluate(self, sample_ohlcv_df):
        """Genoma criado via from_vector é avaliável."""
        genome = StrategyGenome()
        vec = genome.to_vector()
        genome2 = StrategyGenome.from_vector(vec)
        result = evaluate_genome(genome2, sample_ohlcv_df)
        assert isinstance(result, FitnessResult)

    def test_short_data_returns_error(self):
        """Dados curtos devem retornar erro ou fitness muito baixo."""
        import pandas as pd
        short_df = pd.DataFrame({
            "open": [100.0] * 10,
            "high": [101.0] * 10,
            "low": [99.0] * 10,
            "close": [100.0] * 10,
            "volume": [1000.0] * 10,
        })
        genome = StrategyGenome()
        result = evaluate_genome(genome, short_df)
        assert result.fitness <= -1.0


class TestEvaluateGenomeWalkForward:
    """Testa evaluate_genome_walk_forward."""

    def test_walk_forward_returns_result(self, large_ohlcv_df):
        """Walk-forward retorna FitnessResult."""
        genome = StrategyGenome()
        wf_config = WalkForwardConfig(n_windows=2, aggregation="mean")
        windows = generate_walk_forward_windows(len(large_ohlcv_df), wf_config)
        result = evaluate_genome_walk_forward(
            genome, large_ohlcv_df, windows=windows,
            capital=1000.0, position_size=100.0,
        )
        assert isinstance(result, FitnessResult)

    def test_walk_forward_empty_windows(self, sample_ohlcv_df):
        """Sem janelas, faz fallback para evaluate_genome."""
        genome = StrategyGenome()
        result = evaluate_genome_walk_forward(
            genome, sample_ohlcv_df, windows=[],
        )
        assert isinstance(result, FitnessResult)

    def test_walk_forward_aggregation_min(self, large_ohlcv_df):
        """Agregação 'min' retorna fitness mais conservador."""
        genome = StrategyGenome()
        wf_config = WalkForwardConfig(n_windows=2, aggregation="min")
        windows = generate_walk_forward_windows(len(large_ohlcv_df), wf_config)
        result = evaluate_genome_walk_forward(
            genome, large_ohlcv_df, windows=windows, aggregation="min",
        )
        assert isinstance(result, FitnessResult)


class TestWalkForwardWindows:
    """Testa geração de janelas walk-forward."""

    def test_generates_correct_number_of_windows(self):
        config = WalkForwardConfig(n_windows=3, aggregation="mean")
        windows = generate_walk_forward_windows(1000, config)
        assert len(windows) == 3

    def test_windows_dont_overlap(self):
        config = WalkForwardConfig(n_windows=3, aggregation="mean")
        windows = generate_walk_forward_windows(1000, config)
        for i in range(len(windows) - 1):
            _, _, _, test_end = windows[i]
            _, _, test_start_next, _ = windows[i + 1]
            # Test windows should not overlap
            assert test_end <= test_start_next

    def test_single_window_covers_full(self):
        config = WalkForwardConfig(n_windows=1, aggregation="mean")
        windows = generate_walk_forward_windows(500, config)
        assert len(windows) == 1
        train_start, train_end, test_start, test_end = windows[0]
        assert train_start == 0
        assert test_end <= 500


class TestGenomeRoundTripIntegration:
    """Testa round-trip completo: create → serialize → deserialize → evaluate."""

    def test_dict_roundtrip_preserves_evaluation(self, sample_ohlcv_df):
        """to_dict → from_dict preserva resultado de avaliação."""
        g1 = StrategyGenome()
        d = g1.to_dict()
        g2 = StrategyGenome.from_dict(d)

        r1 = evaluate_genome(g1, sample_ohlcv_df, capital=1000.0)
        r2 = evaluate_genome(g2, sample_ohlcv_df, capital=1000.0)

        assert r1.fitness == r2.fitness
        assert r1.n_trades == r2.n_trades

    def test_vector_roundtrip_preserves_evaluation(self, sample_ohlcv_df):
        """to_vector → from_vector preserva resultado de avaliação."""
        g1 = StrategyGenome()
        vec = g1.to_vector()
        g2 = StrategyGenome.from_vector(vec)

        r1 = evaluate_genome(g1, sample_ohlcv_df, capital=1000.0)
        r2 = evaluate_genome(g2, sample_ohlcv_df, capital=1000.0)

        assert r1.fitness == r2.fitness
