"""Tests para REST endpoints + aggregator + storage + alerts."""
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))

from core.portfolio_tracker.base import PositionState, PositionStatus, ProtocolKind
from core.portfolio_tracker.aggregator import compute_summary, scan_all_positions
from core.portfolio_tracker.positions_config import PositionConfig, POSITIONS
from core.portfolio_tracker.alerts import compute_alerts, format_alert_message_telegram
from core.portfolio_tracker import storage as storage
from routes.portfolio import router, _validate_wallet, _parse_period_to_days


# ───── helpers ─────

def _mk_state(pos_id="x", principal=100, current=104, apy=0.06, status="healthy", chain="Base", chain_id=8453, proto="morpho_vault"):
    pnl_usd = current - principal
    pnl_pct = pnl_usd / principal * 100 if principal > 0 else 0
    return PositionState(
        position_id=pos_id, protocol=proto,
        chain=chain, chain_id=chain_id, asset_symbol="USDC",
        contract_address="0xabc", principal_usd=principal,
        current_value_usd=current, unrealized_pnl_usd=pnl_usd,
        unrealized_pnl_pct=pnl_pct, apy_current=apy, status=status,
        last_updated="2026-05-25T22:00:00+00:00", label="Test",
    )


# ───── _validate_wallet ─────

def test_validate_wallet_ok():
    w = "0x" + "a" * 40
    assert _validate_wallet(w) == w.lower()


def test_validate_wallet_rejects_short():
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        _validate_wallet("0x1234")


def test_validate_wallet_rejects_no_prefix():
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        _validate_wallet("a" * 40)


# ───── _parse_period_to_days ─────

def test_parse_period_days():
    assert _parse_period_to_days("30d") == 30
    assert _parse_period_to_days("7d") == 7
    assert _parse_period_to_days("4w") == 28
    assert _parse_period_to_days("48h") == 2
    assert _parse_period_to_days("invalid") == 30


# ───── compute_summary ─────

def test_compute_summary_aggregates_correctly():
    states = [
        _mk_state(pos_id="a", principal=100, current=110, apy=0.06, status="healthy"),
        _mk_state(pos_id="b", principal=200, current=180, apy=0.10, status="warning"),
        _mk_state(pos_id="c", principal=50, current=50, apy=0.05, status="healthy"),
    ]
    s = compute_summary("0xwallet", states)
    assert s.capital_invested_usd == 350
    assert s.current_value_usd == 340
    assert s.total_pnl_usd == -10
    assert s.position_count == 3
    assert s.healthy_count == 2
    assert s.warning_count == 1
    # APR ponderado: (100*0.06 + 200*0.10 + 50*0.05) / 350 = (6+20+2.5)/350 ≈ 0.0814
    assert s.net_apr_weighted == pytest.approx(0.0814, abs=0.0001)


def test_compute_summary_empty_states():
    s = compute_summary("0xw", [])
    assert s.capital_invested_usd == 0
    assert s.current_value_usd == 0
    assert s.position_count == 0


# ───── compute_alerts ─────

def test_alert_apy_drop_30pct():
    current = [_mk_state(pos_id="a", apy=0.04, status="healthy")]
    prev = {"a": {"apy_current": 0.10, "current_value_usd": 100, "status": "healthy"}}
    alerts = compute_alerts("0xw", current, prev)
    drop_alerts = [a for a in alerts if a.kind == "apy_drop"]
    assert len(drop_alerts) == 1
    assert drop_alerts[0].severity == "warning"


def test_alert_no_apy_drop_below_threshold():
    current = [_mk_state(pos_id="a", apy=0.08)]
    prev = {"a": {"apy_current": 0.10, "current_value_usd": 100, "status": "healthy"}}
    alerts = compute_alerts("0xw", current, prev)
    assert all(a.kind != "apy_drop" for a in alerts)


def test_alert_capital_drop_24h_critical():
    current = [_mk_state(pos_id="a", current=90, principal=100, status="warning")]
    prev_24h = {"a": {"current_value_usd": 100, "apy_current": 0.05, "status": "healthy"}}
    alerts = compute_alerts("0xw", current, {}, prev_24h)
    drops = [a for a in alerts if a.kind == "capital_drop_24h"]
    assert len(drops) == 1
    assert drops[0].severity == "critical"


def test_alert_position_disappeared():
    current = [_mk_state(pos_id="a", current=0, principal=100, status="warning")]
    prev = {"a": {"current_value_usd": 100, "apy_current": 0.05, "status": "healthy"}}
    alerts = compute_alerts("0xw", current, prev)
    disap = [a for a in alerts if a.kind == "position_disappeared"]
    assert len(disap) == 1
    assert disap[0].severity == "critical"


def test_alert_status_flip_to_critical():
    current = [_mk_state(pos_id="a", current=80, principal=100, status="critical")]
    prev = {"a": {"current_value_usd": 95, "apy_current": 0.05, "status": "healthy"}}
    alerts = compute_alerts("0xw", current, prev)
    flips = [a for a in alerts if a.kind == "status_flip"]
    assert len(flips) == 1


def test_format_alert_message_includes_top():
    from core.portfolio_tracker.alerts import Alert
    alerts = [Alert(wallet="0xw", position_id="a", kind="apy_drop",
                    severity="warning", message="APY caiu", details={})]
    msg = format_alert_message_telegram(alerts)
    assert "APY caiu" in msg
    assert "*Alertas" in msg


def test_format_alert_message_empty():
    assert format_alert_message_telegram([]) == ""


# ───── storage ─────

def test_storage_roundtrip_snapshot_and_latest():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    try:
        storage.init_schema(db_path)
        states = [
            _mk_state(pos_id="a", principal=100, current=110),
            _mk_state(pos_id="b", principal=200, current=180),
        ]
        n = storage.save_snapshot("0xw", states, db_path=db_path)
        assert n == 2
        latest = storage.get_latest_per_position("0xw", db_path=db_path)
        assert set(latest.keys()) == {"a", "b"}
        assert latest["a"]["current_value_usd"] == 110
    finally:
        if db_path.exists():
            db_path.unlink()


def test_storage_history_aggregates_by_hour():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    try:
        storage.init_schema(db_path)
        states = [_mk_state(pos_id="a", principal=100, current=105)]
        storage.save_snapshot("0xw", states, db_path=db_path)
        hist = storage.get_equity_history("0xw", period_days=30, db_path=db_path)
        assert len(hist) >= 1
        assert hist[0]["total_current_value_usd"] == 105
    finally:
        if db_path.exists():
            db_path.unlink()


# ───── endpoints ─────

@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router, prefix="/api/portfolio")
    return TestClient(app)


def test_endpoint_positions_validates_wallet(client):
    r = client.get("/api/portfolio/positions?wallet=invalid")
    assert r.status_code == 400


def test_endpoint_positions_mocked(client):
    async def mock_scan(wallet, *args, **kwargs):
        return [_mk_state(pos_id="a", principal=100, current=110)]

    with patch("routes.portfolio.scan_all_positions", new=mock_scan):
        r = client.get(f"/api/portfolio/positions?wallet=0x{'a'*40}")
    assert r.status_code == 200
    body = r.json()
    assert body["wallet"] == "0x" + "a" * 40
    assert len(body["positions"]) == 1


def test_endpoint_summary_mocked(client):
    async def mock_scan(wallet, *args, **kwargs):
        return [_mk_state(pos_id="a", principal=100, current=110, apy=0.08)]

    with patch("routes.portfolio.scan_all_positions", new=mock_scan):
        r = client.get(f"/api/portfolio/summary?wallet=0x{'b'*40}")
    assert r.status_code == 200
    body = r.json()
    assert body["capital_invested_usd"] == 100
    assert body["current_value_usd"] == 110


def test_endpoint_history_uses_storage(client):
    with patch("routes.portfolio.get_equity_history",
               return_value=[{"timestamp": "2026-05-25T20:00:00+00:00",
                              "total_current_value_usd": 1010, "total_principal_usd": 1000,
                              "total_pnl_usd": 10, "total_pnl_pct": 1.0}]):
        r = client.get(f"/api/portfolio/history?wallet=0x{'c'*40}&period=7d")
    assert r.status_code == 200
    body = r.json()
    assert body["period"] == "7d"
    assert len(body["points"]) == 1


def test_endpoint_alerts(client):
    with patch("routes.portfolio.get_recent_alerts",
               return_value=[{"kind": "apy_drop", "severity": "warning",
                              "message": "test", "triggered_at": "2026-05-25T20:00:00"}]):
        r = client.get(f"/api/portfolio/alerts?wallet=0x{'d'*40}&hours=12")
    assert r.status_code == 200
    body = r.json()
    assert body["hours"] == 12
    assert len(body["alerts"]) == 1


def test_endpoint_snapshot_runs_cycle(client):
    async def mock_cycle(wallet, *args, **kwargs):
        return {"n_positions": 9, "n_alerts": 2, "summary": {}}
    with patch("routes.portfolio.run_snapshot_cycle", new=mock_cycle):
        r = client.post(f"/api/portfolio/snapshot?wallet=0x{'e'*40}")
    assert r.status_code == 200
    body = r.json()
    assert body["n_positions"] == 9


# ───── scan_all_positions (dispatcher) ─────

@pytest.mark.asyncio
async def test_scan_all_positions_handles_exception_per_position():
    """Se um detector lança, aggregator entrega placeholder em vez de propagar."""
    cfg = PositionConfig(
        position_id="test:1", protocol_kind="morpho_vault", chain_id=8453,
        contract_address="0x0", asset_symbol="USDC", principal_usd=100,
        label="Test",
    )
    async def broken(*args, **kwargs):
        raise RuntimeError("boom")
    with patch("core.portfolio_tracker.aggregator._dispatch", new=broken):
        results = await scan_all_positions("0xw", positions=[cfg])
    assert len(results) == 1
    assert results[0].status == PositionStatus.UNKNOWN.value
    assert "dispatcher_err" in results[0].raw_data["reason"]
