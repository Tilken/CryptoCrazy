"""
Testes E2E para endpoints de robôs: CRUD + start/stop + kill-switch.

Execução: pytest backend/tests/test_api_robots.py -v
"""
import sys
import os

_ECONO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ECONO_ROOT not in sys.path:
    sys.path.insert(0, _ECONO_ROOT)

import pytest
import pytest_asyncio


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_robot(auth_client):
    """POST /api/robots/ cria robô com status 201."""
    payload = {
        "name": "Test Bot",
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "strategy": "combined",
        "strategy_params": {"hurst_window": 100},
        "position_size": 100.0,
        "stop_loss_pct": 2.0,
        "take_profit_pct": 4.0,
        "mode": "paper",
        "capital_initial": 1000.0,
    }
    resp = await auth_client.post("/api/robots/", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Test Bot"
    assert data["symbol"] == "BTCUSDT"
    assert data["status"] == "stopped"
    assert data["capital_initial"] == 1000.0
    assert "id" in data


@pytest.mark.asyncio
async def test_list_robots(auth_client):
    """GET /api/robots/ lista robôs criados."""
    # Cria um robô primeiro
    await auth_client.post("/api/robots/", json={
        "name": "List Bot",
        "symbol": "ETHUSDT",
        "timeframe": "15m",
        "strategy": "kalman_fair",
        "mode": "paper",
        "capital_initial": 500.0,
    })
    resp = await auth_client.get("/api/robots/")
    assert resp.status_code == 200
    robots = resp.json()
    assert isinstance(robots, list)
    assert len(robots) >= 1
    assert any(r["name"] == "List Bot" for r in robots)


@pytest.mark.asyncio
async def test_get_robot_by_id(auth_client):
    """GET /api/robots/{id} retorna robô específico."""
    create_resp = await auth_client.post("/api/robots/", json={
        "name": "Get Bot",
        "symbol": "SOLUSDT",
        "timeframe": "1h",
        "strategy": "combined",
        "mode": "paper",
        "capital_initial": 2000.0,
    })
    robot_id = create_resp.json()["id"]

    resp = await auth_client.get(f"/api/robots/{robot_id}")
    assert resp.status_code == 200
    assert resp.json()["name"] == "Get Bot"
    assert resp.json()["id"] == robot_id


@pytest.mark.asyncio
async def test_get_robot_not_found(auth_client):
    """GET /api/robots/{id} retorna 404 se não existe."""
    resp = await auth_client.get("/api/robots/nonexistent-id")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_robot(auth_client):
    """PUT /api/robots/{id} atualiza robô parado."""
    create_resp = await auth_client.post("/api/robots/", json={
        "name": "Update Bot",
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "strategy": "combined",
        "mode": "paper",
        "capital_initial": 1000.0,
    })
    robot_id = create_resp.json()["id"]

    resp = await auth_client.put(f"/api/robots/{robot_id}", json={
        "name": "Updated Bot",
        "stop_loss_pct": 3.0,
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "Updated Bot"
    assert resp.json()["stop_loss_pct"] == 3.0


@pytest.mark.asyncio
async def test_delete_robot(auth_client):
    """DELETE /api/robots/{id} remove robô."""
    create_resp = await auth_client.post("/api/robots/", json={
        "name": "Delete Bot",
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "strategy": "combined",
        "mode": "paper",
        "capital_initial": 1000.0,
    })
    robot_id = create_resp.json()["id"]

    resp = await auth_client.delete(f"/api/robots/{robot_id}")
    assert resp.status_code == 204

    # Confirma que foi deletado
    resp2 = await auth_client.get(f"/api/robots/{robot_id}")
    assert resp2.status_code == 404


# ---------------------------------------------------------------------------
# Kill-switch
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_kill_switch(auth_client):
    """POST /api/robots/kill-switch para todos os robôs."""
    resp = await auth_client.post("/api/robots/kill-switch")
    assert resp.status_code == 200
    data = resp.json()
    assert "stopped_robots" in data
    assert isinstance(data["stopped_robots"], list)


# ---------------------------------------------------------------------------
# Trades e Logs (vazio)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_trades_empty(auth_client):
    """GET /api/robots/{id}/trades retorna lista vazia."""
    create_resp = await auth_client.post("/api/robots/", json={
        "name": "Trades Bot",
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "strategy": "combined",
        "mode": "paper",
        "capital_initial": 1000.0,
    })
    robot_id = create_resp.json()["id"]

    resp = await auth_client.get(f"/api/robots/{robot_id}/trades")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_get_logs_empty(auth_client):
    """GET /api/robots/{id}/logs retorna lista vazia."""
    create_resp = await auth_client.post("/api/robots/", json={
        "name": "Logs Bot",
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "strategy": "combined",
        "mode": "paper",
        "capital_initial": 1000.0,
    })
    robot_id = create_resp.json()["id"]

    resp = await auth_client.get(f"/api/robots/{robot_id}/logs")
    assert resp.status_code == 200
    assert resp.json() == []
