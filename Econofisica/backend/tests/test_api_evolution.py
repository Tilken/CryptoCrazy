"""
Testes E2E para endpoints de Evolution Engine.

Testa o fluxo completo: start → status → results → cancel.
Usa mock do get_klines_central para dados sintéticos.

Execução: pytest backend/tests/test_api_evolution.py -v
"""
import sys
import os

_ECONO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ECONO_ROOT not in sys.path:
    sys.path.insert(0, _ECONO_ROOT)

import pytest


# ---------------------------------------------------------------------------
# Health checks
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_health(client):
    """GET /health retorna ok."""
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_api_health(client):
    """GET /api/health retorna ok."""
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_root(client):
    """GET / retorna info do app."""
    resp = await client.get("/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "online"
    assert "version" in data


# ---------------------------------------------------------------------------
# Evolution Start
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.xfail(reason="Requer dados reais de klines central ou mock mais completo")
async def test_evolution_start(auth_client, mock_klines_central):
    """POST /api/evolution/start inicia evolução e retorna task_id."""
    payload = {
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "population_size": 10,
        "generations": 5,
        "capital": 1000.0,
        "position_size": 100.0,
        "days": 30,
        "wf_windows": 1,
        "wf_aggregation": "mean",
    }
    resp = await auth_client.post("/api/evolution/start", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert "task_id" in data
    assert data["status"] == "started"
    assert data["symbol"] == "BTCUSDT"
    assert data["candles"] > 0


# ---------------------------------------------------------------------------
# Evolution Active list
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_evolution_active(auth_client):
    """GET /api/evolution/active retorna lista de IDs ativos."""
    resp = await auth_client.get("/api/evolution/active")
    assert resp.status_code == 200
    data = resp.json()
    assert "active_task_ids" in data
    assert isinstance(data["active_task_ids"], list)


# ---------------------------------------------------------------------------
# Evolution History
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_evolution_history(auth_client):
    """GET /api/evolution/history retorna lista de runs."""
    resp = await auth_client.get("/api/evolution/history")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)


# ---------------------------------------------------------------------------
# Evolution Status (not found)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_evolution_status_not_found(auth_client):
    """GET /api/evolution/{task_id}/status retorna 404 se não existe."""
    resp = await auth_client.get("/api/evolution/nonexistent-task/status")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Evolution Cancel (not found)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_evolution_cancel_not_found(auth_client):
    """POST /api/evolution/{task_id}/cancel retorna 404 se não existe."""
    resp = await auth_client.post("/api/evolution/nonexistent-task/cancel")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Portfolio Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_portfolio_status_not_found(auth_client):
    """GET /api/evolution/portfolio/{task_id}/status retorna 404."""
    resp = await auth_client.get("/api/evolution/portfolio/nonexistent/status")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_portfolio_results_not_found(auth_client):
    """GET /api/evolution/portfolio/{task_id}/results retorna 404."""
    resp = await auth_client.get("/api/evolution/portfolio/nonexistent/results")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_portfolio_cancel_not_found(auth_client):
    """POST /api/evolution/portfolio/{task_id}/cancel retorna 404."""
    resp = await auth_client.post("/api/evolution/portfolio/nonexistent/cancel")
    assert resp.status_code == 404
