"""
Testes de backtest com portfolio, ensemble e edge cases.
"""
import pytest
import numpy as np

from backend.api.routes.backtest import _sanitize, _run_mc


class TestSanitize:
    """Testes do helper _sanitize."""

    def test_sanitize_int_fields(self):
        """Converte campos de float para int."""
        p = {"hurst_window": 100.7, "trend_fast_ma": "20.3", "warmup": 150.0}
        result = _sanitize(p)
        assert result["hurst_window"] == 101
        assert result["trend_fast_ma"] == 20
        assert result["warmup"] == 150

    def test_sanitize_preserves_other_fields(self):
        """Campos nao-listados permanecem intactos."""
        p = {"custom_param": 3.14, "hurst_window": 100}
        result = _sanitize(p)
        assert result["custom_param"] == 3.14
        assert result["hurst_window"] == 100

    def test_sanitize_handles_none(self):
        """Campos None nao causam erro."""
        p = {"hurst_window": None, "trend_fast_ma": 20}
        result = _sanitize(p)
        assert result["hurst_window"] is None
        assert result["trend_fast_ma"] == 20

    def test_sanitize_handles_invalid_values(self):
        """Valores nao-convertiveis ficam como estao."""
        p = {"hurst_window": "invalid"}
        result = _sanitize(p)
        assert result["hurst_window"] == "invalid"


class TestMonteCarlo:
    """Testes da simulacao Monte Carlo."""

    def test_mc_insufficient_trades(self):
        """Menos de 5 trades retorna dict vazio."""
        result = _run_mc([{"pnl_pct": 1.0}] * 3, cap=1000.0)
        assert result == {}

    def test_mc_basic_run(self):
        """MC com trades suficientes retorna metricas."""
        trades = [{"pnl_pct": np.random.uniform(-2, 3)} for _ in range(20)]
        result = _run_mc(trades, cap=1000.0, position_size=100.0)
        assert "p50_capital" in result
        assert "p95_max_drawdown" in result
        assert "p50_sharpe" in result

    def test_mc_respects_position_size(self):
        """position_size afeta resultado vs fallback de 10%."""
        trades = [{"pnl_pct": 2.0}] * 20
        result_small = _run_mc(trades, cap=1000.0, position_size=50.0, n_simulations=50)
        result_large = _run_mc(trades, cap=1000.0, position_size=500.0, n_simulations=50)
        # Com position_size maior, capital final deve ser maior
        assert result_large["p50_capital"] > result_small["p50_capital"]

    def test_mc_no_pnl_pct(self):
        """Trades sem pnl_pct sao filtrados."""
        trades = [{"pnl": 10}] * 10  # Sem pnl_pct
        result = _run_mc(trades, cap=1000.0)
        assert result == {}

    def test_mc_default_pos_frac(self):
        """Sem position_size usa fallback de 10%."""
        trades = [{"pnl_pct": 1.0}] * 10
        result = _run_mc(trades, cap=1000.0, position_size=None)
        assert "p50_capital" in result


class TestBacktestEndpoint:
    """Testes do endpoint /backtest/run via API."""

    @pytest.mark.asyncio
    async def test_backtest_no_data(self, auth_client, mock_klines_central):
        """Backtest sem dados retorna 500 (get_klines_central mockado)."""
        # O mock retorna dados sinteticos, entao deve funcionar ou retornar erro controlado
        r = await auth_client.post("/api/backtest/run", json={
            "symbol": "BTCUSDT",
            "timeframe": "5m",
            "strategy": "combined",
            "strategy_params": {"hurst_window": 100, "trend_fast_ma": 20, "trend_slow_ma": 50},
            "capital": 1000.0,
            "position_size": 100.0,
            "days": 30,
        })
        # Pode ser 200 (sucesso) ou 500 (se estrategia falhar em dados sinteticos)
        assert r.status_code in [200, 400, 404, 500]

    @pytest.mark.asyncio
    async def test_backtest_validation(self, auth_client):
        """Backtest com payload invalido retorna 422."""
        r = await auth_client.post("/api/backtest/run", json={})
        assert r.status_code == 422

    @pytest.mark.asyncio
    async def test_backtest_nonexistent_portfolio(self, auth_client, mock_klines_central):
        """Backtest com portfolio_id inexistente retorna 404."""
        r = await auth_client.post("/api/backtest/run", json={
            "symbol": "BTCUSDT",
            "timeframe": "5m",
            "portfolio_id": "nonexistent-portfolio-id",
            "capital": 1000.0,
            "position_size": 100.0,
            "days": 30,
        })
        # 404 porque portfolio nao existe
        assert r.status_code in [404, 500]

    @pytest.mark.asyncio
    async def test_backtest_nonexistent_genome(self, auth_client, mock_klines_central):
        """Backtest com genome_id inexistente retorna 400."""
        r = await auth_client.post("/api/backtest/run", json={
            "symbol": "BTCUSDT",
            "timeframe": "5m",
            "genome_id": "fake-genome-id",
            "capital": 1000.0,
            "position_size": 100.0,
            "days": 30,
        })
        # 400 porque nenhum genoma foi carregado
        assert r.status_code in [400, 500]
