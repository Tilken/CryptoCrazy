"""
Testes para rotas de Portfolio: CRUD, auto-architect, compare-methods.
"""
import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime, timezone


@pytest.mark.asyncio
async def test_list_portfolios_empty(auth_client):
    """Lista vazia de portfolios retorna 200."""
    r = await auth_client.get("/api/portfolios/")
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.asyncio
async def test_compare_methods_no_genomes(auth_client):
    """compare-methods sem genomas retorna 404."""
    r = await auth_client.get("/api/portfolios/compare-methods", params={"symbol": "BTCUSDT"})
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_auto_architect_no_genomes(auth_client):
    """auto-architect sem genomas no DB retorna 404."""
    r = await auth_client.post("/api/portfolios/auto-architect", json={
        "name": "Test Portfolio",
        "symbols": ["BTCUSDT"],
        "n_agents": 3,
        "method": "equal",
    })
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_auto_architect_validation(auth_client):
    """auto-architect valida campos obrigatorios."""
    # Nome vazio
    r = await auth_client.post("/api/portfolios/auto-architect", json={
        "name": "",
        "symbols": ["BTCUSDT"],
    })
    assert r.status_code == 422

    # Sem symbols
    r = await auth_client.post("/api/portfolios/auto-architect", json={
        "name": "Test",
        "symbols": [],
    })
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_delete_portfolio_nonexistent(auth_client):
    """Delete de portfolio inexistente retorna 200 (idempotent)."""
    r = await auth_client.delete("/api/portfolios/nonexistent-id")
    assert r.status_code == 200
    assert r.json()["status"] == "deleted"


@pytest.mark.asyncio
async def test_delete_genome_nonexistent(auth_client):
    """Delete de genoma inexistente nao da erro."""
    r = await auth_client.delete("/api/portfolios/genome/fake-genome-id")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_clear_all_genomes(auth_client):
    """Clear all deve funcionar mesmo com DB vazio."""
    r = await auth_client.delete("/api/portfolios/clear-all")
    assert r.status_code == 200
    assert r.json()["status"] == "all_cleared"


@pytest.mark.asyncio
async def test_available_genomes_empty(auth_client):
    """Lista de genomas disponiveis vazia retorna 200."""
    r = await auth_client.get("/api/portfolios/available-genomes")
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.asyncio
async def test_compare_methods_with_genomes(auth_client):
    """compare-methods com genomas retorna 3 metodos."""
    from backend.database.models import StrategyGenomeModel, EvolutionRun
    from backend.database.db import AsyncSessionLocal

    # Seed: cria evolution run + genoma
    async with AsyncSessionLocal() as session:
        run = EvolutionRun(
            task_id="test-run-1",
            symbol="BTCUSDT",
            timeframe="5m",
            status="done",
            created_at=datetime.now(timezone.utc),
        )
        session.add(run)
        await session.flush()

        genome = StrategyGenomeModel(
            genome_id="genome-1",
            evolution_run_id=run.id,
            fitness=0.85,
            sharpe=1.5,
            n_trades=50,
            genome_json={"strategy": "combined", "hurst_window": 100},
            created_at=datetime.now(timezone.utc),
        )
        session.add(genome)
        await session.commit()

    r = await auth_client.get("/api/portfolios/compare-methods", params={"symbol": "BTCUSDT", "n_agents": 5})
    assert r.status_code == 200
    data = r.json()
    assert data["symbol"] == "BTCUSDT"
    assert "methods" in data
    assert "equal" in data["methods"]
    assert "risk_parity" in data["methods"]
    assert "min_variance" in data["methods"]
    assert data["total_genomes_available"] >= 1
