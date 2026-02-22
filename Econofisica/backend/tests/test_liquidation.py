"""
Testes de liquidacao forcada para PaperExecutor e RealisticExecutor.

Verifica que posicoes sao liquidadas automaticamente quando equity chega a zero.
"""
import pytest
from backend.core.execution.paper_executor import PaperExecutor
from backend.core.execution.realistic_executor import RealisticExecutor


class TestPaperExecutorLiquidation:
    """Liquidacao forcada no PaperExecutor."""

    def test_long_liquidation_when_equity_zero(self):
        """Long com queda total deve liquidar."""
        ex = PaperExecutor(initial_capital=100.0)
        ex.open_position("long", current_price=100.0, position_size=100.0)
        assert not ex.is_flat

        # Preco cai drasticamente - equity vai a zero
        trade = ex.check_and_apply_stops(current_price=1.0)
        assert trade is not None
        assert trade["exit_reason"] == "liquidation"
        assert ex.is_flat

    def test_short_liquidation_when_equity_zero(self):
        """Short com alta extrema deve liquidar."""
        ex = PaperExecutor(initial_capital=100.0)
        ex.open_position("short", current_price=100.0, position_size=100.0)
        assert not ex.is_flat

        # Preco sobe drasticamente - equity vai a zero
        trade = ex.check_and_apply_stops(current_price=300.0)
        assert trade is not None
        assert trade["exit_reason"] == "liquidation"
        assert ex.is_flat

    def test_no_liquidation_when_equity_positive(self):
        """Posicao com equity positiva nao deve ser liquidada."""
        ex = PaperExecutor(initial_capital=100.0)
        ex.open_position("long", current_price=100.0, position_size=50.0)

        # Preco cai um pouco - equity ainda positiva
        trade = ex.check_and_apply_stops(current_price=90.0)
        assert trade is None
        assert not ex.is_flat

    def test_liquidation_before_stops(self):
        """Liquidacao deve ocorrer antes de verificar SL/TP."""
        ex = PaperExecutor(initial_capital=100.0)
        ex.open_position(
            "long", current_price=100.0, position_size=100.0,
            stop_loss_pct=5.0, take_profit_pct=10.0,
        )
        # Preco cai abaixo de tudo - liquidacao tem prioridade
        trade = ex.check_and_apply_stops(current_price=0.5)
        assert trade is not None
        assert trade["exit_reason"] == "liquidation"

    def test_stop_loss_triggers_before_liquidation(self):
        """SL deve acionar normalmente se equity ainda positiva."""
        ex = PaperExecutor(initial_capital=100.0)
        ex.open_position(
            "long", current_price=100.0, position_size=50.0,
            stop_loss_pct=5.0,
        )
        # Preco cai 5% - SL aciona, nao liquidacao
        trade = ex.check_and_apply_stops(current_price=94.0)
        assert trade is not None
        assert trade["exit_reason"] == "sl"

    def test_flat_position_no_liquidation(self):
        """Sem posicao aberta, nao faz nada."""
        ex = PaperExecutor(initial_capital=100.0)
        trade = ex.check_and_apply_stops(current_price=50.0)
        assert trade is None


class TestRealisticExecutorLiquidation:
    """Liquidacao forcada no RealisticExecutor."""

    def test_long_liquidation(self):
        """Long com queda total no executor realista."""
        ex = RealisticExecutor(initial_capital=100.0)
        ex.open_position(
            "long", current_price=100.0, position_size=100.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        assert not ex.is_flat

        trade = ex.check_and_apply_stops(current_price=1.0)
        assert trade is not None
        assert trade["exit_reason"] == "liquidation"
        assert ex.is_flat

    def test_short_liquidation(self):
        """Short com alta extrema no executor realista."""
        ex = RealisticExecutor(initial_capital=100.0)
        ex.open_position(
            "short", current_price=100.0, position_size=100.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        assert not ex.is_flat

        trade = ex.check_and_apply_stops(current_price=500.0)
        assert trade is not None
        assert trade["exit_reason"] == "liquidation"
        assert ex.is_flat

    def test_realistic_fees_tracked_on_liquidation(self):
        """Fees e slippage devem ser rastreadas mesmo em liquidacao."""
        ex = RealisticExecutor(initial_capital=100.0)
        ex.open_position(
            "long", current_price=100.0, position_size=100.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        ex.check_and_apply_stops(current_price=1.0)

        stats = ex.get_stats()
        assert stats["total_fees"] > 0
        assert stats["total_slippage_cost"] >= 0

    def test_no_liquidation_healthy_position(self):
        """Posicao saudavel nao liquida."""
        ex = RealisticExecutor(initial_capital=1000.0)
        ex.open_position(
            "long", current_price=100.0, position_size=500.0,
            volume=1e6, illiquidity=0.0, gk_vol=0.0,
        )
        trade = ex.check_and_apply_stops(current_price=95.0)
        assert trade is None
        assert not ex.is_flat


class TestRealisticExecutorCosts:
    """Testes de custos (fees, slippage) do RealisticExecutor."""

    def test_slippage_increases_with_low_volume(self):
        """Volume baixo deve aumentar slippage."""
        ex = RealisticExecutor(initial_capital=1000.0)
        slip_high_vol = ex.calculate_slippage("long", 100.0, volume=1e8)
        slip_low_vol = ex.calculate_slippage("long", 100.0, volume=1e4)
        assert slip_low_vol > slip_high_vol

    def test_slippage_increases_with_volatility(self):
        """Volatilidade alta deve aumentar slippage."""
        ex = RealisticExecutor(initial_capital=1000.0)
        slip_low_vol = ex.calculate_slippage("long", 100.0, gk_vol=0.01)
        slip_high_vol = ex.calculate_slippage("long", 100.0, gk_vol=0.15)
        assert slip_high_vol > slip_low_vol

    def test_slippage_capped_at_1_percent(self):
        """Slippage maximo deve ser 1%."""
        ex = RealisticExecutor(initial_capital=1000.0)
        slip = ex.calculate_slippage("long", 100.0, volume=1.0, illiquidity=1.0, gk_vol=0.2)
        assert slip <= 0.01

    def test_maker_probability_is_low(self):
        """MAKER_PROBABILITY deve ser baixa (8%)."""
        ex = RealisticExecutor(initial_capital=1000.0)
        assert ex.maker_probability == 0.08

    def test_execution_price_buy_higher(self):
        """Preco de execucao de compra deve ser maior que preco base."""
        ex = RealisticExecutor(initial_capital=1000.0)
        exec_p = ex.execution_price("long", 100.0, volume=1e6)
        assert exec_p > 100.0

    def test_execution_price_sell_lower(self):
        """Preco de execucao de venda deve ser menor que preco base."""
        ex = RealisticExecutor(initial_capital=1000.0)
        exec_p = ex.execution_price("sell", 100.0, volume=1e6)
        assert exec_p < 100.0

    def test_benchmark_bh_tracks(self):
        """Benchmark buy-and-hold deve rastrear apos primeira trade."""
        ex = RealisticExecutor(initial_capital=1000.0)
        ex.open_position("long", current_price=100.0, position_size=500.0, volume=1e6)
        ex.close_position(current_price=110.0, volume=1e6)

        bh = ex.get_benchmark_bh(110.0)
        assert bh["bh_return_pct"] > 0
        assert "alpha" in bh
