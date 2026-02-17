"""
Integration test: Evolution start → status → completed/failed.

Runs a minimal evolution (tiny pop/gens) against synthetic data
to verify the full API flow without hitting the real exchange.
"""

import time
import pytest


def test_evolution_start_status_complete(client):
    """
    POST /evolution/start  →  GET /evolution/status/{id}  →  completed
    Uses the smallest possible params to keep the test fast.
    """
    # 1. Start evolution
    payload = {
        "symbol": "BTCUSDT",
        "interval": "1h",
        "days": 30,
        "population_size": 6,
        "n_generations": 2,
        "train_split": 0.7,
        "use_filters": False,
        "validate_best": False,
        "use_monte_carlo": False,
        "continuous_mode": False,
        "indicators": [],
    }

    resp = client.post("/api/v1/evolution/start", json=payload)
    assert resp.status_code == 200, f"Start failed: {resp.text}"
    body = resp.json()
    task_id = body["task_id"]
    assert body["status"] in ("running", "pending", "queued")

    # 2. Poll status until done (max 120 s)
    deadline = time.time() + 120
    final_status = None

    while time.time() < deadline:
        status_resp = client.get(f"/api/v1/evolution/status/{task_id}")
        assert status_resp.status_code == 200
        status = status_resp.json()
        final_status = status["status"]

        if final_status in ("completed", "failed"):
            break
        time.sleep(1)

    # 3. Assert terminal state
    assert final_status in ("completed", "failed"), (
        f"Evolution did not finish in time (last status: {final_status})"
    )

    # If completed, verify result fields
    if final_status == "completed":
        assert status.get("progress") == 1.0
        assert status.get("result") is not None


def test_evolution_cancel(client):
    """Start an evolution then cancel it immediately."""
    payload = {
        "symbol": "BTCUSDT",
        "interval": "1h",
        "days": 30,
        "population_size": 20,
        "n_generations": 100,
        "use_filters": False,
        "validate_best": False,
        "use_monte_carlo": False,
        "continuous_mode": True,
        "target_strategies": 999,
        "indicators": [],
    }

    resp = client.post("/api/v1/evolution/start", json=payload)
    assert resp.status_code == 200
    task_id = resp.json()["task_id"]

    # Cancel
    cancel_resp = client.delete(f"/api/v1/evolution/cancel/{task_id}")
    assert cancel_resp.status_code == 200

    # Status should eventually reflect cancellation
    time.sleep(2)
    status_resp = client.get(f"/api/v1/evolution/status/{task_id}")
    assert status_resp.json()["status"] in ("cancelled", "completed", "failed")


def test_evolution_status_not_found(client):
    """GET /evolution/status/nonexistent should return 404."""
    resp = client.get("/api/v1/evolution/status/does-not-exist")
    assert resp.status_code == 404


def test_evolution_jobs_list(client):
    """GET /evolution/jobs should return a list."""
    resp = client.get("/api/v1/evolution/jobs")
    assert resp.status_code == 200
    assert "jobs" in resp.json()
