"""Tests do simulador LP+hedge — engine, cenários e endpoints."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))

from core.simulator.engine import CostParams, run_lp_hedge, run_carry, breakeven_curve
from core.simulator.scenarios import scenario_table
from core.simulator.data import make_windows, slice_window
from routes.simulate import router


# ───── séries sintéticas ─────

def _flat_series(days=90, price=100_000.0, fee_apr=36.5, funding=0.0001):
    return [{"date": f"2026-{(i//30)+1:02d}-{(i%30)+1:02d}", "close": price,
             "fee_apr": fee_apr, "funding": funding} for i in range(days)]


def _trend_series(days=10, p0=100_000.0, total_move=0.10):
    return [{"date": f"2026-01-{i+1:02d}", "close": p0 * (1 + total_move * i / (days - 1)),
             "fee_apr": 0.0, "funding": 0.0} for i in range(days)]


def _whipsaw_series(p0=100_000.0):
    up = [{"date": f"2026-01-{i+1:02d}", "close": p0 * (1 + 0.10 * i / 9),
           "fee_apr": 0.0, "funding": 0.0} for i in range(10)]
    down = [{"date": f"2026-02-{i+1:02d}", "close": p0 * (1.10 - 0.10 * i / 9),
             "fee_apr": 0.0, "funding": 0.0} for i in range(10)]
    return up + down


# ───── engine: propriedades validadas contra teoria ─────

def test_flat_market_earns_fees_and_funding():
    """Mercado parado: retorno = fees + funding − custos de entrada, sem IL."""
    r = run_lp_hedge(1000, 0.10, _flat_series(days=365), CostParams(), 1.0)
    assert r.il_gamma_usd == pytest.approx(0.0, abs=0.5)
    assert r.lp_fees_usd > 200          # ~36.5% de 800
    assert r.funding_usd > 10           # ~3.65% do notional (~$400)
    assert r.net_return_pct > 20
    assert r.n_rebalances == 0
    assert not r.liquidated


def test_smooth_trend_small_gamma_loss():
    """+10% suave: perda pequena (vol realizada baixa) — verificado na validação."""
    r = run_lp_hedge(1000, 0.10, _trend_series(), CostParams(), 1.0)
    assert -1.5 < r.net_return_pct < 0


def test_whipsaw_costs_more_than_smooth_trend():
    """Ida-e-volta ±10%: perda ∝ variância realizada, maior que trend suave."""
    r_smooth = run_lp_hedge(1000, 0.10, _trend_series(), CostParams(), 1.0)
    r_whip = run_lp_hedge(1000, 0.10, _whipsaw_series(), CostParams(), 1.0)
    assert r_whip.net_pnl_usd < r_smooth.net_pnl_usd < 0


def test_hedge_ratio_zero_is_directional():
    """LP nua num trend de alta GANHA (exposição direcional aberta)."""
    up = _trend_series(days=10, total_move=0.08)
    naked = run_lp_hedge(1000, 0.10, up, CostParams(), 0.0)
    hedged = run_lp_hedge(1000, 0.10, up, CostParams(), 1.0)
    assert naked.net_pnl_usd > hedged.net_pnl_usd
    assert naked.funding_usd == 0.0
    assert naked.perp_fees_usd == 0.0


def test_partial_hedge_between_extremes():
    """hedge 50%: P&L direcional entre LP nua e delta-neutro."""
    down = _trend_series(days=10, total_move=-0.08)
    naked = run_lp_hedge(1000, 0.10, down, CostParams(), 0.0)
    half = run_lp_hedge(1000, 0.10, down, CostParams(), 0.5)
    full = run_lp_hedge(1000, 0.10, down, CostParams(), 1.0)
    assert naked.net_pnl_usd < half.net_pnl_usd < full.net_pnl_usd


def test_min_order_skips_small_capital():
    """$100 pula ajustes de hedge < $10; $5000 não."""
    ws = _whipsaw_series()
    small = run_lp_hedge(100, 0.10, ws, CostParams(), 1.0)
    big = run_lp_hedge(5000, 0.10, ws, CostParams(), 1.0)
    assert small.n_skipped_min_order > 0
    assert big.n_skipped_min_order == 0


def test_engine_input_validation():
    with pytest.raises(ValueError):
        run_lp_hedge(1000, 0.10, [], CostParams(), 1.0)
    with pytest.raises(ValueError):
        run_lp_hedge(1000, 1.5, _flat_series(10), CostParams(), 1.0)
    with pytest.raises(ValueError):
        run_lp_hedge(1000, 0.10, _flat_series(10), CostParams(), 1.5)


def test_carry_is_price_neutral():
    """Carry sem funding: resultado idêntico em alta e em queda (delta 0)."""
    up = _trend_series(days=30, total_move=0.30)
    down = _trend_series(days=30, total_move=-0.30)
    r_up = run_carry(1000, up, CostParams())
    r_down = run_carry(1000, down, CostParams())
    assert r_up.net_pnl_usd == pytest.approx(r_down.net_pnl_usd, abs=0.01)
    assert r_up.il_gamma_usd == 0.0


def test_carry_earns_funding():
    s = _flat_series(days=365, funding=0.0003)  # ~11% a.a.
    r = run_carry(1000, s, CostParams())
    assert r.funding_usd > 60   # ~11% de ~$700 de notional
    assert r.net_return_pct > 5
    assert r.lp_fees_usd == 0.0


def test_breakeven_curve_shape():
    bc = breakeven_curve(0.10, _flat_series(days=180), CostParams(), 1.0)
    assert len(bc["points"]) == 7
    assert bc["breakeven_capital"] == 50  # flat market: tudo positivo
    assert "note" in bc


# ───── cenários ─────

def test_scenario_zero_move_zero_pnl():
    t = scenario_table(200, 100_000, 0.10, 1.0)
    zero = next(r for r in t if r["price_move_pct"] == 0)
    assert zero["lp_pnl_usd"] == 0.0
    assert zero["combined_pnl_usd"] == 0.0


def test_scenario_hedge_flattens_small_moves():
    """Hedge total: |P&L| em ±5% muito menor que LP nua na queda."""
    hedged = scenario_table(200, 100_000, 0.10, 1.0)
    naked = scenario_table(200, 100_000, 0.10, 0.0)
    h5 = next(r for r in hedged if r["price_move_pct"] == -5)
    n5 = next(r for r in naked if r["price_move_pct"] == -5)
    assert abs(h5["combined_pnl_usd"]) < abs(n5["combined_pnl_usd"]) / 3
    # hedge nunca vira lucro em movimento (IL puro <= 0)
    assert all(r["combined_pnl_usd"] <= 0.01 for r in hedged)


# ───── janelas ─────

def test_make_windows_and_slice():
    s = _flat_series(days=500)
    ws = make_windows(s)
    keys = [w["key"] for w in ws]
    assert "last_12m" in keys and "full" in keys and "prev_period" in keys
    assert len(slice_window(s, "last_12m")) == 365
    assert len(slice_window(s, "prev_period")) == 135
    assert len(slice_window(s, "full")) == 500


def test_make_windows_short_series_no_prev():
    ws = make_windows(_flat_series(days=200))
    keys = [w["key"] for w in ws]
    assert "prev_period" not in keys  # <30 dias no resto


# ───── endpoints ─────

@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router, prefix="/api/simulate")
    return TestClient(app)


def _fake_market(*args, **kwargs):
    return {"pair": "cbBTC/USDC", "pool": "uniswap_v3_base",
            "fetched_at": 0, "fetched_at_iso": "2026-07-04T00:00:00+00:00",
            "series": _flat_series(days=400),
            "sources": {"klines": "BTCUSDT", "funding": "hyperliquid:BTC",
                        "fees": "defillama:test"}}


def test_endpoint_simulate_full_shape(client):
    async def fake(*a, **kw):
        return _fake_market()
    with patch("routes.simulate.load_market", new=fake):
        r = client.post("/api/simulate", json={
            "pair": "cbBTC/USDC", "pool": "uniswap_v3_base",
            "capital_usd": 100, "range_width_pct": 10,
            "hedge_enabled": True, "hedge_ratio_pct": 100,
            "window": "last_12m",
        })
    assert r.status_code == 200
    body = r.json()
    assert "disclaimer" in body and "recomendação" in body["disclaimer"]
    res = body["result"]
    for k in ("net_return_pct", "annualized_pct", "lp_fees_usd", "il_gamma_usd",
              "equity_curve", "liquidated"):
        assert k in res
    assert len(res["equity_curve"]) <= 201
    assert len(body["scenarios"]) == 13
    assert {w["key"] for w in body["windows"]} >= {"last_12m", "full"}
    for w in body["windows"]:
        assert "lp_only_ann_pct" in w and "carry_ann_pct" in w
    assert len(body["breakeven"]["points"]) == 7
    assert set(body["comparison"].keys()) == {"lp_only", "lp_hedge", "carry"}
    # comparison não deve carregar curva (payload)
    assert "equity_curve" not in body["comparison"]["lp_only"]


def test_endpoint_simulate_hedge_off(client):
    async def fake(*a, **kw):
        return _fake_market()
    with patch("routes.simulate.load_market", new=fake):
        r = client.post("/api/simulate", json={
            "pair": "cbBTC/USDC", "pool": "uniswap_v3_base",
            "capital_usd": 1000, "range_width_pct": 10,
            "hedge_enabled": False, "hedge_ratio_pct": 100,
            "window": "full",
        })
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["funding_usd"] == 0.0
    assert res["perp_fees_usd"] == 0.0


def test_endpoint_unknown_window_falls_back_to_full():
    """Janela indisponível pro pool (ex.: Meteora só 90d) → usa 'full' e
    SINALIZA o fallback na resposta (nunca falha silenciosamente)."""
    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(router, prefix="/api/simulate")
    client = TestClient(app)

    async def fake(*a, **kw):
        return _fake_market()
    with patch("routes.simulate.load_market", new=fake):
        r = client.post("/api/simulate", json={
            "pair": "cbBTC/USDC", "pool": "uniswap_v3_base",
            "capital_usd": 100, "range_width_pct": 10,
            "hedge_enabled": True, "hedge_ratio_pct": 100,
            "window": "inexistente",
        })
    assert r.status_code == 200
    body = r.json()
    assert body["market"]["window_fallback"] is True
    assert body["market"]["window"]["key"] == "full"


def test_endpoint_rejects_bad_inputs(client):
    r = client.post("/api/simulate", json={
        "pair": "cbBTC/USDC", "pool": "uniswap_v3_base",
        "capital_usd": 1,  # < 10
        "range_width_pct": 10, "hedge_enabled": True,
        "hedge_ratio_pct": 100, "window": "full",
    })
    assert r.status_code == 422


def test_endpoint_unknown_pair(client):
    r = client.post("/api/simulate", json={
        "pair": "DOGE/USDC", "pool": "uniswap_v3_base",
        "capital_usd": 100, "range_width_pct": 10,
        "hedge_enabled": True, "hedge_ratio_pct": 100, "window": "full",
    })
    assert r.status_code == 400
