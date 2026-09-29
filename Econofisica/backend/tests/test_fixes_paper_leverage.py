"""Tests para os 3 fixes (paper trading kill-switch — 2026-05-25).

Fix A: PaperExecutor.open_position aceita `leverage` e debita apenas
       margem (= notional / leverage), não o notional inteiro.
Fix B: _global_watchdog_loop usa DD do equity AGREGADO (não soma de DDs locais).
Fix C: stop_all_robots é async e sincroniza DB para status='stopped'.
"""
from __future__ import annotations

import asyncio

import pytest

from backend.core.execution.paper_executor import PaperExecutor


# ── Fix A: leverage no paper_executor ──────────────────────────────────────────


def test_fix_a_open_position_with_leverage_debits_margin_not_notional():
    """Capital 10000, position_size=100%, leverage=5 → margin=2000, capital_livre=8000."""
    px = PaperExecutor(initial_capital=10000.0)
    px._fee_rate = 0.0  # zerar fee para conta limpa
    px._slippage_model_pct = 0.0

    trade = px.open_position(
        direction="long",
        current_price=100.0,
        position_size=100.0,
        position_size_type="percent",
        leverage=5.0,
    )
    assert trade is not None, "open_position deveria suceder"
    # notional = capital * leverage * (pos%/100) = 10000 * 5 * 1.0 = 50000
    # margin = 50000 / 5 = 10000? Não — vou checar definição.
    # Spec: position_size é o tamanho DA EXPOSIÇÃO em % do capital * leverage.
    # Lendo o código novo: notional = capital * lev * (pos%/100). Com 100%, isso é
    # capital*lev=50000, e margin=notional/lev=capital=10000 → TODO o capital.
    # Para teste de 8000 livres, precisamos pos_size=20% (notional=10000, margin=2000).
    px2 = PaperExecutor(initial_capital=10000.0)
    px2._fee_rate = 0.0
    px2._slippage_model_pct = 0.0
    trade2 = px2.open_position(
        direction="long", current_price=100.0,
        position_size=20.0,  # 20% * cap * lev = 0.2 * 10000 * 5 = 10000 notional
        position_size_type="percent", leverage=5.0,
    )
    assert trade2 is not None
    # margin = 10000 / 5 = 2000 → capital livre = 8000
    assert abs(px2.capital - 8000.0) < 0.01, f"capital livre esperado=8000, got={px2.capital}"
    assert px2.position is not None
    assert abs(px2.position.usdt_in - 2000.0) < 0.01, "Position.usdt_in deve ser a MARGEM"
    # quantity = notional / price = 10000 / 100 = 100
    assert abs(px2.position.quantity - 100.0) < 0.01


def test_fix_a_close_position_returns_margin_plus_pnl():
    """Após open com leverage=5 e price subindo 5%, capital final = inicial + pnl realizado."""
    px = PaperExecutor(initial_capital=10000.0)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    px.open_position(
        direction="long", current_price=100.0,
        position_size=20.0, position_size_type="percent", leverage=5.0,
    )
    # subir 5%: 100 -> 105 → pnl = 100 (qty) * 5 (delta) = 500
    trade = px.close_position(current_price=105.0, reason="signal")
    assert trade is not None
    assert abs(trade["pnl"] - 500.0) < 0.01, f"pnl esperado=500, got={trade['pnl']}"
    # capital final = 8000 (livre após open) + 2000 (margin restituída) + 500 (pnl)
    assert abs(px.capital - 10500.0) < 0.01, f"capital final esperado=10500, got={px.capital}"


def test_fix_a_no_leverage_backwards_compat():
    """Sem alavancagem (lev=1, default): comportamento anterior preservado.
    position_size=100% percent → notional = 10000, margin = 10000, capital livre = 0."""
    px = PaperExecutor(initial_capital=10000.0)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    px.open_position(
        direction="long", current_price=100.0,
        position_size=100.0, position_size_type="percent",
        # leverage default = 1.0
    )
    assert abs(px.capital - 0.0) < 0.01, f"capital livre esperado=0, got={px.capital}"


def test_fix_a_capital_never_negative_after_open():
    """Regressão do bug original: capital nunca deve ficar negativo após open."""
    px = PaperExecutor(initial_capital=10000.0)
    # genoma: max_lev=8.85, pos_pct=11% — sem fix, capital virava ~-50k
    trade = px.open_position(
        direction="short", current_price=77000.0,
        position_size=11.2, position_size_type="percent",
        stop_loss_pct=1.0, take_profit_pct=12.7,
        leverage=8.85,
    )
    assert trade is not None
    assert px.capital >= 0, f"BUG ORIGINAL: capital negativo após open ({px.capital})"
    # margin = (10000 * 8.85 * 0.112) / 8.85 = 10000 * 0.112 = 1120
    assert abs(px.position.usdt_in - 1120.0) < 1.0


def test_fix_a_insufficient_capital_rejected():
    """Fixed mode: notional é cap pela margem disponível (min(req, cap*lev))."""
    px = PaperExecutor(initial_capital=100.0)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    # tentar abrir notional 1000 com lev=1 → cap = min(1000, 100) = 100, margin=100
    trade = px.open_position(
        direction="long", current_price=100.0,
        position_size=1000.0, position_size_type="fixed",
        leverage=1.0,
    )
    assert trade is not None
    assert abs(px.capital) < 0.01, f"capital deveria ser ~0, got {px.capital}"


# ── Fix B: kill-switch usa DD do equity agregado ──────────────────────────────


def test_fix_b_global_watchdog_uses_agg_equity_dd():
    """Verifica que _global_watchdog_loop usa equity agregado, não soma de DDs."""
    import inspect
    from backend.core import robot_runner
    src = inspect.getsource(robot_runner._global_watchdog_loop)
    # O cálculo antigo somava executor.max_drawdown; o novo soma executor.equity
    # e mantém _agg_equity_peak.
    assert "executor.equity" in src, "Watchdog deveria somar executor.equity"
    assert "_agg_equity_peak" in src, "Watchdog deveria manter peak do agg equity"
    assert "total_dd += executor.max_drawdown" not in src, \
        "Cálculo antigo (soma de DDs) ainda presente"


def test_fix_b_agg_equity_peak_module_variable_exists():
    """Variável de módulo _agg_equity_peak deve existir + função de reset."""
    from backend.core import robot_runner
    assert hasattr(robot_runner, "_agg_equity_peak")
    assert hasattr(robot_runner, "_reset_agg_equity_peak")
    # Reset funciona
    robot_runner._agg_equity_peak = 12345.0
    robot_runner._reset_agg_equity_peak()
    assert robot_runner._agg_equity_peak is None


# ── Bug D: peak reset quando set de bots ativos muda ─────────────────────────


def test_bug_d_peak_set_tracking_module_var():
    """Variável _agg_equity_peak_set deve existir como par do _agg_equity_peak."""
    from backend.core import robot_runner
    assert hasattr(robot_runner, "_agg_equity_peak_set"), "falta _agg_equity_peak_set"
    # Reset zera ambos
    robot_runner._agg_equity_peak = 999.0
    robot_runner._agg_equity_peak_set = frozenset(["x"])
    robot_runner._reset_agg_equity_peak()
    assert robot_runner._agg_equity_peak is None
    assert robot_runner._agg_equity_peak_set is None


def test_bug_d_watchdog_resets_peak_on_set_change():
    """Watchdog deve resetar peak quando o conjunto de bots ativos muda
    (added ou removed). Caso contrário, peak antigo de 8 bots aplicado a 5
    bots restantes causa falso-positivo de DD."""
    import inspect
    from backend.core import robot_runner
    src = inspect.getsource(robot_runner._global_watchdog_loop)
    # Sinais textuais do fix
    assert "_agg_equity_peak_set" in src, "watchdog não tracka set"
    assert "current_set" in src or "frozenset" in src, "watchdog não monta set atual"
    assert "set de robôs mudou" in src or "set changed" in src.lower(), \
        "watchdog não loga reset por mudança de set"


# ── Fix cosmético: callbacks DB recebem equity (não capital livre) ─────────────


def test_db_callbacks_pass_equity_not_capital():
    """Após o fix cosmético, todos os db_save_fn(...) devem receber
    `executor.equity` (que inclui margin bloqueada) — não `executor.capital`
    (livre, pode ser ~0 ou negativo por fee quando margin=100%)."""
    import inspect
    from backend.core import robot_runner
    src = inspect.getsource(robot_runner)
    # Não deve ter NENHUMA chamada db_save_fn que passe executor.capital
    bad = [ln for ln in src.split("\n") if "db_save_fn" in ln and "executor.capital" in ln]
    assert not bad, f"db_save_fn ainda passando executor.capital: {bad}"
    # Pelo menos uma deve passar executor.equity
    good = [ln for ln in src.split("\n") if "db_save_fn" in ln and "executor.equity" in ln]
    assert len(good) >= 1, "nenhuma chamada db_save_fn usa executor.equity"


def test_equity_property_with_margin_locked():
    """Quando margem=100% do capital (capital livre ~= 0), equity ainda reflete
    capital + margin + unrealized — não fica negativo cosmeticamente."""
    px = PaperExecutor(initial_capital=10000.0)
    px._fee_rate = 0.0
    px._slippage_model_pct = 0.0
    # Abre com leverage=8, position_size=100% → notional=80000, margin=10000.
    # capital livre = 0 (toda a margem alocada).
    px.open_position(direction="short", current_price=100.0,
                     position_size=100.0, position_size_type="percent", leverage=8.0)
    px.update_price(100.0)
    assert abs(px.capital) < 0.01, f"capital livre deveria ser ~0, got {px.capital}"
    # equity = 0 + 10000 + 0 (unrealized=0 na entrada) = 10000
    assert abs(px.equity - 10000.0) < 0.01, f"equity deveria ser ~10000, got {px.equity}"


# ── Fix C: stop_all_robots async + DB sync ─────────────────────────────────────


def test_fix_c_stop_all_robots_is_async():
    """stop_all_robots virou coroutine para conseguir await DB session."""
    import inspect
    from backend.core import robot_runner
    assert inspect.iscoroutinefunction(robot_runner.stop_all_robots), \
        "stop_all_robots deve ser async (precisa update DB)"


def test_fix_c_stop_all_robots_no_running_returns_empty_list():
    """Sem robôs ativos, stop_all_robots retorna [] sem tocar no DB."""
    from backend.core import robot_runner
    # Garante que _running_robots está vazio para o teste
    robot_runner._running_robots.clear()
    result = asyncio.run(robot_runner.stop_all_robots())
    assert result == []


def test_fix_c_stop_all_robots_updates_db_for_stopped_ids(tmp_path, monkeypatch):
    """Integração: stop_all_robots chama UPDATE no DB para os IDs cancelados."""
    import asyncio as _asyncio
    from unittest.mock import MagicMock, AsyncMock, patch

    from backend.core import robot_runner

    # Limpa estado
    robot_runner._running_robots.clear()

    # Plante um robô falso em _running_robots
    fake_task = MagicMock()
    fake_task.done.return_value = False
    fake_task.cancel = MagicMock()
    robot_runner._running_robots["fake-id-1"] = {"task": fake_task, "executor": None}

    # Mocka AsyncSessionLocal e a sessão
    fake_session = MagicMock()
    fake_session.execute = AsyncMock()
    fake_session.commit = AsyncMock()
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=False)

    with patch("backend.database.db.AsyncSessionLocal", return_value=fake_session):
        stopped = _asyncio.run(robot_runner.stop_all_robots())

    assert "fake-id-1" in stopped
    fake_task.cancel.assert_called_once()
    # DB foi acessado (execute + commit chamados)
    assert fake_session.execute.await_count == 1
    assert fake_session.commit.await_count == 1
