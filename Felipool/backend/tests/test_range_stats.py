"""Validação da matemática estatística do range-stats (bootstrap + percentis)."""
import math
import random
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))

from core.simulator.engine import CostParams
from core.simulator.range_stats import (
    _pct, _to_rows, block_bootstrap_paths, compute_range_stats,
)
from routes.range_stats import router


# ───── séries sintéticas ─────

def _series_from_returns(returns, p0=100.0, fee=36.5, funding=0.0001):
    out = [{"date": "d0000", "close": p0, "fee_apr": fee, "funding": funding}]
    price = p0
    for i, r in enumerate(returns):
        price *= math.exp(r)
        out.append({"date": f"d{i+1:04d}", "close": price, "fee_apr": fee,
                    "funding": funding})
    return out


def _gaussian_series(n=400, sigma=0.02, mu=0.0, seed=7):
    rng = random.Random(seed)
    return _series_from_returns([rng.gauss(mu, sigma) for _ in range(n)])


def _flat_series(n=200):
    return _series_from_returns([0.0] * n)


# ───── percentis vs numpy (caso conhecido) ─────

def test_pct_matches_numpy_percentile():
    vals = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    got = _pct(vals)
    exp = np.percentile(vals, [10, 50, 90])
    assert got["p10"] == pytest.approx(exp[0], abs=0.01)
    assert got["p50"] == pytest.approx(exp[1], abs=0.01)
    assert got["p90"] == pytest.approx(exp[2], abs=0.01)
    assert got["p10"] <= got["p50"] <= got["p90"]


# ───── bootstrap: propriedades estatísticas ─────

def test_bootstrap_preserves_mean_and_variance():
    """Momentos dos retornos reamostrados ≈ momentos da amostra original."""
    s = _gaussian_series(n=500, sigma=0.02, seed=3)
    orig = [r for r, _, _ in _to_rows(s)]
    paths = block_bootstrap_paths(s, horizon_days=120, n_paths=300, seed=1)
    boot = []
    for p in paths:
        closes = [x["close"] for x in p]
        boot.extend(math.log(b / a) for a, b in zip([s[-1]["close"]] + closes, closes))
    assert np.mean(boot) == pytest.approx(np.mean(orig), abs=0.003)
    assert np.std(boot) == pytest.approx(np.std(orig), rel=0.12)


def test_bootstrap_deterministic_by_seed():
    s = _gaussian_series()
    p1 = block_bootstrap_paths(s, 30, 5, seed=42)
    p2 = block_bootstrap_paths(s, 30, 5, seed=42)
    p3 = block_bootstrap_paths(s, 30, 5, seed=43)
    assert p1[0][5]["close"] == p2[0][5]["close"]
    assert any(a[5]["close"] != b[5]["close"] for a, b in zip(p1, p3))


def test_bootstrap_rejects_tiny_sample():
    with pytest.raises(ValueError):
        block_bootstrap_paths(_flat_series(n=10), 30, 5)


def test_bootstrap_paths_start_near_last_close():
    s = _gaussian_series()
    p0 = s[-1]["close"]
    paths = block_bootstrap_paths(s, 30, 20, seed=1)
    for p in paths:
        # primeiro dia = P0 × exp(r) com r da amostra (|r| < ~10%)
        assert abs(math.log(p[0]["close"] / p0)) < 0.10


# ───── caso conhecido: bootstrap de gaussianas ≈ MC gaussiano direto ─────

def test_exit_probability_matches_direct_gaussian_mc():
    """História gaussiana iid → prob. de sair de ±10% em 60d pelo bootstrap
    (via engine, primeira saída = 1º rebalance) deve bater com o MC direto
    da MESMA gaussiana (validação contra caso conhecido, sem engine)."""
    sigma, H, W = 0.02, 60, 0.10
    s = _gaussian_series(n=600, sigma=sigma, seed=11)

    # bootstrap + engine
    stats = compute_range_stats(
        s, capital=1000.0, range_width=W, costs=CostParams(),
        hedge_ratio=0.0, horizon_days=H, n_paths=300,
        widths_pct=(10.0,), seed=5,
    )
    p_boot = stats["selected"]["prob_exit_horizon_pct"]

    # MC direto (mesma distribuição, checagem pura de preço)
    rng = random.Random(99)
    n_mc, exits = 4000, 0
    for _ in range(n_mc):
        x = 0.0
        for _ in range(H):
            x += rng.gauss(0.0, sigma)
            if not (math.log(1 - W) <= x <= math.log(1 + W)):
                exits += 1
                break
    p_direct = exits / n_mc * 100

    assert p_boot == pytest.approx(p_direct, abs=6.0), \
        f"bootstrap {p_boot}% vs MC direto {p_direct}%"


def test_zero_vol_never_exits():
    s = _flat_series()
    stats = compute_range_stats(
        s, 1000.0, 0.10, CostParams(), 0.0,
        horizon_days=60, n_paths=50, widths_pct=(10.0,), seed=1,
    )
    sel = stats["selected"]
    assert sel["prob_exit_horizon_pct"] == 0.0
    assert sel["time_in_range_pct"]["p50"] == 100.0
    assert sel["rebalances"]["mean"] == 0.0


# ───── trade-off: propriedades qualitativas ─────

def test_tradeoff_wider_range_stays_longer_rebalances_less():
    s = _gaussian_series(n=500, sigma=0.025, seed=17)
    stats = compute_range_stats(
        s, 1000.0, 0.10, CostParams(), 1.0,
        horizon_days=90, n_paths=120, widths_pct=(5.0, 10.0, 20.0), seed=2,
    )
    t = {row["width_pct"]: row for row in stats["tradeoff"]}
    assert t[5.0]["time_in_range_p50_pct"] < t[10.0]["time_in_range_p50_pct"] \
        < t[20.0]["time_in_range_p50_pct"]
    assert t[5.0]["rebalances_mean"] > t[10.0]["rebalances_mean"] \
        > t[20.0]["rebalances_mean"]
    for row in stats["tradeoff"]:
        p = row["net_return_ann_pct"]
        assert p["p10"] <= p["p50"] <= p["p90"]


def test_same_paths_across_widths_common_variance():
    """Mesma seed → o selected (±10%) e a linha 10% do tradeoff são idênticos
    (variância comum: mesmos caminhos p/ todas as larguras)."""
    s = _gaussian_series(n=400, sigma=0.02, seed=23)
    stats = compute_range_stats(
        s, 1000.0, 0.10, CostParams(), 1.0,
        horizon_days=60, n_paths=80, widths_pct=(10.0,), seed=9,
    )
    sel = stats["selected"]
    row = stats["tradeoff"][0]
    assert row["net_return_ann_pct"] == sel["net_return_ann_pct"]
    assert row["time_in_range_p50_pct"] == sel["time_in_range_pct"]["p50"]


# ───── endpoint ─────

def _fake_market(n_days=400):
    return {"schema": 2, "pair": "cbBTC/USDC", "pool": "uniswap_v3_base",
            "model": "univ3", "model_params": {}, "chain": "Base",
            "data_notes": [], "fetched_at": 0,
            "fetched_at_iso": "2026-07-04T00:00:00+00:00",
            "series": _gaussian_series(n=n_days, sigma=0.02, seed=31),
            "sources": {}}


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router, prefix="/api/range-stats")
    return TestClient(app)


def _req(**over):
    base = {"pair": "cbBTC/USDC", "pool": "uniswap_v3_base", "window": "last_12m",
            "capital_usd": 1000, "range_width_pct": 10,
            "hedge_enabled": True, "hedge_ratio_pct": 100,
            "horizon_days": 30, "n_paths": 60}
    base.update(over)
    return base


def test_endpoint_shape(client):
    async def fake(*a, **kw):
        return _fake_market()
    with patch("routes.range_stats.load_market", new=fake):
        r = client.post("/api/range-stats", json=_req())
    assert r.status_code == 200
    b = r.json()
    assert b["method"]["kind"] == "block_bootstrap"
    sel = b["selected"]
    for k in ("time_in_range_pct", "prob_exit_horizon_pct", "net_return_ann_pct",
              "fee_apr_captured_pct", "il_ann_pct", "rebalances",
              "rebalance_cost_usd", "skipped_min_order_mean"):
        assert k in sel
    assert len(b["tradeoff"]) == 7
    assert b["market"]["low_sample_warning"] is None   # 365d de janela
    assert len(b["regimes"]) >= 1
    for reg in b["regimes"]:
        assert "net_return_ann_p50_pct" in reg and "prob_exit_horizon_pct" in reg


def test_endpoint_low_sample_warning(client):
    async def fake(*a, **kw):
        return _fake_market(n_days=90)   # série curta tipo Meteora
    with patch("routes.range_stats.load_market", new=fake):
        r = client.post("/api/range-stats", json=_req(window="full"))
    assert r.status_code == 200
    b = r.json()
    assert b["market"]["low_sample_warning"] is not None
    assert "dias" in b["market"]["low_sample_warning"]


def test_endpoint_window_fallback(client):
    async def fake(*a, **kw):
        return _fake_market(n_days=90)
    with patch("routes.range_stats.load_market", new=fake):
        r = client.post("/api/range-stats", json=_req(window="last_12m"))
    assert r.status_code == 200
    assert r.json()["market"]["window_fallback"] is True


def test_endpoint_rejects_bad_inputs(client):
    r = client.post("/api/range-stats", json=_req(n_paths=10_000))
    assert r.status_code == 422
    r = client.post("/api/range-stats", json=_req(horizon_days=5))
    assert r.status_code == 422
