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


def test_compute_summary_excludes_untracked_from_totals():
    """Falha ≠ prejuízo: posição UNKNOWN fica fora de capital/pnl/APR."""
    from core.portfolio_tracker.base import make_empty_state
    cfg = PositionConfig(
        position_id="u:1", protocol_kind="pendle_pt", chain_id=42161,
        contract_address="0x0", asset_symbol="sUSDe", principal_usd=150.0,
        label="PT sem leitura",
    )
    states = [
        _mk_state(pos_id="a", principal=100, current=110, apy=0.06),
        make_empty_state(cfg, "pendle_pt", "rpc_err:Timeout"),
    ]
    s = compute_summary("0xw", states)
    assert s.capital_invested_usd == 100      # não 250
    assert s.current_value_usd == 110         # não afundado pelo $0 da falha
    assert s.total_pnl_usd == 10              # não -140
    assert s.position_count == 2
    assert s.tracked_count == 1
    assert s.untracked_capital_usd == 150.0
    assert s.unknown_count == 1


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


def test_alert_untracked_current_no_capital_alerts():
    """RPC caiu → NENHUM alerta de capital, só read_failure informativo."""
    from core.portfolio_tracker.base import make_empty_state
    cfg = PositionConfig(
        position_id="a", protocol_kind="morpho_vault", chain_id=8453,
        contract_address="0xabc", asset_symbol="USDC", principal_usd=100.0,
        label="Test",
    )
    current = [make_empty_state(cfg, "morpho_vault", "rpc_err:Timeout")]
    prev = {"a": {"apy_current": 0.10, "current_value_usd": 100, "status": "healthy"}}
    prev_24h = {"a": {"apy_current": 0.10, "current_value_usd": 100, "status": "healthy"}}
    alerts = compute_alerts("0xw", current, prev, prev_24h)
    kinds = {a.kind for a in alerts}
    assert "position_disappeared" not in kinds
    assert "capital_drop_24h" not in kinds
    assert "status_flip" not in kinds
    assert kinds == {"read_failure"}
    assert alerts[0].severity == "warning"


def test_alert_untracked_prev_no_false_alerts():
    """Snapshot anterior era falha (unknown) → não comparar contra ele."""
    current = [_mk_state(pos_id="a", current=95, principal=100, status="healthy")]
    prev = {"a": {"apy_current": 0.0, "current_value_usd": 0, "status": "unknown"}}
    prev_24h = {"a": {"apy_current": 0.0, "current_value_usd": 0, "status": "unknown"}}
    alerts = compute_alerts("0xw", current, prev, prev_24h)
    assert alerts == []


def test_alert_apy_drop_skipped_when_fallback():
    """APY fallback é constante — comparar contra live geraria drop falso."""
    s = _mk_state(pos_id="a", apy=0.04, status="healthy")
    s.raw_data["apy_source"] = "fallback"
    prev = {"a": {"apy_current": 0.10, "current_value_usd": 100, "status": "healthy"}}
    alerts = compute_alerts("0xw", [s], prev)
    assert all(a.kind != "apy_drop" for a in alerts)


def test_alert_out_of_range_gamma():
    s = _mk_state(pos_id="g", current=195, principal=200, status="warning",
                  proto="gamma_hypervisor")
    s.raw_data.update({"in_range": False, "current_price": 72000.0,
                       "base_lower_price": 60000.0, "base_upper_price": 65000.0})
    alerts = compute_alerts("0xw", [s], {})
    oor = [a for a in alerts if a.kind == "out_of_range"]
    assert len(oor) == 1
    assert oor[0].severity == "warning"
    assert "rebalancear" in oor[0].message


def test_alert_maturity_near_warning_and_critical():
    s_warn = _mk_state(pos_id="pt1", proto="pendle_pt")
    s_warn.raw_data["days_to_maturity"] = 10.0
    s_crit = _mk_state(pos_id="pt2", proto="pendle_pt")
    s_crit.raw_data["days_to_maturity"] = 2.0
    s_far = _mk_state(pos_id="pt3", proto="pendle_pt")
    s_far.raw_data["days_to_maturity"] = 83.0

    alerts = compute_alerts("0xw", [s_warn, s_crit, s_far], {})
    mat = {a.position_id: a for a in alerts if a.kind == "maturity_near"}
    assert set(mat.keys()) == {"pt1", "pt2"}
    assert mat["pt1"].severity == "warning"
    assert mat["pt2"].severity == "critical"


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


def test_storage_history_no_double_count_same_hour():
    """2 snapshots na mesma hora → usa o ÚLTIMO, não soma ($105+$107 ≠ $212)."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    try:
        storage.init_schema(db_path)
        storage.save_snapshot("0xw", [_mk_state(pos_id="a", current=105)], db_path=db_path)
        storage.save_snapshot("0xw", [_mk_state(pos_id="a", current=107)], db_path=db_path)
        hist = storage.get_equity_history("0xw", period_days=30, db_path=db_path)
        assert len(hist) == 1
        assert hist[0]["total_current_value_usd"] == 107  # último, não 212
    finally:
        if db_path.exists():
            db_path.unlink()


def test_storage_history_excludes_never_known_positions():
    """Posição que nunca teve leitura fica fora (não soma $0 falso)."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    try:
        storage.init_schema(db_path)
        states = [
            _mk_state(pos_id="a", principal=100, current=105),
            _mk_state(pos_id="b", principal=200, current=0, status="unknown"),
        ]
        storage.save_snapshot("0xw", states, db_path=db_path)
        hist = storage.get_equity_history("0xw", period_days=30, db_path=db_path)
        assert len(hist) == 1
        assert hist[0]["total_current_value_usd"] == 105   # sem o $0 falso
        assert hist[0]["total_principal_usd"] == 100
    finally:
        if db_path.exists():
            db_path.unlink()


def test_storage_history_carries_forward_on_read_failure():
    """RPC falha numa hora → usa último valor conhecido, não mergulho de -$200."""
    from datetime import datetime, timezone, timedelta
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    try:
        storage.init_schema(db_path)
        t0 = datetime.now(timezone.utc) - timedelta(hours=2)
        # hora 0: ambas com leitura ($105 + $200 = $305)
        storage.save_snapshot("0xw", [
            _mk_state(pos_id="a", principal=100, current=105),
            _mk_state(pos_id="b", principal=200, current=200),
        ], db_path=db_path, timestamp=t0.isoformat())
        # hora 1: b falha (unknown, $0) — deve carregar os $200 anteriores
        storage.save_snapshot("0xw", [
            _mk_state(pos_id="a", principal=100, current=106),
            _mk_state(pos_id="b", principal=200, current=0, status="unknown"),
        ], db_path=db_path, timestamp=(t0 + timedelta(hours=1)).isoformat())
        hist = storage.get_equity_history("0xw", period_days=30, db_path=db_path)
        assert len(hist) == 2
        assert hist[0]["total_current_value_usd"] == 305
        assert hist[1]["total_current_value_usd"] == 306   # 106 + 200 carry, NÃO 106
    finally:
        if db_path.exists():
            db_path.unlink()


def test_storage_has_recent_alert_dedup():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    try:
        storage.init_schema(db_path)
        assert not storage.has_recent_alert("0xw", "a", "out_of_range", db_path=db_path)
        storage.save_alert("0xw", "a", "out_of_range", "warning", "msg", db_path=db_path)
        assert storage.has_recent_alert("0xw", "a", "out_of_range", db_path=db_path)
        assert not storage.has_recent_alert("0xw", "a", "apy_drop", db_path=db_path)
        assert not storage.has_recent_alert("0xw", "b", "out_of_range", db_path=db_path)
    finally:
        if db_path.exists():
            db_path.unlink()


def test_storage_purge_old_snapshots():
    from datetime import datetime, timezone, timedelta
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    try:
        storage.init_schema(db_path)
        old_ts = (datetime.now(timezone.utc) - timedelta(days=500)).isoformat()
        storage.save_snapshot("0xw", [_mk_state(pos_id="old")], db_path=db_path, timestamp=old_ts)
        storage.save_snapshot("0xw", [_mk_state(pos_id="new")], db_path=db_path)
        n = storage.purge_old_snapshots(retention_days=400, db_path=db_path)
        assert n == 1
        latest = storage.get_latest_per_position("0xw", db_path=db_path)
        assert "new" in latest and "old" not in latest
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


def test_endpoint_latest_returns_full_states_and_summary(client):
    import json as _json
    state = _mk_state(pos_id="a", principal=100, current=110, apy=0.08)
    row = {"position_id": "a", "timestamp": "2026-07-04T12:00:00+00:00",
           "raw_json": _json.dumps(state.to_dict())}
    with patch("routes.portfolio.get_latest_per_position", return_value={"a": row}):
        r = client.get(f"/api/portfolio/latest?wallet=0x{'f'*40}")
    assert r.status_code == 200
    body = r.json()
    assert body["timestamp"] == "2026-07-04T12:00:00+00:00"
    assert body["positions"][0]["label"] == "Test"
    assert body["summary"]["current_value_usd"] == 110


def test_endpoint_latest_empty_db(client):
    with patch("routes.portfolio.get_latest_per_position", return_value={}):
        r = client.get(f"/api/portfolio/latest?wallet=0x{'f'*40}")
    assert r.status_code == 200
    body = r.json()
    assert body["timestamp"] is None
    assert body["positions"] == []
    assert body["summary"] is None


def test_endpoint_hedge_with_range(client):
    import json as _json
    state = _mk_state(pos_id="g", principal=200, current=195,
                      proto="gamma_hypervisor")
    state.raw_data = {
        "user_amt0": 0.001, "user_amt1": 95.0,
        "price0": 100_000.0, "price1": 1.0,
        "in_range": True, "current_price": 100_000.0,
        "base_lower_price": 80_000.0, "base_upper_price": 120_000.0,
    }
    row = {"position_id": "g", "timestamp": "2026-07-04T12:00:00+00:00",
           "raw_json": _json.dumps(state.to_dict())}
    with patch("routes.portfolio.get_latest_per_position", return_value={"g": row}):
        r = client.get(f"/api/portfolio/hedge?wallet=0x{'f'*40}")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True
    assert body["hedge"]["delta_qty_token0"] == 0.001
    assert body["hedge"]["delta_notional_usd"] == pytest.approx(100.0)
    assert body["hedge"]["suggested_short_qty"] == 0.001
    assert body["lp_value_usd"] == pytest.approx(195.0)
    proj = body["il_projection"]
    assert len(proj) == 7
    zero = next(p for p in proj if p["price_move_pct"] == 0)
    assert zero["il_pct"] == pytest.approx(0.0, abs=0.01)
    # IL sempre <= 0 pra qualquer movimento (LP nunca ganha vs hold, sem fees)
    assert all(p["il_pct"] <= 0.01 for p in proj)


def test_endpoint_hedge_unavailable_without_snapshot(client):
    with patch("routes.portfolio.get_latest_per_position", return_value={}):
        r = client.get(f"/api/portfolio/hedge?wallet=0x{'f'*40}")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is False
    assert body["note"]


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
