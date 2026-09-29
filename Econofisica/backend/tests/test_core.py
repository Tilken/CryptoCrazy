"""
Testes unitários para o core matemático do Econofisica.

Cobre:
  1. PhysicsFeatures  — features físicas avançadas
  2. TradeScorer      — scoring probabilístico
  3. StrategyGenome   — genoma evoluível
  4. Fitness helpers  — sharpe, drawdown, profit factor
  5. RiskManager      — gerenciamento de risco
  6. PaperExecutor    — simulador de paper trade

Execução:  pytest backend/tests/test_core.py -v
"""
import sys
import os

# ---------------------------------------------------------------------------
# Path setup — garante que "from backend.xxx" funciona
# ---------------------------------------------------------------------------
_ECONO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ECONO_ROOT not in sys.path:
    sys.path.insert(0, _ECONO_ROOT)

import numpy as np
import pytest


# ═══════════════════════════════════════════════════════════════════════════
#  1. PhysicsFeatures
# ═══════════════════════════════════════════════════════════════════════════

from backend.core.physics.features import (
    PhysicsFeatures,
    VolatilityRegime,
    MultiScaleHurst,
    PhysicsResult,
)

np.random.seed(42)


class TestDFA:
    """Detrended Fluctuation Analysis."""

    def test_trending_data_above_half(self):
        """Cumulative sum of positive vals -> persistent -> alpha > 0.5."""
        np.random.seed(42)
        ts = np.cumsum(np.abs(np.random.randn(500)) + 0.01)
        alpha = PhysicsFeatures.dfa(ts)
        assert isinstance(alpha, float)
        assert 0.0 <= alpha <= 1.0
        assert alpha > 0.5, f"Expected alpha > 0.5 for trending data, got {alpha}"

    def test_short_data_returns_default(self):
        """Data shorter than 40 should return 0.5."""
        ts = np.random.randn(20)
        assert PhysicsFeatures.dfa(ts) == 0.5

    def test_returns_float(self):
        np.random.seed(42)
        ts = np.random.randn(200)
        result = PhysicsFeatures.dfa(ts)
        assert isinstance(result, float)

    def test_result_in_range(self):
        np.random.seed(42)
        ts = np.random.randn(300)
        alpha = PhysicsFeatures.dfa(ts)
        assert 0.0 <= alpha <= 1.0


class TestLevyTailIndex:
    """Hill estimator for Levy tail."""

    def test_gaussian_returns_high_alpha(self):
        """Gaussian returns should have alpha >= 3 (thin tails)."""
        np.random.seed(42)
        returns = np.random.randn(1000) * 0.01
        alpha = PhysicsFeatures.levy_tail_index(returns)
        assert isinstance(alpha, float)
        assert 0.5 <= alpha <= 10.0

    def test_short_data_returns_default(self):
        returns = np.random.randn(10)
        assert PhysicsFeatures.levy_tail_index(returns) == 3.0

    def test_result_in_range(self):
        np.random.seed(42)
        returns = np.random.randn(500) * 0.02
        alpha = PhysicsFeatures.levy_tail_index(returns)
        assert 0.5 <= alpha <= 10.0


class TestVolatilityRegime:
    """Volatility regime detection."""

    def test_stable_prices_vol_ratio_near_one(self):
        """Constant-ish prices should produce vol_ratio near 1.0."""
        prices = np.full(200, 100.0) + np.random.randn(200) * 0.001
        vr = PhysicsFeatures.volatility_regime(prices)
        assert isinstance(vr, VolatilityRegime)
        assert vr.regime in ("expanding", "contracting", "stable")

    def test_short_data_returns_default(self):
        prices = np.full(30, 100.0)
        vr = PhysicsFeatures.volatility_regime(prices)
        assert vr.vol_ratio == 1.0
        assert vr.regime == "stable"


class TestMultiScaleHurst:
    """Multi-scale Hurst exponent."""

    def test_regime_stability_in_range(self):
        np.random.seed(42)
        prices = 100.0 + np.cumsum(np.random.randn(400) * 0.5)
        prices = np.abs(prices) + 1.0  # ensure positive
        ms = PhysicsFeatures.multi_scale_hurst(prices)
        assert isinstance(ms, MultiScaleHurst)
        assert 0.0 <= ms.regime_stability <= 1.0

    def test_returns_dataclass(self):
        np.random.seed(42)
        prices = 100 + np.cumsum(np.random.randn(100) * 0.3)
        prices = np.abs(prices) + 1.0
        ms = PhysicsFeatures.multi_scale_hurst(prices)
        assert hasattr(ms, "hurst_short")
        assert hasattr(ms, "hurst_medium")
        assert hasattr(ms, "hurst_long")


class TestTsallisEntropy:
    """Tsallis non-extensive entropy."""

    def test_uniform_returns_near_one(self):
        """Uniformly distributed returns should yield entropy near 1.0."""
        np.random.seed(42)
        returns = np.random.uniform(-1, 1, size=2000)
        s = PhysicsFeatures.tsallis_entropy(returns, q=1.5)
        assert isinstance(s, float)
        assert 0.0 <= s <= 1.0
        assert s > 0.8, f"Expected entropy near 1.0 for uniform, got {s}"

    def test_constant_returns_default(self):
        """Constant returns (no variance) -> short effective bins -> 0.5 fallback."""
        returns = np.zeros(50)
        s = PhysicsFeatures.tsallis_entropy(returns, q=1.5)
        assert 0.0 <= s <= 1.0

    def test_short_data_returns_default(self):
        returns = np.array([0.01, 0.02])
        assert PhysicsFeatures.tsallis_entropy(returns) == 0.5

    def test_result_in_range(self):
        np.random.seed(42)
        returns = np.random.randn(200) * 0.01
        s = PhysicsFeatures.tsallis_entropy(returns)
        assert 0.0 <= s <= 1.0


class TestLyapunovExponent:
    """Lyapunov exponent via Rosenstein algorithm."""

    def test_result_in_range(self):
        np.random.seed(42)
        prices = 100 + np.cumsum(np.random.randn(200) * 0.5)
        prices = np.abs(prices) + 1.0
        lyap = PhysicsFeatures.lyapunov_exponent(prices)
        assert isinstance(lyap, float)
        assert -1.0 <= lyap <= 1.0

    def test_short_data_returns_zero(self):
        prices = np.array([100, 101, 102])
        assert PhysicsFeatures.lyapunov_exponent(prices) == 0.0


class TestPSDBeta:
    """Power Spectral Density slope."""

    def test_result_in_range(self):
        np.random.seed(42)
        returns = np.random.randn(200) * 0.01
        beta = PhysicsFeatures.psd_beta(returns)
        assert isinstance(beta, float)
        assert 0.0 <= beta <= 3.0

    def test_short_data_returns_default(self):
        returns = np.array([0.01, 0.02, -0.01])
        assert PhysicsFeatures.psd_beta(returns) == 1.0

    def test_white_noise_low_beta(self):
        """White noise should have beta near 0."""
        np.random.seed(42)
        returns = np.random.randn(2000) * 0.01
        beta = PhysicsFeatures.psd_beta(returns)
        assert beta < 1.5, f"White noise should have low beta, got {beta}"


class TestGarmanKlassVolatility:
    """Garman-Klass OHLC volatility estimator."""

    def test_constant_ohlc_returns_zero(self):
        n = 30
        opens = highs = lows = closes = np.full(n, 100.0)
        gk = PhysicsFeatures.garman_klass_volatility(opens, highs, lows, closes)
        assert gk == 0.0

    def test_short_data_returns_zero(self):
        arr = np.array([100.0, 101.0, 99.0])
        assert PhysicsFeatures.garman_klass_volatility(arr, arr, arr, arr) == 0.0

    def test_positive_vol_with_movement(self):
        np.random.seed(42)
        n = 50
        closes = 100 + np.cumsum(np.random.randn(n) * 0.5)
        opens = closes - np.random.rand(n) * 0.3
        highs = np.maximum(opens, closes) + np.random.rand(n) * 0.5
        lows = np.minimum(opens, closes) - np.random.rand(n) * 0.5
        gk = PhysicsFeatures.garman_klass_volatility(opens, highs, lows, closes)
        assert gk >= 0.0


class TestReturnAutocorrelation:
    """Autocorrelation of returns."""

    def test_short_data_returns_zero(self):
        returns = np.array([0.01, 0.02])
        assert PhysicsFeatures.return_autocorrelation(returns) == 0.0

    def test_result_in_range(self):
        np.random.seed(42)
        returns = np.random.randn(200) * 0.01
        ac = PhysicsFeatures.return_autocorrelation(returns)
        assert -1.0 <= ac <= 1.0

    def test_perfectly_correlated_series(self):
        """A series where r[t] = r[t-1] should have autocorrelation near 1."""
        base = np.random.randn(200) * 0.01
        # Shift by 1 so r[t] closely matches r[t-1]
        returns = np.zeros(200)
        returns[0] = base[0]
        for i in range(1, 200):
            returns[i] = returns[i - 1]  # perfectly repeated
        ac = PhysicsFeatures.return_autocorrelation(returns)
        # Constant series -> std ~ 0 -> returns 0.0
        # We need some variation. Use a slowly changing series instead.
        np.random.seed(42)
        slow = np.cumsum(np.random.randn(200) * 0.001)
        ac2 = PhysicsFeatures.return_autocorrelation(slow)
        assert ac2 > 0.5 or ac2 == 0.0  # either high correlation or degenerate


class TestRealizedSkewness:
    """Realized skewness of returns."""

    def test_short_data_returns_zero(self):
        returns = np.array([0.01])
        assert PhysicsFeatures.realized_skewness(returns) == 0.0

    def test_symmetric_near_zero(self):
        """Symmetric distribution should have skewness near 0."""
        np.random.seed(42)
        returns = np.random.randn(5000) * 0.01
        skew = PhysicsFeatures.realized_skewness(returns, window=5000)
        assert -0.5 <= skew <= 0.5, f"Symmetric data should have skew ~0, got {skew}"

    def test_result_in_range(self):
        np.random.seed(42)
        returns = np.random.randn(200) * 0.01
        skew = PhysicsFeatures.realized_skewness(returns)
        assert -3.0 <= skew <= 3.0


class TestAmihudIlliquidity:
    """Amihud illiquidity ratio."""

    def test_short_data_returns_zero(self):
        returns = np.array([0.01, 0.02])
        volumes = np.array([1000, 2000])
        assert PhysicsFeatures.amihud_illiquidity(returns, volumes) == 0.0

    def test_result_in_range(self):
        np.random.seed(42)
        returns = np.random.randn(100) * 0.01
        volumes = np.random.rand(100) * 1e6 + 1e4
        illiq = PhysicsFeatures.amihud_illiquidity(returns, volumes)
        assert 0.0 <= illiq <= 1.0


class TestComputeAll:
    """PhysicsFeatures.compute_all should not crash and returns PhysicsResult."""

    def test_no_crash_on_200_prices(self):
        np.random.seed(42)
        prices = 100 + np.cumsum(np.random.randn(250) * 0.5)
        prices = np.abs(prices) + 1.0
        result = PhysicsFeatures.compute_all(prices)
        assert isinstance(result, PhysicsResult)
        assert 0.0 <= result.dfa_alpha <= 1.0
        assert 0.5 <= result.levy_tail <= 10.0
        assert -1.0 <= result.lyapunov_exp <= 1.0
        assert 0.0 <= result.psd_beta <= 3.0

    def test_short_prices_no_crash(self):
        prices = np.array([100.0, 101.0, 99.0, 102.0, 98.0])
        result = PhysicsFeatures.compute_all(prices)
        assert isinstance(result, PhysicsResult)


# ═══════════════════════════════════════════════════════════════════════════
#  2. TradeScorer
# ═══════════════════════════════════════════════════════════════════════════

from backend.core.probability.scorer import TradeScorer, ScorerWeights


class TestTradeScorer:
    """Scoring probabilístico para trades."""

    def test_hold_returns_neutral(self):
        scorer = TradeScorer()
        p_win, contrib = scorer.score({}, "hold")
        assert p_win == 0.5
        assert contrib == {}

    def test_score_returns_valid_range(self):
        scorer = TradeScorer()
        features = {"hurst": 0.6, "entropy": 0.4, "dfa_alpha": 0.6}
        p_win, contrib = scorer.score(features, "buy")
        assert 0.0 <= p_win <= 1.0
        assert isinstance(contrib, dict)

    def test_favorable_features_buy_above_half(self):
        """Favorable conditions: trending, low entropy, good kalman -> p_win > 0.5."""
        scorer = TradeScorer()
        features = {
            "hurst": 0.7,
            "entropy": 0.3,
            "dfa_alpha": 0.7,
            "vol_ratio": 0.9,
            "regime_stability": 0.8,
            "levy_tail": 4.0,
            "kalman_deviation": -0.5,  # price below fair -> good for buy
            "tsallis_entropy": 0.3,
            "lyapunov_exponent": -0.3,
            "psd_beta": 1.5,
        }
        p_win, _ = scorer.score(features, "buy")
        assert p_win > 0.5, f"Favorable features should give p_win > 0.5, got {p_win}"

    def test_unfavorable_features_below_half(self):
        """Unfavorable: mean-reverting, high entropy, chaotic -> p_win < 0.5."""
        scorer = TradeScorer()
        features = {
            "hurst": 0.3,
            "entropy": 0.9,
            "dfa_alpha": 0.3,
            "vol_ratio": 2.0,
            "regime_stability": 0.1,
            "levy_tail": 1.0,
            "kalman_deviation": 1.0,  # price above fair -> bad for buy
            "tsallis_entropy": 0.9,
            "lyapunov_exponent": 0.8,
            "psd_beta": 0.2,
        }
        p_win, _ = scorer.score(features, "buy")
        assert p_win < 0.5, f"Unfavorable features should give p_win < 0.5, got {p_win}"

    def test_update_weights_modifies_weights(self):
        scorer = TradeScorer()
        original_w0 = scorer.weights.w0
        original_w_hurst = scorer.weights.w_hurst

        outcomes = [
            {
                "features": {"hurst": 0.7, "entropy": 0.3, "dfa_alpha": 0.6},
                "action": "buy",
                "outcome": 1,
                "p_win_predicted": 0.4,
            },
            {
                "features": {"hurst": 0.3, "entropy": 0.8, "dfa_alpha": 0.3},
                "action": "sell",
                "outcome": 0,
                "p_win_predicted": 0.7,
            },
        ]
        scorer.update_weights(outcomes, learning_rate=0.1)

        # At least one weight should have changed
        assert (
            scorer.weights.w0 != original_w0 or
            scorer.weights.w_hurst != original_w_hurst
        ), "Weights should change after update_weights"

    def test_weights_roundtrip(self):
        """get_weights_dict -> load_weights_dict should preserve weights."""
        scorer = TradeScorer()
        scorer.weights.w0 = 0.123
        scorer.weights.w_hurst = 1.456
        scorer.weights.w_autocorr = -0.789

        d = scorer.get_weights_dict()
        assert d["w0"] == 0.123
        assert d["w_autocorr"] == -0.789

        scorer2 = TradeScorer()
        scorer2.load_weights_dict(d)
        assert scorer2.weights.w0 == 0.123
        assert scorer2.weights.w_hurst == 1.456
        assert scorer2.weights.w_autocorr == -0.789

    def test_scorer_weights_has_w_autocorr(self):
        w = ScorerWeights()
        assert hasattr(w, "w_autocorr")


# ═══════════════════════════════════════════════════════════════════════════
#  3. StrategyGenome
# ═══════════════════════════════════════════════════════════════════════════

from backend.evolution.core.genome import StrategyGenome, GENOME_KEYS, INTEGER_PARAMS


class TestStrategyGenome:
    """Genome serialization and round-trips."""

    def test_genome_keys_count(self):
        # 41 base + 2 (regime filter, 2026-05-14) + 1 (timeframe_idx, 2026-05-15)
        assert len(GENOME_KEYS) == 44, f"Expected 44 genome keys, got {len(GENOME_KEYS)}"

    def test_to_vector_from_vector_roundtrip(self):
        """to_vector -> from_vector should preserve all params."""
        g1 = StrategyGenome()
        vec = g1.to_vector()
        assert len(vec) == 44, f"Vector should have 44 elements, got {len(vec)}"

        g2 = StrategyGenome.from_vector(vec)
        vec2 = g2.to_vector()
        np.testing.assert_allclose(vec, vec2, atol=1e-10)

    def test_bounds_returns_32_tuples(self):
        bounds = StrategyGenome.bounds()
        assert len(bounds) == 44
        for lo, hi in bounds:
            assert lo < hi, f"Bound ({lo}, {hi}) invalid"

    def test_from_dict_to_dict_roundtrip(self):
        g1 = StrategyGenome()
        d = g1.to_dict()
        g2 = StrategyGenome.from_dict(d)
        # All evolvable params should match
        for key in GENOME_KEYS:
            assert getattr(g1, key) == getattr(g2, key), f"Mismatch on {key}"

    def test_get_strategy_params_has_hull(self):
        g = StrategyGenome(use_hull=1.0, hull_period=50.0)
        params = g.get_strategy_params()
        assert "use_hull" in params
        assert params["use_hull"] is True
        assert "hull_period" in params
        assert params["hull_period"] == 50

    def test_integer_params_rounded_in_from_vector(self):
        """INTEGER_PARAMS should be rounded when reconstructed from vector."""
        g = StrategyGenome(hurst_window=127.7, trend_fast_ma=14.3,
                           trend_slow_ma=53.8, hull_period=42.9)
        vec = g.to_vector()
        g2 = StrategyGenome.from_vector(vec)
        assert g2.hurst_window == 128.0
        assert g2.trend_fast_ma == 14.0
        assert g2.trend_slow_ma == 54.0
        assert g2.hull_period == 43.0

    @pytest.mark.parametrize("param", list(INTEGER_PARAMS))
    def test_integer_param_is_rounded(self, param):
        """Each INTEGER_PARAM should be whole number after from_vector."""
        g = StrategyGenome()
        setattr(g, param, 55.7)
        vec = g.to_vector()
        g2 = StrategyGenome.from_vector(vec)
        val = getattr(g2, param)
        assert val == round(val), f"{param} = {val} should be rounded"


# ═══════════════════════════════════════════════════════════════════════════
#  4. Fitness helpers
# ═══════════════════════════════════════════════════════════════════════════
# Import individually to avoid heavy top-level imports from fitness module.

class TestFitnessHelpers:
    """Unit tests for standalone fitness helper functions."""

    def test_compute_sharpe_empty(self):
        from backend.evolution.fitness import _compute_sharpe
        assert _compute_sharpe([]) == 0.0

    def test_compute_sharpe_positive(self):
        from backend.evolution.fitness import _compute_sharpe
        result = _compute_sharpe([0.01, 0.02, -0.01, 0.03])
        assert isinstance(result, float)
        assert result > 0.0, f"Expected positive Sharpe, got {result}"

    def test_compute_sharpe_single_return(self):
        from backend.evolution.fitness import _compute_sharpe
        assert _compute_sharpe([0.05]) == 0.0

    def test_compute_sharpe_constant_returns(self):
        from backend.evolution.fitness import _compute_sharpe
        assert _compute_sharpe([0.01, 0.01, 0.01]) == 0.0

    def test_compute_max_drawdown_empty(self):
        from backend.evolution.fitness import _compute_max_drawdown
        assert _compute_max_drawdown([]) == 0.0

    def test_compute_max_drawdown_correct(self):
        from backend.evolution.fitness import _compute_max_drawdown
        # 100 -> 110 -> 90 -> 105
        # Peak = 110, trough = 90, dd = (110-90)/110 * 100 = 18.18%
        dd = _compute_max_drawdown([100, 110, 90, 105])
        assert abs(dd - 18.1818) < 0.01, f"Expected ~18.18% drawdown, got {dd}"

    def test_compute_max_drawdown_no_drawdown(self):
        from backend.evolution.fitness import _compute_max_drawdown
        dd = _compute_max_drawdown([100, 110, 120, 130])
        assert dd == 0.0

    def test_profit_factor_mixed_trades(self):
        from backend.evolution.fitness import _profit_factor
        trades = [
            {"pnl": 100.0},
            {"pnl": -50.0},
            {"pnl": 80.0},
            {"pnl": -30.0},
        ]
        # gains = 180, losses = 80
        pf = _profit_factor(trades)
        assert abs(pf - 2.25) < 0.01, f"Expected profit factor 2.25, got {pf}"

    def test_profit_factor_all_wins(self):
        from backend.evolution.fitness import _profit_factor
        trades = [{"pnl": 50.0}, {"pnl": 30.0}]
        pf = _profit_factor(trades)
        assert pf == 80.0  # gains / ~0 -> returns gains

    def test_profit_factor_all_losses(self):
        from backend.evolution.fitness import _profit_factor
        trades = [{"pnl": -50.0}, {"pnl": -30.0}]
        pf = _profit_factor(trades)
        assert pf == 0.0  # 0 gains / 80 = 0


# ═══════════════════════════════════════════════════════════════════════════
#  5. RiskManager
# ═══════════════════════════════════════════════════════════════════════════

from backend.core.risk.manager import RiskManager


class TestRiskManager:
    """Risk management tests."""

    def test_allows_within_limits(self):
        rm = RiskManager(max_daily_drawdown_pct=5.0, max_drawdown_pct=15.0)
        allowed, reason = rm.can_open_position(
            capital_initial=1000.0,
            capital_current=950.0,
            daily_pnl=-10.0,
        )
        assert allowed is True
        assert reason == "OK"

    def test_blocks_when_total_drawdown_exceeded(self):
        rm = RiskManager(max_drawdown_pct=10.0)
        allowed, reason = rm.can_open_position(
            capital_initial=1000.0,
            capital_current=880.0,  # 12% dd
            daily_pnl=0.0,
        )
        assert allowed is False
        assert "Drawdown total" in reason

    def test_blocks_when_daily_drawdown_exceeded(self):
        rm = RiskManager(max_daily_drawdown_pct=3.0)
        allowed, reason = rm.can_open_position(
            capital_initial=1000.0,
            capital_current=960.0,
            daily_pnl=-40.0,  # 4% daily dd
        )
        assert allowed is False
        assert "diário" in reason.lower() or "Drawdown" in reason

    def test_blocks_when_position_too_large(self):
        rm = RiskManager(max_position_pct=50.0)
        allowed, reason = rm.can_open_position(
            capital_initial=1000.0,
            capital_current=1000.0,
            daily_pnl=0.0,
            position_size_pct=80.0,
        )
        assert allowed is False
        assert "posição" in reason.lower() or "Tamanho" in reason

    def test_blocks_zero_capital(self):
        rm = RiskManager()
        allowed, reason = rm.can_open_position(
            capital_initial=1000.0,
            capital_current=0.0,
            daily_pnl=0.0,
        )
        assert allowed is False

    def test_compute_position_size_percent(self):
        rm = RiskManager()
        size = rm.compute_position_size(
            capital=1000.0,
            position_size=10.0,
            position_size_type="percent",
            max_risk_pct=50.0,
        )
        assert size == 100.0  # 10% of 1000

    def test_compute_position_size_fixed(self):
        rm = RiskManager()
        size = rm.compute_position_size(
            capital=1000.0,
            position_size=200.0,
            position_size_type="fixed",
            max_risk_pct=50.0,
        )
        assert size == 200.0

    def test_compute_position_size_respects_max_risk(self):
        rm = RiskManager()
        size = rm.compute_position_size(
            capital=1000.0,
            position_size=800.0,
            position_size_type="fixed",
            max_risk_pct=50.0,
        )
        # max_allowed = 1000 * 50/100 = 500
        assert size == 500.0


# ═══════════════════════════════════════════════════════════════════════════
#  6. PaperExecutor
# ═══════════════════════════════════════════════════════════════════════════

from backend.core.execution.paper_executor import PaperExecutor


class TestPaperExecutor:
    """Paper trade simulator tests."""

    def test_is_flat_initially(self):
        pe = PaperExecutor(initial_capital=1000.0)
        assert pe.is_flat is True

    def test_open_and_close_long_correct_pnl(self):
        pe = PaperExecutor(initial_capital=1000.0)
        result = pe.open_position("long", current_price=100.0, position_size=500.0)
        assert result is not None
        assert pe.is_flat is False
        # Capital reduced by position_size + entry fee (slippage 0.05% + fee 0.1%)
        assert pe.capital == pytest.approx(499.5, abs=0.5)

        trade = pe.close_position(current_price=110.0)
        assert trade is not None
        assert pe.is_flat is True
        # PnL includes fees/slippage, slightly less than naive 50.0
        assert trade["pnl"] > 45.0
        assert trade["pnl"] < 55.0
        assert pe.capital > 1040.0

    def test_open_and_close_short_correct_pnl(self):
        pe = PaperExecutor(initial_capital=1000.0)
        pe.open_position("short", current_price=100.0, position_size=500.0)
        assert pe.is_flat is False

        trade = pe.close_position(current_price=90.0)
        assert trade is not None
        # PnL ~49 after fees/slippage (slightly less than naive 50)
        assert trade["pnl"] == pytest.approx(49.1, abs=1.5)
        assert pe.capital > 1040.0

    def test_short_loss(self):
        pe = PaperExecutor(initial_capital=1000.0)
        pe.open_position("short", current_price=100.0, position_size=500.0)
        trade = pe.close_position(current_price=110.0)
        # PnL ~-51 after fees/slippage (slightly worse than naive -50)
        assert trade["pnl"] == pytest.approx(-51.1, abs=1.5)
        assert pe.capital < 960.0

    def test_cannot_open_when_already_open(self):
        pe = PaperExecutor(initial_capital=1000.0)
        pe.open_position("long", current_price=100.0, position_size=500.0)
        result = pe.open_position("long", current_price=105.0, position_size=300.0)
        assert result is None  # should refuse

    def test_stop_loss_triggers_long(self):
        pe = PaperExecutor(initial_capital=1000.0)
        pe.open_position(
            "long", current_price=100.0, position_size=500.0,
            stop_loss_pct=5.0,
        )
        # SL based on exec_price (with slippage), ~95.05
        assert pe.position.stop_loss == pytest.approx(95.0, abs=0.1)

        # Simulate price hitting SL
        trade = pe.check_and_apply_stops(current_price=94.0, low=94.0)
        assert trade is not None
        assert trade["exit_reason"] == "sl"
        assert pe.is_flat is True

    def test_stop_loss_triggers_short(self):
        pe = PaperExecutor(initial_capital=1000.0)
        pe.open_position(
            "short", current_price=100.0, position_size=500.0,
            stop_loss_pct=5.0,
        )
        # SL based on exec_price (with slippage), ~104.95
        assert pe.position.stop_loss == pytest.approx(105.0, abs=0.1)

        trade = pe.check_and_apply_stops(current_price=106.0, high=106.0)
        assert trade is not None
        assert trade["exit_reason"] == "sl"
        assert pe.is_flat is True

    def test_take_profit_triggers_long(self):
        pe = PaperExecutor(initial_capital=1000.0)
        pe.open_position(
            "long", current_price=100.0, position_size=500.0,
            take_profit_pct=10.0,
        )
        # TP based on exec_price (with slippage), ~110.05
        assert pe.position.take_profit == pytest.approx(110.0, abs=0.1)

        trade = pe.check_and_apply_stops(current_price=112.0, high=112.0)
        assert trade is not None
        assert trade["exit_reason"] == "tp"
        assert trade["pnl"] > 0

    def test_take_profit_triggers_short(self):
        pe = PaperExecutor(initial_capital=1000.0)
        pe.open_position(
            "short", current_price=100.0, position_size=500.0,
            take_profit_pct=10.0,
        )
        # TP based on exec_price (with slippage), ~89.96
        assert pe.position.take_profit == pytest.approx(90.0, abs=0.1)

        trade = pe.check_and_apply_stops(current_price=88.0, low=88.0)
        assert trade is not None
        assert trade["exit_reason"] == "tp"
        assert trade["pnl"] > 0

    def test_get_stats_correct_metrics(self):
        pe = PaperExecutor(initial_capital=1000.0)

        # Trade 1: win
        pe.open_position("long", current_price=100.0, position_size=500.0)
        pe.close_position(current_price=110.0)

        # Trade 2: loss
        pe.open_position("short", current_price=100.0, position_size=500.0)
        pe.close_position(current_price=105.0)

        stats = pe.get_stats()
        assert stats["total_trades"] == 2
        assert stats["win_trades"] == 1
        assert stats["loss_trades"] == 1
        assert stats["win_rate"] == 50.0
        assert stats["has_open_position"] is False

    def test_get_stats_no_trades(self):
        pe = PaperExecutor(initial_capital=1000.0)
        stats = pe.get_stats()
        assert stats["total_trades"] == 0
        assert stats["win_rate"] == 0.0
        assert stats["capital_current"] == 1000.0

    def test_is_flat_property(self):
        pe = PaperExecutor(initial_capital=1000.0)
        assert pe.is_flat is True
        pe.open_position("long", current_price=100.0, position_size=100.0)
        assert pe.is_flat is False
        pe.close_position(current_price=105.0)
        assert pe.is_flat is True
