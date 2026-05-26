"""Tests para utils/telegram_portfolio_handler + scheduler diff loops."""
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.portfolio_tracker.base import PositionState, PositionStatus, ProtocolKind
from core.portfolio_tracker.aggregator import compute_summary
from core.portfolio_tracker.scheduler import run_snapshot_cycle, run_daily_summary
from utils.telegram_portfolio_handler import (
    format_portfolio_message, build_portfolio_keyboard, handle_portfolio_command,
)


def _mk_state(pos_id, principal, current, apy=0.06, status="healthy"):
    pnl = current - principal
    pct = (pnl / principal * 100) if principal > 0 else 0
    return PositionState(
        position_id=pos_id, protocol="morpho_vault", chain="Base",
        chain_id=8453, asset_symbol="USDC", contract_address="0xabc",
        principal_usd=principal, current_value_usd=current,
        unrealized_pnl_usd=pnl, unrealized_pnl_pct=pct,
        apy_current=apy, status=status,
        last_updated="2026-05-25T22:00:00+00:00",
        label=f"Test {pos_id}",
    )


# ───── format_portfolio_message ─────

def test_format_portfolio_message_with_positions():
    states = [_mk_state("a", 100, 110), _mk_state("b", 200, 195, status="warning")]
    summary = compute_summary("0xw", states)
    msg = format_portfolio_message(summary.to_dict(), states, alerts=[])
    assert "Portfolio" in msg
    assert "+5.00" in msg or "5.00%" in msg or "$5.00" in msg
    assert "Test a" in msg
    assert "Test b" in msg


def test_format_portfolio_message_empty():
    msg = format_portfolio_message({}, [], [])
    assert "vazio" in msg.lower()


def test_format_portfolio_message_includes_critical_alerts():
    states = [_mk_state("a", 100, 90)]
    summary = compute_summary("0xw", states)
    alerts = [
        {"severity": "critical", "message": "Capital caiu 10% em 24h"},
        {"severity": "warning", "message": "APY caiu"},
    ]
    msg = format_portfolio_message(summary.to_dict(), states, alerts)
    assert "🚨" in msg
    assert "Capital caiu" in msg


# ───── keyboard ─────

def test_keyboard_has_refresh_and_dashboard():
    kb = build_portfolio_keyboard()
    flat = [btn for row in kb for btn in row]
    has_refresh = any("Refresh" in b.get("text", "") for b in flat)
    has_dash = any(b.get("url") for b in flat)
    assert has_refresh and has_dash


# ───── handle_portfolio_command ─────

@pytest.mark.asyncio
async def test_handle_portfolio_no_wallet_returns_hint():
    send_mock = AsyncMock()
    with patch("utils.telegram_portfolio_handler.get_wallet_address", return_value=None):
        await handle_portfolio_command(chat_id=12345, send_func=send_mock)
    send_mock.assert_called_once()
    args = send_mock.call_args
    assert "wallet" in args.args[1].lower() or "PERSONAL" in args.args[1]


@pytest.mark.asyncio
async def test_handle_portfolio_with_wallet_calls_send():
    send_mock = AsyncMock()
    async def fake_scan(wallet):
        return [_mk_state("a", 100, 105)]
    def fake_alerts(wallet, hours): return []
    await handle_portfolio_command(
        chat_id=12345, send_func=send_mock, wallet="0x" + "a" * 40,
        scan_fn=fake_scan, alerts_fn=fake_alerts,
    )
    send_mock.assert_called_once()
    args = send_mock.call_args
    assert args.kwargs.get("parse_mode") == "Markdown"
    assert "Portfolio" in args.args[1]
    # inline keyboard presente
    assert "reply_markup" in args.kwargs


@pytest.mark.asyncio
async def test_handle_portfolio_handles_exception():
    send_mock = AsyncMock()
    async def broken_scan(wallet): raise RuntimeError("boom")
    def empty_alerts(wallet, hours): return []
    await handle_portfolio_command(
        chat_id=12345, send_func=send_mock, wallet="0x" + "a" * 40,
        scan_fn=broken_scan, alerts_fn=empty_alerts,
    )
    send_mock.assert_called_once()
    assert "Erro" in send_mock.call_args.args[1]


# ───── scheduler ─────

@pytest.mark.asyncio
async def test_run_snapshot_cycle_persists_and_returns_summary(monkeypatch):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    monkeypatch.setenv("PORTFOLIO_TRACKER_DB", str(db_path))
    try:
        async def fake_scan(wallet):
            return [_mk_state("a", 100, 105), _mk_state("b", 200, 198)]
        with patch("core.portfolio_tracker.scheduler.scan_all_positions", new=fake_scan):
            result = await run_snapshot_cycle(wallet="0x" + "a" * 40)
        assert result["n_positions"] == 2
        assert "summary" in result
    finally:
        if db_path.exists():
            db_path.unlink()


@pytest.mark.asyncio
async def test_run_daily_summary_builds_message():
    send_mock = AsyncMock()
    async def fake_scan(wallet):
        return [_mk_state("a", 100, 110)]
    with patch("core.portfolio_tracker.scheduler.scan_all_positions", new=fake_scan):
        msg = await run_daily_summary(wallet="0x" + "a" * 40, send_fn=send_mock)
    assert "Portfolio diário" in msg
    send_mock.assert_called_once()
