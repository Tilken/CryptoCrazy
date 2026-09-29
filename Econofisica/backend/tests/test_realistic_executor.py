"""
Testes para o RealisticExecutor com fees e slippage dinâmico.

Execução: pytest backend/tests/test_realistic_executor.py -v
"""
import sys
import os

_ECONO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ECONO_ROOT not in sys.path:
    sys.path.insert(0, _ECONO_ROOT)

import numpy as np
import pytest

from backend.core.execution.realistic_executor import RealisticExecutor


class TestRealisticExecutor:

    def test_initial_state(self):
        ex = RealisticExecutor(initial_capital=1000.0)
        assert ex.is_flat
        assert ex.capital == 1000.0
        assert ex.total_fees == 0.0
        assert ex.total_slippage_cost == 0.0

    def test_slippage_increases_entry_price_long(self):
        """Long entry should have higher execution price (slippage up)."""
        ex = RealisticExecutor(initial_capital=10000.0)
        exec_price = ex.execution_price("long", 100.0, volume=1e6)
        assert exec_price > 100.0

    def test_slippage_decreases_entry_price_short(self):
        """Short entry should have lower execution price (slippage down)."""
        ex = RealisticExecutor(initial_capital=10000.0)
        exec_price = ex.execution_price("short", 100.0, volume=1e6)
        assert exec_price < 100.0

    def test_low_volume_more_slippage(self):
        """Lower volume should produce more slippage."""
        ex = RealisticExecutor(initial_capital=10000.0)
        slip_high_vol = ex.calculate_slippage("long", 100.0, volume=1e8)
        slip_low_vol = ex.calculate_slippage("long", 100.0, volume=1e4)
        assert slip_low_vol > slip_high_vol

    def test_high_illiquidity_more_slippage(self):
        """Higher illiquidity should produce more slippage."""
        ex = RealisticExecutor(initial_capital=10000.0)
        slip_low = ex.calculate_slippage("long", 100.0, illiquidity=0.1)
        slip_high = ex.calculate_slippage("long", 100.0, illiquidity=0.9)
        assert slip_high > slip_low

    def test_open_close_long_with_costs(self):
        """Open+close long should have fees and slippage deducted."""
        np.random.seed(42)
        ex = RealisticExecutor(initial_capital=10000.0)

        result = ex.open_position("long", 100.0, position_size=1000.0)
        assert result is not None
        assert "entry_fee" in result
        assert result["entry_fee"] > 0

        trade = ex.close_position(110.0)
        assert trade is not None
        assert "exit_fee" in trade
        assert "pnl_after_costs" in trade

        # Capital should be less than naive calculation due to fees+slippage
        stats = ex.get_stats()
        assert stats["total_fees"] > 0
        assert stats["total_slippage_cost"] > 0

    def test_open_close_short_with_costs(self):
        np.random.seed(42)
        ex = RealisticExecutor(initial_capital=10000.0)
        ex.open_position("short", 100.0, position_size=1000.0)
        trade = ex.close_position(90.0)
        assert trade is not None
        assert trade["pnl"] > 0  # Profitable short

    def test_benchmark_bh(self):
        """Buy-and-hold benchmark should track correctly."""
        np.random.seed(42)
        ex = RealisticExecutor(initial_capital=1000.0)
        ex.open_position("long", 100.0, position_size=500.0)
        ex.close_position(110.0)

        bh = ex.get_benchmark_bh(110.0)
        assert bh["bh_return_pct"] == 10.0  # 100 -> 110 = 10%
        assert "alpha" in bh

    def test_benchmark_bh_no_trades(self):
        ex = RealisticExecutor(initial_capital=1000.0)
        bh = ex.get_benchmark_bh(110.0)
        assert bh["bh_return_pct"] == 0.0

    def test_slippage_capped(self):
        """Slippage should never exceed 1%."""
        ex = RealisticExecutor(initial_capital=10000.0)
        slip = ex.calculate_slippage("long", 100.0, volume=1.0, illiquidity=1.0, gk_vol=0.5)
        assert slip <= 0.01

    def test_stats_include_costs(self):
        np.random.seed(42)
        ex = RealisticExecutor(initial_capital=10000.0)
        ex.open_position("long", 100.0, position_size=1000.0)
        ex.close_position(105.0)

        stats = ex.get_stats()
        assert "total_fees" in stats
        assert "total_slippage_cost" in stats
        assert "total_transaction_costs" in stats
        assert "costs_pct_of_capital" in stats
        assert stats["costs_pct_of_capital"] > 0

    def test_realistic_pnl_less_than_naive(self):
        """RealisticExecutor should have higher costs than PaperExecutor.
        Both now include slippage+fees, but Realistic adds volume-dependent
        slippage and market impact, so total costs should be higher."""
        np.random.seed(42)
        # Realistic
        re = RealisticExecutor(initial_capital=10000.0)
        re.open_position("long", 100.0, position_size=5000.0)
        trade_real = re.close_position(110.0)

        # Both have costs now — just verify realistic has non-trivial PnL
        # and costs are tracked
        assert trade_real["pnl_after_costs"] > 0  # 10% move should be profitable
        assert trade_real["pnl_after_costs"] < 500.0  # but less than naive 500
        stats = re.get_stats()
        assert stats["total_transaction_costs"] > 0
