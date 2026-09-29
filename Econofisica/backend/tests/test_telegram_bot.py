"""Testes para backend/core/telegram_bot.py (handler /status + dispatcher)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.core import telegram_bot


# ── Fixtures ────────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_robots():
    """Lista de RobotModel-like com 3 ativos + 1 stopped."""
    bots = []
    for i, (name, sym, status, cap_init, cap_cur) in enumerate([
        ("BTC_top1", "BTCUSDT", "active",  10000.0, 10250.0),
        ("BTC_top2", "BTCUSDT", "active",  10000.0,  9800.0),
        ("ETH_top1", "ETHUSDT", "active",  10000.0, 10100.0),
        ("OLD_bot",  "BNBUSDT", "stopped", 10000.0,  9500.0),
    ]):
        b = MagicMock()
        b.id = f"id-{i}"; b.name = name; b.symbol = sym; b.status = status
        b.capital_initial = cap_init; b.capital_current = cap_cur
        b.created_at = datetime.now(timezone.utc)
        bots.append(b)
    return bots


# ── build_status_message ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_status_message_empty_when_no_robots():
    """Sem robôs no DB → mensagem de fallback."""
    sess = MagicMock()
    sess.__aenter__ = AsyncMock(return_value=sess)
    sess.__aexit__ = AsyncMock(return_value=False)
    res = MagicMock()
    scalars = MagicMock()
    scalars.all = MagicMock(return_value=[])
    res.scalars = MagicMock(return_value=scalars)
    sess.execute = AsyncMock(return_value=res)

    with patch("backend.database.db.AsyncSessionLocal", return_value=sess):
        msg = await telegram_bot.build_status_message()
    assert "Nenhum robô cadastrado" in msg


@pytest.mark.asyncio
async def test_status_message_lists_active_bots_with_metrics(fake_robots):
    """Lista os bots ativos + sumário + DD agregado + cabeçalho."""
    from backend.core import robot_runner

    # Mock AsyncSessionLocal
    fake_session = MagicMock()
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=False)
    res = MagicMock()
    scalars = MagicMock()
    scalars.all = MagicMock(return_value=fake_robots)
    res.scalars = MagicMock(return_value=scalars)
    fake_session.execute = AsyncMock(return_value=res)

    # Mock runner state
    saved_running = dict(robot_runner._running_robots)
    saved_peak = robot_runner._agg_equity_peak
    saved_peak_set = robot_runner._agg_equity_peak_set
    try:
        # 3 ativos no runner
        for b in fake_robots[:3]:
            t = MagicMock(); t.done = MagicMock(return_value=False)
            robot_runner._running_robots[b.id] = {"task": t, "executor": MagicMock()}
        robot_runner._agg_equity_peak = 30350.0
        robot_runner._agg_equity_peak_set = frozenset(b.id for b in fake_robots[:3])

        # get_robot_stats devolve dict per-bot (com unrealized + trades)
        def fake_stats(rid):
            mapping = {
                "id-0": {"capital_current": 10250.0, "unrealized_pnl": 50.0,
                         "win_rate": 60.0, "total_trades": 10, "max_drawdown_pct": 1.5},
                "id-1": {"capital_current": 9800.0, "unrealized_pnl": -20.0,
                         "win_rate": 40.0, "total_trades": 12, "max_drawdown_pct": 2.5},
                "id-2": {"capital_current": 10100.0, "unrealized_pnl": 0.0,
                         "win_rate": 55.0, "total_trades": 8, "max_drawdown_pct": 1.0},
            }
            return mapping.get(rid)
        with patch.object(robot_runner, "get_robot_stats", side_effect=fake_stats), \
             patch("backend.database.db.AsyncSessionLocal", return_value=fake_session):
            msg = await telegram_bot.build_status_message()
    finally:
        robot_runner._running_robots.clear()
        robot_runner._running_robots.update(saved_running)
        robot_runner._agg_equity_peak = saved_peak
        robot_runner._agg_equity_peak_set = saved_peak_set

    # Sumário
    assert "Status Econofisica" in msg
    assert "Ativos: *3/4*" in msg, f"contagem ativos ausente: {msg[:300]}"
    # Robôs por nome
    assert "BTC\\_top1" in msg
    assert "BTC\\_top2" in msg
    assert "ETH\\_top1" in msg
    assert "OLD\\_bot" in msg  # stopped também aparece
    # Métricas: equity e P&L com valores
    assert "$10,250.00" in msg or "$10,250" in msg
    assert "$9,800.00" in msg or "$9,800" in msg
    # win_rate e n_trades aparecem
    assert "10t" in msg or "8t" in msg
    # DD agregado: peak=30350, eq_atual_active=10250+9800+10100=30150 → DD≈0.66%; +9500(stopped)=39650 total
    assert "DD agregado" in msg
    # Kill-switch armado (peak setado + running ativo)
    assert "kill-switch armado" in msg


# ── handle_command dispatcher ──────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_handle_command_status_calls_send():
    """/status → build_status_message + _send."""
    client = MagicMock()
    sent = []
    async def fake_send(c, chat_id, text):
        sent.append((chat_id, text)); return True
    async def fake_build():
        return "FAKE_STATUS_TEXT"
    with patch.object(telegram_bot, "_send", new=fake_send), \
         patch.object(telegram_bot, "build_status_message", new=fake_build):
        await telegram_bot.handle_command(client, "999", "/status")
    assert sent and sent[0] == ("999", "FAKE_STATUS_TEXT")


@pytest.mark.asyncio
async def test_handle_command_strips_botname_in_groups():
    """`/status@bot_econofisica` em grupos deve ser tratado como `/status`."""
    sent = []
    async def fake_send(c, chat_id, text):
        sent.append((chat_id, text)); return True
    async def fake_build():
        return "OK_STATUS"
    with patch.object(telegram_bot, "_send", new=fake_send), \
         patch.object(telegram_bot, "build_status_message", new=fake_build):
        await telegram_bot.handle_command(MagicMock(), "1", "/status@econofisica_bot extra")
    assert sent and sent[0][1] == "OK_STATUS"


@pytest.mark.asyncio
async def test_handle_command_unknown():
    sent = []
    async def fake_send(c, chat_id, text):
        sent.append((chat_id, text)); return True
    with patch.object(telegram_bot, "_send", new=fake_send):
        await telegram_bot.handle_command(MagicMock(), "1", "/foobar")
    assert sent and "desconhecido" in sent[0][1]


# ── start_polling sem token ────────────────────────────────────────────────────


def test_start_polling_no_token_is_noop(monkeypatch):
    monkeypatch.setattr(telegram_bot.settings, "telegram_bot_token", None)
    monkeypatch.setattr(telegram_bot.settings, "telegram_chat_id", None)
    telegram_bot._polling_task = None
    task = telegram_bot.start_polling()
    assert task is None
