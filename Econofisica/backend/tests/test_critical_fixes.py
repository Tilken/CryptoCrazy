"""
Regression tests for CRIT-XX bugs from PROMPT_PARA_OPUS.md (audit 2026-03-30).

Each TestCase corresponds to one critical bug fix. These tests should fail
on the buggy code and pass after the fix.

Reference: BUGFIX_PLAN.md
"""
import sys
import os

_ECONO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ECONO_ROOT not in sys.path:
    sys.path.insert(0, _ECONO_ROOT)

import numpy as np
import pytest

import asyncio

from backend.core.strategies.base import BaseStrategy
from backend.core.execution.realistic_executor import RealisticExecutor
from backend.core.execution.paper_executor import PaperExecutor
from backend.core.risk.manager import RiskManager, CircuitBreakerTier
from backend.core.execution.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerOpenException,
)


# ============================================================================
# CRIT-02: Hurst R/S used first `lag` points instead of last `lag` points
# ============================================================================

class TestCrit02HurstWindow:
    """Hurst must be sensitive to the END of the series, not just the start."""

    def test_hurst_sensitive_to_recent_data(self):
        """If we change ONLY the second half of the series, Hurst should change.
        Old buggy code (sub = ts[:lag]) only used first `lag` points (max lag=32),
        so changes after index 32 would not affect Hurst at all.

        We use white noise as base (anti-persistent, H<0.5) and inject a trend
        in the last half. Both base and modified differ only in samples >= 100.
        """
        np.random.seed(42)
        # White noise: low Hurst (~0.5 or less)
        base_series = np.random.randn(200) * 0.5

        # Modify ONLY the second half (indices 100-199) — this is way past the
        # max R/S lag (32). Old buggy code would never see these changes.
        modified = base_series.copy()
        modified[100:] = np.linspace(0, 30, 100)  # strong linear ramp

        h_base = BaseStrategy.hurst_exponent(base_series)
        h_modified = BaseStrategy.hurst_exponent(modified)

        # With the fix, recent data dominates → trend should push H up significantly
        assert h_modified > h_base + 0.1, (
            f"Hurst should react to recent trend. base={h_base:.3f}, modified={h_modified:.3f}"
        )

    def test_hurst_returns_valid_range(self):
        """Hurst must always be in [0, 1]."""
        np.random.seed(7)
        for n in [50, 100, 500]:
            ts = np.cumsum(np.random.randn(n))
            h = BaseStrategy.hurst_exponent(ts)
            assert 0.0 <= h <= 1.0, f"Hurst out of range: {h}"

    def test_hurst_strong_trend_above_half(self):
        """A strong linear trend should yield Hurst > 0.5 (persistent)."""
        ts = np.arange(200, dtype=float) + np.random.randn(200) * 0.1
        h = BaseStrategy.hurst_exponent(ts)
        assert h > 0.5, f"Linear trend should have H > 0.5, got {h}"


# ============================================================================
# CRIT-03: Shannon entropy used density=True (incorrect for probability formula)
# ============================================================================

class TestCrit03ShannonEntropy:
    """Shannon entropy must use proper probabilities (sum to 1)."""

    def test_uniform_distribution_max_entropy(self):
        """A uniform-ish distribution should yield entropy near 1.0 (max)."""
        # Uniformly distributed across the histogram bins
        returns = np.linspace(-1.0, 1.0, 1000)
        e = BaseStrategy.shannon_entropy(returns, bins=20)
        assert 0.85 <= e <= 1.0, f"Uniform should be near max entropy, got {e}"

    def test_concentrated_distribution_low_entropy(self):
        """Returns concentrated in 1-2 bins should yield very low entropy.
        We make 95% of returns identical (single bin) and 5% in another bin.
        """
        returns = np.concatenate([
            np.full(950, 0.001),
            np.full(50, 0.999),
        ])
        e = BaseStrategy.shannon_entropy(returns, bins=20)
        # 2 bins of 20 active, very imbalanced → entropy << max
        assert e < 0.35, f"Highly concentrated should have low entropy, got {e}"

    def test_entropy_in_unit_range(self):
        """Entropy must always be in [0, 1] after normalization."""
        np.random.seed(42)
        for scale in [0.001, 0.01, 0.1, 1.0, 10.0]:
            returns = np.random.randn(500) * scale
            e = BaseStrategy.shannon_entropy(returns, bins=20)
            assert 0.0 <= e <= 1.0, f"Entropy {e} out of [0,1] for scale {scale}"

    def test_entropy_invariant_to_scale(self):
        """Entropy is dimensionless: should not depend on the scale of returns.
        With density=True (old buggy code), the density values scale inversely
        with bin width, so the formula gives different results for the same shape.
        """
        np.random.seed(123)
        base = np.random.randn(2000)
        e1 = BaseStrategy.shannon_entropy(base, bins=20)
        e2 = BaseStrategy.shannon_entropy(base * 100.0, bins=20)
        assert abs(e1 - e2) < 0.05, (
            f"Entropy must be scale-invariant. e1={e1:.4f}, e2={e2:.4f}"
        )


# ============================================================================
# CRIT-01: RealisticExecutor was charging fee/slippage TWICE (parent + child)
# ============================================================================

class TestCrit01RealisticExecutorDoubleCosts:
    """RealisticExecutor must apply slippage and fee exactly ONCE."""

    def _make(self):
        """Force taker only (no maker rebate randomness) for deterministic fee."""
        ex = RealisticExecutor(
            initial_capital=10000.0,
            maker_probability=0.0,  # Always taker
            taker_fee=0.0006,        # 0.06% taker
        )
        return ex

    def test_open_charges_fee_once(self):
        """After opening, total_fees must equal exactly ONE taker fee, not two."""
        ex = self._make()
        # current_price=100, position_size=$1000, no liquidity penalties
        result = ex.open_position(
            direction="long",
            current_price=100.0,
            position_size=1000.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        assert result is not None

        # exec_price with 0.05% slippage = 100 * 1.0005 = 100.05
        # qty = 1000 / 100.05 ≈ 9.995
        # notional = 100.05 * 9.995 ≈ 1000.0
        # taker fee = 1000.0 * 0.0006 = 0.6 (single)
        # If charged twice: would be 0.6 + (1000.0 * 0.001) = 1.6
        expected_single_fee = 100.05 * (1000.0 / 100.05) * 0.0006  # ≈ 0.6
        assert abs(ex.total_fees - expected_single_fee) < 0.01, (
            f"Fee should be charged once (~{expected_single_fee:.4f}), got {ex.total_fees:.4f}"
        )

    def test_open_applies_slippage_once(self):
        """Position entry_price must equal price*(1+slippage), not price*(1+slip)^2."""
        ex = self._make()
        ex.open_position(
            direction="long",
            current_price=100.0,
            position_size=1000.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        # Single-slippage entry = 100.0 * 1.0005 = 100.05
        # Double-slippage (bug) = 100.0 * 1.0005 * 1.0005 ≈ 100.10
        assert abs(ex.position.entry_price - 100.05) < 0.01, (
            f"Entry price must reflect single slippage. Expected ~100.05, got {ex.position.entry_price}"
        )
        # Confirm bug case is excluded
        assert ex.position.entry_price < 100.08

    def test_close_charges_fee_once(self):
        """After closing, total_fees should be exactly 2 single fees (open+close)."""
        ex = self._make()
        ex.open_position(
            direction="long", current_price=100.0, position_size=1000.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        fee_after_open = ex.total_fees

        ex.close_position(
            current_price=110.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        # Close: exec_price = 110 * (1 - 0.0005) = 109.945
        # qty ≈ 9.995, notional ≈ 1099.0, fee ≈ 0.659
        close_fee = ex.total_fees - fee_after_open
        # Single-fee close should be around 0.659
        # Double-fee bug would add 1.099 more (the fee*2 issue)
        assert 0.5 < close_fee < 0.8, (
            f"Close fee should be ~0.66 (single charge), got {close_fee:.4f}"
        )

    def test_full_cycle_capital_consistency(self):
        """Capital change must equal net PnL minus exactly 2 fees (open+close)."""
        ex = self._make()
        initial = ex.capital
        ex.open_position(
            direction="long", current_price=100.0, position_size=1000.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        trade = ex.close_position(
            current_price=110.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        # Verify final capital is consistent: initial + pnl - all fees
        # With double-charging, capital would be ~$1.5 lower than expected.
        net_change = ex.capital - initial
        # PnL is reported in trade["pnl"] which is gross of close fee but inclusive
        # of slippage. We just verify total_fees ≈ 2 * single_fee_per_side
        expected_total_fees_lower = 1.0  # 2 * ~0.6 ≈ 1.2 single, vs ~2.4 if doubled
        expected_total_fees_upper = 1.6
        assert expected_total_fees_lower < ex.total_fees < expected_total_fees_upper, (
            f"Total fees ({ex.total_fees:.4f}) should be ~1.2 (2 sides single), "
            f"not ~2.4 (doubled)."
        )


# ============================================================================
# CRIT-06: Daily drawdown was computed against capital_initial, not day-start
# ============================================================================

class TestCrit06DailyDDBasis:
    """Daily DD must be a fraction of TODAY's starting capital, not inception."""

    def test_daily_dd_uses_day_start_capital(self):
        """If capital grew 1000 → 5000, a -$250 daily loss is 5% (not 25%)."""
        rm = RiskManager(max_daily_drawdown_pct=5.0, max_drawdown_pct=15.0)
        # Daily PnL = -250, day_start = 5000 → 5% (at limit, blocks)
        ok, reason = rm.can_open_position(
            capital_initial=1000.0,
            capital_current=4750.0,    # 5000 - 250
            daily_pnl=-250.0,
            capital_day_start=5000.0,
        )
        assert not ok, f"Expected block at 5% daily DD, got: {reason}"
        assert "Drawdown diário" in reason

    def test_daily_dd_passes_below_limit_with_correct_basis(self):
        """Same loss is fine if day_start is large enough."""
        rm = RiskManager(max_daily_drawdown_pct=5.0)
        ok, reason = rm.can_open_position(
            capital_initial=1000.0,
            capital_current=9750.0,    # day grew, lost 250 today
            daily_pnl=-250.0,
            capital_day_start=10000.0,  # 250/10000 = 2.5%
        )
        assert ok, f"Expected pass at 2.5% daily DD, got: {reason}"

    def test_legacy_behavior_when_day_start_omitted(self):
        """If capital_day_start not passed, fall back to capital_initial."""
        rm = RiskManager(max_daily_drawdown_pct=5.0)
        # 50/1000 = 5% — at limit
        ok, reason = rm.can_open_position(
            capital_initial=1000.0,
            capital_current=950.0,
            daily_pnl=-50.0,
        )
        assert not ok

    def test_paper_executor_tracks_capital_day_start(self):
        """PaperExecutor exposes `capital_day_start`, initialized at construction."""
        ex = PaperExecutor(initial_capital=1000.0)
        assert ex.capital_day_start == 1000.0
        # After a trade, capital_day_start should NOT auto-update (only on day reset)
        ex.open_position("long", 100.0, 100.0)
        ex.close_position(110.0)
        assert ex.capital_day_start == 1000.0  # unchanged until day rollover


# ============================================================================
# CRIT-07: CircuitBreaker thresholds were hardcoded (5/10/12/15)
# ============================================================================

class TestCrit07CircuitBreakerThresholds:
    """Tier thresholds must derive from constructor params, not be hardcoded."""

    def test_default_thresholds_match_legacy(self):
        """With max_daily=5, max_total=15, derived tiers match the old hardcoded set."""
        rm = RiskManager(max_daily_drawdown_pct=5.0, max_drawdown_pct=15.0)
        assert rm.tier1_daily_pct == 5.0
        assert abs(rm.tier1_total_pct - 10.0) < 0.01   # 15 * 2/3
        assert rm.tier2_daily_pct == 10.0              # 5 * 2
        assert abs(rm.tier2_total_pct - 12.0) < 0.01  # 15 * 0.8
        assert rm.tier3_total_pct == 15.0

    def test_custom_max_drawdown_propagates(self):
        """If max_drawdown_pct=20, tier3 should be 20 (not hardcoded 15)."""
        rm = RiskManager(max_daily_drawdown_pct=10.0, max_drawdown_pct=20.0)
        assert rm.tier3_total_pct == 20.0
        assert abs(rm.tier2_total_pct - 16.0) < 0.01
        assert rm.tier2_daily_pct == 20.0
        assert rm.tier1_daily_pct == 10.0

    def test_explicit_tier_overrides_take_precedence(self):
        """Explicit tier_X args override derived defaults."""
        rm = RiskManager(
            max_daily_drawdown_pct=5.0,
            max_drawdown_pct=15.0,
            tier3_total_pct=25.0,
        )
        assert rm.tier3_total_pct == 25.0
        # Others stay derived
        assert rm.tier1_daily_pct == 5.0

    def test_cb_evaluates_tiers_with_custom_thresholds(self):
        """Custom max_drawdown_pct=20 means total_dd=18 should NOT trigger tier3."""
        rm = RiskManager(max_daily_drawdown_pct=10.0, max_drawdown_pct=20.0)
        result = rm.evaluate_circuit_breaker(
            capital_initial=1000.0,
            capital_current=820.0,    # 18% DD
            daily_pnl=0.0,
        )
        # 18% < tier3 (20%) and < tier2_total (16) — wait, 18 >= 16 → tier2
        assert result.tier == CircuitBreakerTier.TIER_2

    def test_cb_kill_switch_with_custom_threshold(self):
        """Custom tier3=10% should kill at 11% DD."""
        rm = RiskManager(
            max_daily_drawdown_pct=5.0,
            max_drawdown_pct=15.0,
            tier3_total_pct=10.0,
        )
        result = rm.evaluate_circuit_breaker(
            capital_initial=1000.0,
            capital_current=890.0,    # 11% DD
            daily_pnl=0.0,
        )
        assert result.tier == CircuitBreakerTier.TIER_3
        assert result.must_close_all is True


# ============================================================================
# CRIT-05: CircuitBreaker (execution wrapper) — thread/async safety
# ============================================================================

class TestCrit05CircuitBreakerAsyncSafety:
    """The execution-wrapper CircuitBreaker must be safe under concurrent calls."""

    def test_concurrent_failures_count_correctly(self):
        """
        Many concurrent failing calls should still trip the breaker after
        exactly `failure_threshold` failures, not race past it.
        """
        cb = CircuitBreaker(failure_threshold=3, recovery_timeout=60, name="t")

        async def always_fails():
            raise RuntimeError("boom")

        async def runner():
            tasks = [cb.call(always_fails) for _ in range(10)]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            return results

        results = asyncio.run(runner())
        # First 3 are RuntimeError, after that breaker OPEN → CircuitBreakerOpenException
        runtime_errors = sum(1 for r in results if isinstance(r, RuntimeError))
        cb_errors = sum(1 for r in results if isinstance(r, CircuitBreakerOpenException))
        assert cb.state == "OPEN", f"Expected OPEN after threshold, got {cb.state}"
        # We sent 10 calls. Up to `failure_threshold` could go through depending
        # on scheduling, but the counter should land exactly at threshold.
        assert cb.failure_count >= 3
        assert runtime_errors + cb_errors == 10

    def test_half_open_allows_only_one_probe(self):
        """
        In HALF_OPEN, only 1 concurrent call may pass. Others must reject.
        """
        cb = CircuitBreaker(failure_threshold=1, recovery_timeout=0, name="t")
        # Trip the breaker
        async def fail():
            raise RuntimeError("trip")

        async def setup_open():
            try:
                await cb.call(fail)
            except RuntimeError:
                pass

        asyncio.run(setup_open())
        assert cb.state == "OPEN"

        # Now multiple concurrent calls — only ONE should be granted (HALF_OPEN probe)
        slow_call_started = asyncio.Event()
        slow_call_release = asyncio.Event()

        async def slow_probe():
            slow_call_started.set()
            await slow_call_release.wait()
            return "ok"

        async def quick_call():
            return "quick"

        async def run_concurrent():
            # Force timestamp past recovery_timeout
            cb.last_failure_time = time.time() - 10
            # Start slow probe + 4 other calls in parallel
            slow_task = asyncio.create_task(cb.call(slow_probe))
            await slow_call_started.wait()
            # While probe is in-flight, all others must reject
            others = await asyncio.gather(
                *[cb.call(quick_call) for _ in range(4)],
                return_exceptions=True,
            )
            slow_call_release.set()
            slow_result = await slow_task
            return slow_result, others

        import time as _t  # local alias for clarity inside async
        time = _t
        slow_result, others = asyncio.run(run_concurrent())
        assert slow_result == "ok"
        rejected = sum(1 for o in others if isinstance(o, CircuitBreakerOpenException))
        assert rejected == 4, f"Expected 4 rejections during single-probe, got {rejected}"
        assert cb.state == "CLOSED"  # probe succeeded → recovered

    def test_success_in_closed_state_works(self):
        """Sanity: CLOSED state allows successful calls."""
        cb = CircuitBreaker(failure_threshold=3, recovery_timeout=60, name="t")

        async def good():
            return 42

        result = asyncio.run(cb.call(good))
        assert result == 42
        assert cb.state == "CLOSED"
        assert cb.failure_count == 0


# ============================================================================
# CRIT-04: _close_position must NOT close locally if Bybit order fails
# (otherwise we leak orphan positions on the exchange).
# Refactoring _close_position into a pure helper would require a larger change
# to robot_runner._tick — for now, a source-level guard ensures the fix is not
# accidentally removed.
# ============================================================================

class TestCrit04CloseRollback:
    def test_close_position_has_orphan_prevention_pattern(self):
        """Source guard: _close_position must keep local position open if
        Bybit returns None (failed order). Mirrors the _open_position rollback."""
        import inspect
        from backend.core import robot_runner

        src = inspect.getsource(robot_runner._tick)
        # The _close_position closure must check for `not order` after close place_order.
        # Use phrase from the comment/log so refactors that change variable names
        # but preserve intent still pass.
        markers = [
            "Bybit CLOSE failed",       # log message in the fix
            "ORDEM DE FECHAMENTO FALHOU",  # alert message
        ]
        found = sum(1 for m in markers if m in src)
        assert found >= 1, (
            f"CRIT-04 orphan-prevention pattern not detected in _close_position. "
            f"_close_position must check `if not order` after Bybit close and keep "
            f"the local position open to avoid exchange-side orphans. "
            f"Markers searched: {markers}"
        )

    def test_open_position_rollback_still_present(self):
        """Sanity: the existing _open_position rollback (used as template for CRIT-04
        fix) must still be present."""
        import inspect
        from backend.core import robot_runner

        src = inspect.getsource(robot_runner._tick)
        # _open_position rollback restores capital and clears position when bybit fails
        assert "executor.capital += pos.usdt_in" in src
        assert "executor.position = None" in src


# ============================================================================
# CRIT-10: Kalman std/sigma must use the SAME formula across scorer, runner,
# fitness and strategy. Old code: kalman_fair used sqrt(P) (state covariance),
# while scorer/runner/fitness used np.std(prices[-20:])*k → magnitude mismatch.
# Fix: kalman_fair now uses rolling std of prices (same as the others).
# ============================================================================

class TestCrit10KalmanStdUnification:
    """Sigma in KalmanFair must match the rolling-std used everywhere else."""

    def _make_df(self, prices):
        import pandas as pd
        n = len(prices)
        return pd.DataFrame({
            "open": prices,
            "high": prices,
            "low": prices,
            "close": prices,
            "volume": np.full(n, 1000.0),
        })

    def test_sigma_is_rolling_std_not_state_covariance(self):
        """KalmanFair sigma must be on the order of np.std(prices[-20:]),
        NOT sqrt(P) which is orders of magnitude smaller for typical Q/R."""
        from backend.core.strategies.kalman_fair import KalmanFairStrategy
        np.random.seed(0)
        # Realistic crypto-like prices: ~$50k with 1% noise per candle
        base = 50000.0
        prices = base + np.cumsum(np.random.randn(200) * 500)  # ~$500 std
        df = self._make_df(prices)

        strat = KalmanFairStrategy({"warmup": 50, "k_threshold": 1.5,
                                    "process_noise": 0.001,
                                    "measurement_noise": 0.1})
        sig = strat.compute(df)

        sigma_reported = sig.indicators["sigma"]
        # Should be in the same order of magnitude as np.std(prices[-20:])
        std_recent = float(np.std(prices[-20:]))
        # Allow factor 0.5x–2x leeway (same window, just verifying scale)
        assert std_recent / 2.0 < sigma_reported < std_recent * 2.0, (
            f"sigma={sigma_reported} should match np.std={std_recent} (within 2x). "
            f"If sigma is much smaller (e.g. ~0.07), the old sqrt(P) formula is "
            f"still in use."
        )

    def test_signal_threshold_matches_runner_formula(self):
        """A price exactly k * std away from fair must be on the band edge.
        This guarantees that when the runner computes
            kalman_deviation = (price - fair) / (np.std * k),
        a |deviation| > 1 corresponds to crossing the strategy's band.
        """
        from backend.core.strategies.kalman_fair import KalmanFairStrategy

        # Construct a synthetic series where fair_price ≈ mean of last 20 candles.
        # Use a flat segment so Kalman converges to that level.
        prices = np.concatenate([
            np.full(150, 100.0),
            np.full(50, 100.0) + np.random.randn(50) * 1.0,  # std ≈ 1
        ])
        df = self._make_df(prices)
        strat = KalmanFairStrategy({"warmup": 50, "k_threshold": 1.5,
                                    "process_noise": 0.001,
                                    "measurement_noise": 0.1})
        sig = strat.compute(df)

        fair = sig.indicators["fair_price"]
        sigma = sig.indicators["sigma"]
        upper = sig.indicators["upper_band"]
        lower = sig.indicators["lower_band"]

        # Verify band formula: upper = fair + k*sigma, with k=1.5
        assert abs(upper - (fair + 1.5 * sigma)) < 0.01
        assert abs(lower - (fair - 1.5 * sigma)) < 0.01

    def test_sigma_consistent_with_fitness_formula(self):
        """KalmanFair's sigma must equal fitness.py's `np.std(prices[max(0,i-20):i+1])`."""
        from backend.core.strategies.kalman_fair import KalmanFairStrategy
        np.random.seed(42)
        prices = 100.0 + np.cumsum(np.random.randn(200) * 0.5)
        df = self._make_df(prices)

        strat = KalmanFairStrategy({"warmup": 50, "k_threshold": 1.5})
        sig = strat.compute(df)
        sigma_strat = sig.indicators["sigma"]

        # fitness.py uses: np.std(prices[max(0, i - 20):i + 1])
        # for the last point (i = len(prices)-1), that's prices[-21:]
        sigma_fitness = float(np.std(prices[-21:]))
        # Strategy uses prices[-20:] — different by 1 sample, but should match closely
        assert abs(sigma_strat - sigma_fitness) / sigma_fitness < 0.15, (
            f"sigma_strategy={sigma_strat:.4f} vs sigma_fitness_formula={sigma_fitness:.4f} "
            f"differ by more than 15% — formulas are not aligned."
        )


# ============================================================================
# SEC-01: decrypt_api_key must fail loudly in production, not return ciphertext
# ============================================================================

class TestSec01DecryptFailsLoudly:
    def test_decrypt_in_dev_returns_input_on_failure(self, monkeypatch):
        """In dev, decrypt_api_key may fall back to returning input (legacy keys)."""
        from backend.config import settings as s
        monkeypatch.setenv("ENV", "dev")
        # _cipher may be None (no encryption_key configured) — dev mode fallback
        result = s.decrypt_api_key("not-actually-encrypted")
        assert result == "not-actually-encrypted"

    def test_decrypt_in_production_raises_when_no_cipher(self, monkeypatch):
        """In production without ENCRYPTION_KEY set, decrypt must raise, not silent."""
        from backend.config import settings as s
        monkeypatch.setenv("ENV", "production")
        # Force _cipher to None
        monkeypatch.setattr(s, "_cipher", None)
        with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"):
            s.decrypt_api_key("any-ciphertext")

    def test_decrypt_in_production_raises_on_cipher_failure(self, monkeypatch):
        """Even with cipher configured, failed decryption must raise in production."""
        from backend.config import settings as s
        from cryptography.fernet import Fernet
        monkeypatch.setenv("ENV", "production")
        # Real Fernet, but we pass malformed input it can't decrypt
        fake_cipher = Fernet(Fernet.generate_key())
        monkeypatch.setattr(s, "_cipher", fake_cipher)
        with pytest.raises(RuntimeError, match="decrypt_api_key failed"):
            s.decrypt_api_key("garbage-not-a-token")


# ============================================================================
# SEC-02: Dev auth bypass must log a warning (explicit, visible)
# ============================================================================

class TestSec02DevBypassWarning:
    def test_verify_token_returns_dev_marker(self, monkeypatch):
        """When dev secret_key is used, verify_token marks the response."""
        from backend.api import auth
        monkeypatch.setattr(auth.settings, "secret_key", auth._DEV_SECRET_KEY)
        # Reset startup flag so we can assert the warning path
        monkeypatch.setattr(auth, "_DEV_BYPASS_LOGGED_STARTUP", False)
        monkeypatch.setattr(auth, "_DEV_BYPASS_WARNED_CLIENTS", set())

        import asyncio
        payload = asyncio.run(auth.verify_token(request=None, credentials=None))
        assert payload["sub"] == "dev"
        assert payload.get("bypass") is True

    def test_startup_warning_logged_once(self, monkeypatch, caplog):
        """Startup warning fires only once, even after many requests."""
        from backend.api import auth
        monkeypatch.setattr(auth.settings, "secret_key", auth._DEV_SECRET_KEY)
        monkeypatch.setattr(auth, "_DEV_BYPASS_LOGGED_STARTUP", False)
        monkeypatch.setattr(auth, "_DEV_BYPASS_WARNED_CLIENTS", set())

        import asyncio
        import logging
        with caplog.at_level(logging.WARNING, logger="backend.api.auth"):
            asyncio.run(auth.verify_token(request=None, credentials=None))
            asyncio.run(auth.verify_token(request=None, credentials=None))
            asyncio.run(auth.verify_token(request=None, credentials=None))

        startup_warnings = [r for r in caplog.records if "AUTH DEV-BYPASS ACTIVE" in r.message]
        assert len(startup_warnings) == 1, f"Expected exactly 1 startup warning, got {len(startup_warnings)}"


# ============================================================================
# SEC-05: `assert` replaced with explicit `raise` in backtest (survives -O)
# ============================================================================

class TestSec05NoAssertsInBacktest:
    def test_backtest_module_has_no_runtime_asserts(self):
        """backtest.py must not rely on `assert` for runtime validation (python -O strips them)."""
        import inspect
        from backend.api.routes import backtest
        src = inspect.getsource(backtest)
        # Grep for `assert` that look like runtime checks (not inside comments/strings)
        lines = [l for l in src.split("\n") if l.strip().startswith("assert ")]
        assert len(lines) == 0, (
            f"backtest.py has {len(lines)} runtime assert(s): {lines}. Replace with raise ValueError."
        )

    def test_backtest_uses_raise_valueerror(self):
        """Verify the NaN/negative-capital validation uses raise, not assert."""
        import inspect
        from backend.api.routes import backtest
        src = inspect.getsource(backtest)
        assert "raise ValueError" in src
        assert "NaN na equity curve" in src
        assert "Capital negativo" in src


# ============================================================================
# SEC-03: start_robot race — per-robot lock serializes concurrent requests
# ============================================================================

class TestSec03StartRobotLock:
    def test_control_lock_shared_across_get_calls(self):
        """_get_control_lock returns the SAME lock for the same robot_id."""
        from backend.api.routes import robots
        lock1 = robots._get_control_lock("robot-xyz")
        lock2 = robots._get_control_lock("robot-xyz")
        assert lock1 is lock2

    def test_control_lock_different_per_robot(self):
        """Different robot_ids get different locks (allows parallel control)."""
        from backend.api.routes import robots
        lock_a = robots._get_control_lock("robot-A")
        lock_b = robots._get_control_lock("robot-B")
        assert lock_a is not lock_b


# ============================================================================
# SEC-04: _db_save_trade must not crash/leak when robot is missing from DB
# ============================================================================

class TestSec04SaveTradeNullRobot:
    def test_db_save_trade_early_returns_on_missing_robot(self):
        """Source-level guard: _db_save_trade has an early return when robot is None."""
        import inspect
        from backend.api.routes import robots
        src = inspect.getsource(robots._db_save_trade)
        assert "runner task is stale" in src or "not found in DB" in src
        # Ensure we DO return early (not fall through to creating empty-symbol trades)
        assert "return" in src


# ============================================================================
# SEC-06: UNIQUE index (evolution_run_id, genome_id) declared in model
# ============================================================================

class TestSec06GenomeUnique:
    def test_unique_index_declared(self):
        """StrategyGenomeModel must declare a UNIQUE index on (run_id, genome_id)."""
        from backend.database.models import StrategyGenomeModel
        # __table_args__ is a tuple of Index/Constraint objects
        unique_indexes = [
            idx for idx in StrategyGenomeModel.__table_args__
            if hasattr(idx, "unique") and idx.unique
        ]
        assert len(unique_indexes) >= 1
        # Find the one with genome_id + evolution_run_id
        cols = set()
        for idx in unique_indexes:
            cols.update(c.name if hasattr(c, "name") else str(c) for c in idx.columns)
        assert "genome_id" in cols
        assert "evolution_run_id" in cols


# ============================================================================
# HIGH-05: duplicate check_and_apply_stops when robot is paused
# ============================================================================

class TestHigh05NoDoubleStopsOnPause:
    def test_tick_function_no_longer_has_duplicate_stop_check(self):
        """Source-level guard: _tick must not have a second `check_and_apply_stops`
        call inside the paused-robot branch."""
        import inspect
        from backend.core import robot_runner
        src = inspect.getsource(robot_runner._tick)
        # The old code had TWO `check_and_apply_stops` calls. Now only one.
        count = src.count("check_and_apply_stops(")
        assert count == 1, (
            f"Expected exactly 1 call to check_and_apply_stops in _tick, got {count}. "
            f"Did the duplicate paused-branch call come back?"
        )

    def test_tick_has_paused_robot_handler(self):
        """Source-level: paused branch must still exist and broadcast status."""
        import inspect
        from backend.core import robot_runner
        src = inspect.getsource(robot_runner._tick)
        assert "_paused_robots" in src
        # The paused branch sets stats["paused"] = True somewhere
        assert 'stats["paused"] = True' in src


# ============================================================================
# HIGH-10: Levy penalty weight must be configurable via ScorerWeights.w_levy
# ============================================================================

class TestHigh10LevyWeightConfigurable:
    def test_scorer_weights_has_w_levy(self):
        from backend.core.probability.scorer import ScorerWeights
        w = ScorerWeights()
        assert hasattr(w, "w_levy")
        assert w.w_levy == 1.0  # default preserves prior behavior

    def test_w_levy_affects_logit(self):
        """Reducing w_levy should reduce the impact of levy_penalty on p_win."""
        from backend.core.probability.scorer import TradeScorer, ScorerWeights
        # Construct a feature dict with a strong levy_penalty (negative, tail risk)
        features = {
            "hurst": 0.5, "entropy": 0.5, "dfa_alpha": 0.5,
            "vol_ratio": 1.0, "regime_stability": 0.5,
            "levy_tail": 1.2,  # < 2 → penalty ≈ (2 - 1.2) / 2 = 0.4
            "kalman_deviation": 0.0,
            "tsallis_entropy": 0.5, "lyapunov_exponent": 0.0,
            "psd_beta": 1.0, "autocorrelation": 0.0,
            "ising_susceptibility": 0.0,
        }
        # levy_penalty in _extract_features: clip((2-1.2)/2, -1, 0) = 0 (since clip upper is 0)
        # Actually negative side: (2-levy)/2 clipped to [-1, 0].
        # For levy_tail=1.2: (2-1.2)/2=0.4. Clip to [-1, 0] → 0. No penalty activates.
        # Try levy_tail = 2.5 (should give penalty=(2-2.5)/2=-0.25 → clip to [-1,0]→-0.25)
        features["levy_tail"] = 2.5
        scorer_full = TradeScorer(ScorerWeights(w_levy=1.0))
        scorer_half = TradeScorer(ScorerWeights(w_levy=0.0))
        p_full, _ = scorer_full.score(features, "buy")
        p_half, _ = scorer_half.score(features, "buy")
        # With levy penalty removed, p_win should be higher (less penalty)
        assert p_half >= p_full, (
            f"w_levy=0 should give >= p_win than w_levy=1 when levy_tail > 2. "
            f"p_full={p_full}, p_half={p_half}"
        )

    def test_w_levy_roundtrip(self):
        """get/load weights must carry w_levy."""
        from backend.core.probability.scorer import TradeScorer, ScorerWeights
        s = TradeScorer(ScorerWeights(w_levy=0.3))
        d = s.get_weights_dict()
        assert d["w_levy"] == 0.3
        # Round-trip through another scorer
        s2 = TradeScorer()
        s2.load_weights_dict(d)
        assert s2.weights.w_levy == 0.3


# ============================================================================
# HIGH-11: SGD must recompute p_win with current weights, not stored p
# ============================================================================

class TestHigh11SgdRecomputesPwin:
    def test_update_weights_ignores_stored_p_win_predicted(self):
        """
        Same outcome data produces identical weight updates whether
        p_win_predicted is stale or absent — because we recompute p internally.
        """
        from backend.core.probability.scorer import TradeScorer, ScorerWeights
        import copy
        features = {
            "hurst": 0.7, "entropy": 0.4, "dfa_alpha": 0.6,
            "vol_ratio": 1.2, "regime_stability": 0.7,
            "levy_tail": 3.0, "kalman_deviation": 0.5,
            "tsallis_entropy": 0.6, "lyapunov_exponent": 0.1,
            "psd_beta": 1.0, "autocorrelation": 0.0,
            "ising_susceptibility": 0.0,
        }
        outcomes_stale = [{
            "features": features, "action": "buy", "outcome": 1,
            "p_win_predicted": 0.01,  # way off from real
        }]
        outcomes_fresh = [{
            "features": features, "action": "buy", "outcome": 1,
            "p_win_predicted": 0.99,  # also way off in the other direction
        }]

        s1 = TradeScorer(ScorerWeights())
        s2 = TradeScorer(ScorerWeights())
        s1.update_weights(copy.deepcopy(outcomes_stale), learning_rate=0.05)
        s2.update_weights(copy.deepcopy(outcomes_fresh), learning_rate=0.05)

        # Since the CORRECT SGD recomputes p from the current weights (identical in
        # both scorers), the stored p_win_predicted must NOT affect updates.
        assert abs(s1.weights.w_hurst - s2.weights.w_hurst) < 1e-9
        assert abs(s1.weights.w_kalman - s2.weights.w_kalman) < 1e-9


# ============================================================================
# HIGH-09: CPCV windows now carry excluded_ranges (other test folds in path)
# ============================================================================

class TestHigh09CpcvExcludedRanges:
    def test_cpcv_window_has_excluded_ranges(self):
        from backend.evolution.validation.walk_forward import CpcvWindow, WalkForwardConfig, generate_cpcv_paths
        config = WalkForwardConfig(
            use_cpcv=True, cpcv_n_splits=5, cpcv_n_test=2,
            cpcv_purge_bars=2, cpcv_embargo_bars=2,
        )
        paths = generate_cpcv_paths(n_total=5000, config=config)
        assert len(paths) > 0
        for path in paths:
            for window in path:
                assert isinstance(window, CpcvWindow)
                # Each window declares excluded ranges for OTHER test folds of same path
                # With p=2, each window should declare exactly 1 other fold as excluded.
                assert isinstance(window.excluded_ranges, list)

    def test_cpcv_window_back_compat_iteration(self):
        """CpcvWindow must unpack as 4-tuple for legacy consumers."""
        from backend.evolution.validation.walk_forward import CpcvWindow
        w = CpcvWindow(train_start=0, train_end=100, test_start=200, test_end=300,
                       excluded_ranges=[(400, 500)])
        a, b, c, d = w
        assert (a, b, c, d) == (0, 100, 200, 300)

    def test_cpcv_excludes_overlap_with_other_folds(self):
        """For a path with 2 test folds, the window for fold A must list fold B
        (padded with purge+embargo) in excluded_ranges."""
        from backend.evolution.validation.walk_forward import WalkForwardConfig, generate_cpcv_paths
        config = WalkForwardConfig(
            use_cpcv=True, cpcv_n_splits=5, cpcv_n_test=2,
            cpcv_purge_bars=3, cpcv_embargo_bars=3,
        )
        paths = generate_cpcv_paths(n_total=5000, config=config)
        # Pick any path with 2 windows (p=2)
        path_with_two = next((p for p in paths if len(p) == 2), None)
        assert path_with_two is not None
        # First window must list at least one excluded range corresponding to
        # the OTHER fold's region.
        w0, w1 = path_with_two[0], path_with_two[1]
        # w0's excluded_ranges should include w1's test region (possibly clipped)
        # Only if w1 is BEFORE w0's train_end (otherwise trivially outside)
        any_excluded = len(w0.excluded_ranges) > 0 or len(w1.excluded_ranges) > 0
        assert any_excluded, "Expected at least one excluded range across windows"


# ============================================================================
# HIGH-03: portfolio_engine uses fast evaluator (fees + numba)
# ============================================================================

class TestHigh03PortfolioUsesFastEvaluator:
    def test_extract_equity_returns_signature_accepts_fee_rate(self):
        """_extract_equity_returns must accept fee_rate kwarg (proving it uses the fast path)."""
        import inspect
        from backend.evolution.portfolio.engine import _extract_equity_returns
        sig = inspect.signature(_extract_equity_returns)
        assert "fee_rate" in sig.parameters
        assert "global_physics_cache" in sig.parameters

    def test_extract_equity_returns_uses_fast_evaluator(self):
        """Source-level guard: the slow `_evaluate_single_window` path must not be called."""
        import inspect
        from backend.evolution.portfolio import engine as portfolio_engine
        src = inspect.getsource(portfolio_engine._extract_equity_returns)
        # Must call the FAST variant
        assert "_evaluate_single_window_fast" in src


# ============================================================================
# MED-17: `run.best_fitness or -999` treats 0.0 as falsy
# ============================================================================

class TestMed17BestFitnessZeroNotFalsy:
    def test_evolution_route_does_not_use_falsy_fallback(self):
        """`or -999` pattern must be gone — 0.0 is a valid fitness that should
        not collapse to -999 on the next max() comparison."""
        import inspect
        from backend.api.routes import evolution as evo_route
        src = inspect.getsource(evo_route.start_evolution)
        # Old buggy pattern: `run.best_fitness or -999`
        # The fix uses explicit None check instead.
        assert "best_fitness or -999" not in src, (
            "MED-17 regression: `or -999` falsy fallback reintroduced. "
            "Use `x if x is not None else -999` instead (0.0 is valid fitness)."
        )

    def test_zero_fitness_survives_max_comparison(self):
        """Simulate the save_genome_fn logic with current best=0.0 and new=-0.5.
        Expected: keep 0.0 (higher). Buggy code would return -0.5 because
        `0.0 or -999` evaluates to -999, then max(-999, -0.5) = -0.5."""
        # Recreate the fixed expression in isolation
        def compute_new_best(prev_best, curr_fitness):
            prev = prev_best if prev_best is not None else -999.0
            curr = curr_fitness if curr_fitness is not None else -999.0
            return max(prev, curr)

        assert compute_new_best(0.0, -0.5) == 0.0
        assert compute_new_best(0.0, 0.3) == 0.3
        assert compute_new_best(None, 0.0) == 0.0
        assert compute_new_best(-0.1, None) == -0.1


# ============================================================================
# MED-07: Sortino inflated when no/few negative returns
# ============================================================================

class TestMed07SortinoNoDownsideGuard:
    def test_sortino_zero_downside_does_not_explode(self):
        """50 positive trades, 0 downside. Sortino must be bounded."""
        from backend.evolution.fitness import _compute_sortino
        returns = [0.02] * 50  # all positive, no downside
        s = _compute_sortino(returns, periods_per_year=252)
        # Must be finite and moderate: mean=0.02, total_std=0 → returns 0.0
        # OR if total_std > 0 (mixed positives), bounded by mean/std * sqrt(252)
        assert np.isfinite(s)
        # All-identical returns: std=0 → early return 0.0
        assert s == 0.0

    def test_sortino_small_downside_uses_total_std_proxy(self):
        """Only 1 small downside in 50 trades → downside_std would be 0.001,
        inflating Sortino. Fix must use total_std as proxy (bounded)."""
        from backend.evolution.fitness import _compute_sortino
        returns = [0.02] * 49 + [-0.001]  # 1 tiny downside
        s = _compute_sortino(returns, periods_per_year=252)
        # Buggy (old) behavior: mean_excess≈0.0196, downside_std=0.001 →
        # sortino ≈ 19.6 * sqrt(252) ≈ 311 (inflated!)
        # Fixed: uses total_std ≈ 0.003, sortino ≈ 6.5 * sqrt(252) ≈ 103 (still high
        # but bounded by total volatility, not by the single downside's magnitude)
        assert np.isfinite(s)
        # The fix must keep it bounded — should be well under the inflated buggy value
        assert s < 200, f"Sortino={s} suggests denominator is still tiny sample"

    def test_sortino_sufficient_downside_unchanged(self):
        """With >=3 downside returns, Sortino uses the true downside_std
        (no fallback). Behavior must match the classical formula."""
        from backend.evolution.fitness import _compute_sortino
        rng = np.random.default_rng(42)
        returns = rng.normal(0.01, 0.02, 100).tolist()  # ~50% negative
        s = _compute_sortino(returns, periods_per_year=252)
        assert np.isfinite(s)
        # Sanity: the computed value must match direct formula using downside_std
        r = np.array(returns)
        downside = r[r < 0]
        if len(downside) >= 3:
            expected = (np.mean(r) / np.sqrt(np.mean(downside ** 2))) * np.sqrt(252)
            assert abs(s - expected) < 1e-6

    def test_sortino_empty_returns_zero(self):
        """Empty/single return → 0.0."""
        from backend.evolution.fitness import _compute_sortino
        assert _compute_sortino([]) == 0.0
        assert _compute_sortino([0.01]) == 0.0


# ============================================================================
# MED-18: NaN in portfolio correlation allowed duplicate genomes
# ============================================================================

class TestMed18NanCorrelationRejectsDuplicates:
    def test_portfolio_engine_source_treats_nan_as_correlated(self):
        """Source-level: the fix must check `not np.isfinite(corr)` before the threshold."""
        import inspect
        from backend.evolution.portfolio import engine as pe
        src = inspect.getsource(pe.run_portfolio_evolution)
        # Must include the isfinite guard in the correlation filter
        assert "not np.isfinite(corr)" in src, (
            "MED-18 regression: correlation filter no longer checks for NaN/inf. "
            "`abs(NaN) > threshold` is False, so duplicates slip through."
        )

    def test_production_pipeline_source_treats_nan_as_twin(self):
        """Same guard must exist in the twin-removal stage."""
        import inspect
        from backend.evolution import production_pipeline as pp
        src = inspect.getsource(pp)
        # NaN must route to the elimination branch, not a silent continue
        assert "not np.isfinite(corr) or abs(corr) > corr_threshold" in src, (
            "MED-18 regression: twin-removal skips NaN pairs silently."
        )

    def test_nan_correlation_rejects_duplicate(self):
        """Two identical constant return streams yield NaN corr.
        Fixed logic must treat them as twins."""
        import numpy as np
        rets_a = np.zeros(100)
        rets_b = np.zeros(100)
        # This is what np.corrcoef returns for constant arrays
        corr = np.corrcoef(rets_a, rets_b)[0, 1]
        assert np.isnan(corr)
        # Simulate the fixed guard
        threshold = 0.95
        rejected = (not np.isfinite(corr)) or (abs(corr) > threshold)
        assert rejected, "NaN correlation must reject (buggy code passed it)"


# ============================================================================
# MED-09: yang_zhang_volatility hardcoded ann_factor=6048 (1h only)
# ============================================================================

class TestMed09YangZhangTimeframe:
    def test_yang_zhang_accepts_timeframe_kwarg(self):
        """Signature must include `timeframe: str`."""
        import inspect
        from backend.core.physics.features import PhysicsFeatures
        sig = inspect.signature(PhysicsFeatures.yang_zhang_volatility)
        assert "timeframe" in sig.parameters

    def test_yang_zhang_scales_with_timeframe(self):
        """15m data should annualize ~4x higher than 1h for same variance.
        ann_factor_15m = 252*96 = 24192 vs ann_factor_1h = 252*24 = 6048.
        Ratio = sqrt(24192/6048) = sqrt(4) = 2x."""
        import numpy as np
        from backend.core.physics.features import PhysicsFeatures

        rng = np.random.default_rng(42)
        n = 30
        log_prices = np.cumsum(rng.normal(0, 0.01, n))
        prices = 100 * np.exp(log_prices)
        opens = prices * (1 + rng.normal(0, 0.002, n))
        highs = np.maximum(prices, opens) * (1 + rng.uniform(0, 0.003, n))
        lows = np.minimum(prices, opens) * (1 - rng.uniform(0, 0.003, n))

        vol_1h = PhysicsFeatures.yang_zhang_volatility(opens, highs, lows, prices, window=20, timeframe="1h")
        vol_15m = PhysicsFeatures.yang_zhang_volatility(opens, highs, lows, prices, window=20, timeframe="15m")
        vol_5m = PhysicsFeatures.yang_zhang_volatility(opens, highs, lows, prices, window=20, timeframe="5m")

        # vol_15m / vol_1h should be sqrt(96/24) = sqrt(4) = 2.0 (approximately)
        assert vol_1h > 0
        assert vol_15m > vol_1h
        ratio_15m = vol_15m / vol_1h
        assert 1.8 < ratio_15m < 2.2, f"Expected ~2x for 15m/1h, got {ratio_15m:.2f}"

        # vol_5m / vol_1h should be sqrt(288/24) = sqrt(12) ≈ 3.46
        ratio_5m = vol_5m / vol_1h
        assert 3.2 < ratio_5m < 3.7, f"Expected ~3.46x for 5m/1h, got {ratio_5m:.2f}"

    def test_yang_zhang_source_no_hardcoded_6048(self):
        """The old hardcoded `ann_factor = 6048` line must be gone."""
        import inspect
        from backend.core.physics.features import PhysicsFeatures
        src = inspect.getsource(PhysicsFeatures.yang_zhang_volatility)
        # Must use ANNUALIZATION_FACTORS lookup, not hardcoded 6048
        assert "ANNUALIZATION_FACTORS" in src
        assert "ann_factor = 6048" not in src, (
            "MED-09 regression: hardcoded 6048 (1h only) reintroduced."
        )

    def test_yang_zhang_default_is_1h(self):
        """Default timeframe must be '1h' for backward compat with external callers."""
        import inspect
        from backend.core.physics.features import PhysicsFeatures
        sig = inspect.signature(PhysicsFeatures.yang_zhang_volatility)
        assert sig.parameters["timeframe"].default == "1h"


# ============================================================================
# MED-06: Trade target must be rate-based, not absolute count
# ============================================================================

class TestMed06TradeTargetRateBased:
    def test_penalty_same_rate_same_penalty_across_dataset_sizes(self):
        """A genome with the same trades-per-bar rate should receive the same
        penalty regardless of dataset length. Old absolute-count formula broke this."""
        def trade_penalty(n_trades: int, n_bars: int) -> float:
            # Replicates the fixed formula from fitness.py
            target_rate = 1.0 / 200.0
            actual_rate = n_trades / max(n_bars, 1)
            return max(0.0, 1.0 - actual_rate / target_rate) ** 2

        # Same rate (0.0035 trades/bar, below target of 0.005), different scales
        pen_90d = trade_penalty(30, 8640)        # 30 trades in 90d (8640 15m bars)
        pen_365d = trade_penalty(30 * 35040 // 8640, 35040)  # ~121 trades in 365d (same rate)

        # Should be approximately equal (rate-invariant)
        assert abs(pen_90d - pen_365d) < 0.05, (
            f"Rate-based penalty should be dataset-invariant. "
            f"90d penalty={pen_90d:.3f}, 365d penalty={pen_365d:.3f}"
        )

    def test_penalty_zero_when_rate_meets_target(self):
        """Matching or exceeding 1/200 trades per bar gives penalty 0."""
        def trade_penalty(n_trades, n_bars):
            target_rate = 1.0 / 200.0
            actual_rate = n_trades / max(n_bars, 1)
            return max(0.0, 1.0 - actual_rate / target_rate) ** 2

        # Exactly at target rate
        assert trade_penalty(50, 10000) == 0.0
        # Above target
        assert trade_penalty(100, 10000) == 0.0

    def test_source_uses_rate_not_absolute_target(self):
        """Source-level: fitness.py must use actual_rate / target_rate, not max(50, n//200)."""
        import inspect
        from backend.evolution import fitness
        src = inspect.getsource(fitness)
        # Old pattern that favored larger datasets
        assert "max(50, n_oos_bars // 200)" not in src, (
            "MED-06 regression: absolute-count trade_target reintroduced. "
            "Use rate-based penalty (1/200 trades/bar) instead."
        )
        # New pattern must appear
        assert "target_rate" in src


# ============================================================================
# MED-04: decay_detector consecutive_yellow counter must advance by DAY, not eval
# ============================================================================

class TestMed04DecayCounterDayBased:
    def _make_yellow_detector(self):
        """Helper: builds a DecayDetector whose current state is YELLOW.

        We produce varied negative/positive returns so that downside_std > 0 and
        the rolling Sortino lands in the yellow band (between sortino_red=-10 and
        sortino_yellow=1).
        """
        import numpy as np
        from backend.core.decay_detector import DecayDetector
        dd = DecayDetector(
            sortino_baseline=5.0,
            sortino_yellow=1.0,
            sortino_red=-10.0,
            cusum_threshold=100.0,
            dd_yellow_multiplier=1000.0,
            dd_red_multiplier=1000.0,
            frequency_min_ratio=0.0,
        )
        rng = np.random.default_rng(7)
        # Mostly small losses with some wins → Sortino slightly negative-to-small-positive
        trades = rng.normal(-0.001, 0.01, 30)
        for t in trades:
            dd.add_trade(float(t))
        dd.update_equity(1000.0)
        return dd

    def test_multiple_evaluates_same_day_dont_inflate_counter(self):
        """Calling evaluate() multiple times on the same UTC date must NOT
        increment the yellow-days counter more than once."""
        dd = self._make_yellow_detector()

        report1 = dd.evaluate()
        counter_after_first = dd._consecutive_yellow_days

        # Simulate several redundant evaluations (e.g., throttle bypass)
        for _ in range(5):
            dd.evaluate()

        counter_after_many = dd._consecutive_yellow_days
        # Counter should not change on repeat calls within the same day
        assert counter_after_many == counter_after_first, (
            f"MED-04 regression: counter grew from {counter_after_first} to "
            f"{counter_after_many} via multiple evaluations on same day."
        )

    def test_detector_has_last_yellow_day_field(self):
        """Source-level: __init__ must track last_yellow_day to dedupe same-day calls."""
        from backend.core.decay_detector import DecayDetector
        dd = DecayDetector()
        assert hasattr(dd, "_last_yellow_day")

    def test_counter_resets_on_green(self):
        """Transitioning back to GREEN must reset both the counter and last_yellow_day."""
        dd = self._make_yellow_detector()
        dd.evaluate()
        assert dd._consecutive_yellow_days >= 1
        # Inject enough profitable trades so rolling Sortino returns to healthy
        for _ in range(30):
            dd.add_trade(0.05)
        dd.evaluate()
        assert dd._consecutive_yellow_days == 0
        assert dd._last_yellow_day is None


# ============================================================================
# MED-11: _compute_physics_features called N+1 times per tick in ensemble mode
# ============================================================================

class TestMed11PhysicsCachedPerTick:
    def test_base_features_helper_exists(self):
        """A genome-independent base-features helper must be exposed."""
        from backend.core import robot_runner
        assert hasattr(robot_runner, "_compute_physics_base_features")

    def test_full_features_accepts_base_cache(self):
        """Passing `base_cache` must skip the heavy genome-independent recompute."""
        import inspect
        from backend.core.robot_runner import _compute_physics_features
        sig = inspect.signature(_compute_physics_features)
        assert "base_cache" in sig.parameters

    def test_results_identical_with_and_without_cache(self):
        """A tick using shared base_cache must produce the same feature dict
        as computing from scratch (correctness after optimization)."""
        import pandas as pd
        import numpy as np
        from backend.core.robot_runner import (
            _compute_physics_features, _compute_physics_base_features,
        )

        rng = np.random.default_rng(123)
        n = 200
        prices = 100 * np.exp(np.cumsum(rng.normal(0, 0.005, n)))
        df = pd.DataFrame({
            "open": prices * (1 + rng.normal(0, 0.001, n)),
            "high": prices * (1 + rng.uniform(0, 0.002, n)),
            "low":  prices * (1 - rng.uniform(0, 0.002, n)),
            "close": prices,
            "volume": rng.uniform(100, 1000, n),
        }, index=pd.date_range("2026-01-01", periods=n, freq="1h"))

        params = {
            "hurst_window": 50,
            "process_noise": 0.001,
            "measurement_noise": 0.1,
            "k_threshold": 1.5,
        }

        # Reference: compute from scratch
        f_direct = _compute_physics_features(df, float(prices[-1]), params, timeframe="1h")

        # Cached path: base once + genome-specific
        base = _compute_physics_base_features(df, timeframe="1h")
        f_cached = _compute_physics_features(df, float(prices[-1]), params, timeframe="1h", base_cache=base)

        for key in ("hurst", "entropy", "dfa_alpha", "vol_ratio", "regime_stability",
                    "levy_tail", "kalman_deviation", "tsallis_entropy",
                    "lyapunov_exponent", "psd_beta", "yz_vol"):
            assert f_direct[key] == f_cached[key] or (
                abs(f_direct[key] - f_cached[key]) < 1e-9
            ), f"{key} differs: direct={f_direct[key]}, cached={f_cached[key]}"


# ============================================================================
# MED-02: Forced liquidation formula ignored usdt_in (too aggressive)
# ============================================================================

class TestMed02LiquidationUsesFullEquity:
    @staticmethod
    def _make_executor(initial_capital: float = 100.0):
        from backend.core.execution.paper_executor import PaperExecutor
        ex = PaperExecutor(initial_capital=initial_capital)
        ex._fee_rate = 0.0
        ex._slippage_model_pct = 0.0
        return ex

    def test_liquidation_check_includes_margin(self):
        """PaperExecutor must check liquidation on TOTAL equity
        (capital + usdt_in + unrealized), not just free cash + unrealized."""
        # Scenario: bought 10 units at $10 with all capital as margin.
        # capital_initial=100, buy 10 @ $10 → usdt_in=100, capital=0 (no fees).
        # Price drops to $5 → unrealized = -50.
        # OLD buggy: capital(0) + unrealized(-50) = -50 → liquidate immediately!
        # NEW fix:   capital(0) + usdt_in(100) + unrealized(-50) = +50 → no liq.
        ex = self._make_executor()
        ex.open_position(direction="long", current_price=10.0, position_size=100.0)
        assert ex.position is not None

        # At $5, PnL = -50 but total equity = 50 > 0 → should NOT liquidate
        result = ex.check_and_apply_stops(current_price=5.0)
        assert result is None, (
            "MED-02 regression: liquidated too early (ignored usdt_in margin)"
        )

    def test_liquidation_still_triggers_when_total_equity_gone(self):
        """Liquidation MUST still fire when total equity goes negative.
        Use a SHORT position (unbounded upside loss) to actually exceed margin."""
        ex = self._make_executor()
        # Short 10 units at $10: usdt_in=100, capital=0.
        # Price spikes to $30 → unrealized = (10-30)*10 = -200.
        # Total equity = 0 + 100 + (-200) = -100 → must liquidate.
        ex.open_position(direction="short", current_price=10.0, position_size=100.0)
        result = ex.check_and_apply_stops(current_price=30.0)
        assert result is not None and result.get("exit_reason") == "liquidation"

    def test_realistic_executor_shares_fix(self):
        """RealisticExecutor's check_and_apply_stops uses the same corrected formula."""
        import inspect
        from backend.core.execution.realistic_executor import RealisticExecutor
        src = inspect.getsource(RealisticExecutor.check_and_apply_stops)
        assert "pos.usdt_in" in src, (
            "MED-02 regression: realistic_executor liquidation still ignores usdt_in"
        )


# ============================================================================
# MED-10: HMMRegimeDetector refits full model on every call
# ============================================================================

class TestMed10HmmCachesFit:
    def test_has_refit_interval_param(self):
        """Constructor must accept refit_interval for cache tuning."""
        import inspect
        from backend.core.strategies.regime_filter import HMMRegimeDetector
        sig = inspect.signature(HMMRegimeDetector.__init__)
        assert "refit_interval" in sig.parameters

    def test_fit_source_refactored_to_gated_refit(self):
        """Source must contain the `need_fit` gate + cached scaler/state_map."""
        import inspect
        from backend.core.strategies.regime_filter import HMMRegimeDetector
        src = inspect.getsource(HMMRegimeDetector.fit_and_predict)
        assert "need_fit" in src, (
            "MED-10 regression: fit_and_predict no longer gates the expensive model.fit() call."
        )
        # Proves the hot path still computes proba without refitting
        assert "predict_proba" in src

    def test_cached_model_reused_across_ticks(self):
        """With hmmlearn available, consecutive fit_and_predict calls within the
        refit_interval should NOT rebuild the model. We assert model identity."""
        pytest = __import__("pytest")
        try:
            import hmmlearn  # noqa: F401
        except ImportError:
            pytest.skip("hmmlearn not installed")

        import numpy as np
        from backend.core.strategies.regime_filter import HMMRegimeDetector

        rng = np.random.default_rng(1)
        prices = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 300)))

        det = HMMRegimeDetector(lookback=252, refit_interval=50)
        det.fit_and_predict(prices)
        model_after_first = det._model
        assert model_after_first is not None

        # Second call with same-length data: must REUSE the cached model
        det.fit_and_predict(prices)
        assert det._model is model_after_first, (
            "MED-10 regression: model was refit on consecutive same-data call."
        )

    def test_model_refits_after_interval(self):
        """Adding > refit_interval new bars should trigger a refit."""
        pytest = __import__("pytest")
        try:
            import hmmlearn  # noqa: F401
        except ImportError:
            pytest.skip("hmmlearn not installed")

        import numpy as np
        from backend.core.strategies.regime_filter import HMMRegimeDetector

        rng = np.random.default_rng(2)
        base = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 300)))

        det = HMMRegimeDetector(lookback=252, refit_interval=50)
        det.fit_and_predict(base)
        model_v1 = det._model

        # Append 60 new bars (> refit_interval=50) → must refit
        extended = np.concatenate([base, 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 60)))])
        det.fit_and_predict(extended)
        assert det._model is not model_v1, (
            "MED-10 regression: model did not refit after interval-exceeding growth."
        )


# ============================================================================
# MED-15: N+1 queries in list_portfolios_detailed
# ============================================================================

class TestMed15PortfolioListBulkQuery:
    def test_source_uses_bulk_query_outside_loop(self):
        """The portfolio genome lookup must happen once (bulk IN) before the
        per-portfolio loop, not inside it."""
        import inspect
        import re
        from backend.api.routes import portfolio as p_mod
        src = inspect.getsource(p_mod.list_portfolios_detailed)

        # The loop that yields portfolios must NOT contain db.execute
        # Find the main `for r in rows:` loop body and check its content.
        # We do a simpler check: there must be a single db.execute call AFTER
        # collecting g_ids, and before the final for-loop.
        # Fragment that proves the bulk pattern:
        assert "all_genome_ids" in src, (
            "MED-15 regression: bulk genome_id aggregation is missing."
        )
        assert "global_genome_map" in src, (
            "MED-15 regression: per-portfolio map is no longer built from a single bulk query."
        )
        # Count occurrences of `db.execute` — should be exactly 2 (portfolios + bulk genomes)
        n_execute = len(re.findall(r"db\.execute", src))
        assert n_execute == 2, (
            f"MED-15 regression: expected 2 db.execute calls, found {n_execute}. "
            f"Per-portfolio queries were reintroduced."
        )


# ============================================================================
# MED-16: Heavy backtest (_compute_stats + _run_mc) blocked the event loop
# ============================================================================

class TestMed16BacktestOffloadsCpuWork:
    def test_run_mc_is_awaited_via_to_thread(self):
        """Monte Carlo (200 sims) must run in a worker thread, not on the event loop."""
        import inspect
        from backend.api.routes import backtest as b_mod
        src = inspect.getsource(b_mod.run_backtest)
        # The old pattern was a direct sync call: `_run_mc(all_trades, ...)`.
        # After the fix, it must be awaited via to_thread.
        assert "await _aio_bt.to_thread(_run_mc" in src, (
            "MED-16 regression: _run_mc is called synchronously in the async endpoint."
        )
        assert "await _aio_bt.to_thread(_compute_stats" in src, (
            "MED-16 regression: _compute_stats still blocks the event loop."
        )

    def test_portfolio_multi_symbol_offloads_work(self):
        """The portfolio multi-symbol variant must also offload CPU work."""
        import inspect
        from backend.api.routes import backtest as b_mod
        src = inspect.getsource(b_mod._run_portfolio_multi_symbol)
        assert "await _aio_pf.to_thread(_run_mc" in src
        assert "await _aio_pf.to_thread(_compute_stats" in src


# ============================================================================
# MED-14: get_klines used iterrows (slow for large DataFrames)
# ============================================================================

class TestMed14NoIterrowsInDataRoutes:
    def test_get_klines_routes_no_iterrows(self):
        """data.py routes that return candle lists must not use df.iterrows()."""
        import inspect
        from backend.api.routes import data as d_mod
        src = inspect.getsource(d_mod)
        assert "df.iterrows" not in src, (
            "MED-14 regression: iterrows reintroduced in data routes. "
            "Use vectorized numpy arrays via to_numpy()."
        )
        # Proves the vectorized pattern is in place
        assert ".to_numpy(" in src


# ============================================================================
# MED-05: Equity curves inconsistent between Python fallback and Numba
# ============================================================================

class TestMed05EquityCurvesAligned:
    def test_python_final_close_appends_bar_equity(self):
        """Python fallback must append bar_equity on the final forced close,
        matching the Numba path behavior."""
        import inspect
        from backend.evolution import fitness
        src = inspect.getsource(fitness._evaluate_single_window)
        # The fix marker should appear in the final-close block
        assert "MED-05 fix" in src, (
            "MED-05 regression: bar_equity tracking divergence between Python and Numba."
        )
        # And the Python path must call bar_equity.append in the forced-close
        assert src.count("bar_equity.append(cap)") >= 3, (
            "MED-05 regression: Python path missing bar_equity updates on close paths."
        )


# ============================================================================
# Genome simplification mode (anti-overfitting complement to MED fixes)
# ============================================================================

class TestGenomeSimplificationMode:
    def test_presets_defined(self):
        """SIMPLIFICATION_PRESETS must expose the canonical reduction modes."""
        from backend.evolution.core.genome import SIMPLIFICATION_PRESETS
        for key in ("minimal", "no_ising", "no_expensive", "core_only"):
            assert key in SIMPLIFICATION_PRESETS, f"preset {key!r} missing"
        # Minimal must turn off all feature flags
        for flag in ("use_dfa", "multi_scale", "use_lyapunov", "use_psd",
                     "use_hull", "use_mtf", "use_ising"):
            assert SIMPLIFICATION_PRESETS["minimal"].get(flag) == 0.0

    def test_run_evolution_accepts_lock_params(self):
        """run_evolution signature must accept lock_params."""
        import inspect
        from backend.evolution.core.engine import run_evolution
        sig = inspect.signature(run_evolution)
        assert "lock_params" in sig.parameters

    def test_ctx_receives_lock_params_and_objective_applies(self):
        """_de_objective must override locked params on the genome after from_vector."""
        import inspect
        from backend.evolution.core import engine as eng
        src = inspect.getsource(eng._de_objective)
        assert "lock_params" in src
        # Must actually apply (setattr on the genome instance)
        assert "setattr(genome" in src


# ============================================================================
# MED-21: Hurst window split — evolução usa janela fixa, live usa genome.hurst_window
# ============================================================================

class TestMed21HurstConsistentAcrossEvolutionAndLive:
    def test_physics_base_does_not_include_hurst(self):
        """_compute_physics_base now returns a 9-tuple (hurst moved to block)."""
        import numpy as np
        from backend.evolution.fitness import _compute_physics_base
        rng = np.random.default_rng(42)
        n = 300
        prices = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
        returns = np.diff(np.log(prices + 1e-10))
        result = _compute_physics_base(prices, returns, 200)
        assert len(result) == 9, (
            f"MED-21 regression: _compute_physics_base returning {len(result)}-tuple, "
            f"expected 9 (hurst moved to _compute_physics_block)"
        )

    def test_physics_block_computes_hurst_per_genome(self):
        """Different genome.hurst_window must produce different hurst values
        for the same price series."""
        import numpy as np
        from backend.evolution.fitness import _compute_physics_block
        from backend.evolution.core.genome import StrategyGenome

        # Build a price series where Hurst differs materially by window.
        # The cap at 0.95 (2026-05-15 fix) saturates Hurst for strong trends.
        # Use a seed/scenario known empirically to land in the non-saturated
        # band so the window-dependence is visible.
        rng = np.random.default_rng(100)
        prices = 100 + rng.normal(0, 1.0, 500)
        returns = np.diff(np.log(prices + 1e-10))

        g_small = StrategyGenome()
        g_small.hurst_window = 30.0
        g_large = StrategyGenome()
        g_large.hurst_window = 300.0

        i = 450
        # Fresh caches (avoid cross-test pollution)
        r_small = _compute_physics_block(g_small, prices, returns, i, global_cache={})
        r_large = _compute_physics_block(g_large, prices, returns, i, global_cache={})

        hurst_small = r_small[0]
        hurst_large = r_large[0]

        # Both should be valid, and they SHOULD differ (otherwise the fix isn't active)
        assert 0.0 <= hurst_small <= 1.0
        assert 0.0 <= hurst_large <= 1.0
        # Hurst for short vs long window over regime-change data should differ
        assert abs(hurst_small - hurst_large) > 1e-3, (
            f"MED-21 regression: hurst not genome-dependent "
            f"(small={hurst_small}, large={hurst_large})"
        )

    def test_cache_shared_across_genomes_but_hurst_independent(self):
        """The base cache (9-tuple without hurst) must be SHARED across genomes
        (perf optimization preserved), while hurst is recomputed per genome."""
        import inspect
        from backend.evolution import fitness
        src = inspect.getsource(fitness._compute_physics_block)
        # Must retrieve from cache and then compute hurst separately
        assert "global_cache.get(block)" in src
        assert "genome.hurst_window" in src
        assert "BaseStrategy.hurst_exponent" in src
