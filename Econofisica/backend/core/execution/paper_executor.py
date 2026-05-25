"""
Simulador de Paper Trade.

Executa trades localmente sem enviar ordens reais para a exchange.
Mantém controle de:
  - Capital virtual
  - Posição atual (long/short/flat)
  - Histórico de trades simulados
  - P&L flutuante
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
import uuid

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class ExecutionLog:
    """Detailed record of a single execution event."""
    timestamp: datetime
    action: str              # "open_long", "open_short", "close_long", "close_short"
    price_expected: float    # Price when signal was generated
    price_executed: float    # Actual fill price (with slippage model)
    slippage_pct: float      # Actual slippage in %
    fee_paid: float          # Fee in USDT
    quantity: float
    direction: str           # "long" | "short"


class Position:
    """Representa uma posição aberta no paper trade."""

    def __init__(self, direction: str, entry_price: float, quantity: float,
                 stop_loss: float = None, take_profit: float = None,
                 usdt_in: float = 0.0):
        self.id = str(uuid.uuid4())
        self.direction = direction          # "long" | "short"
        self.entry_price = entry_price
        self.quantity = quantity
        self.stop_loss = stop_loss
        self.take_profit = take_profit
        self.usdt_in = usdt_in              # E2 fix: capital blocked at open
        self.entry_time = datetime.now(timezone.utc)

    def unrealized_pnl(self, current_price: float) -> float:
        """P&L não realizado com o preço atual."""
        if self.direction == "long":
            return (current_price - self.entry_price) * self.quantity
        else:  # short
            return (self.entry_price - current_price) * self.quantity

    def unrealized_pnl_pct(self, current_price: float) -> float:
        """P&L % não realizado."""
        cost = self.entry_price * self.quantity
        return (self.unrealized_pnl(current_price) / cost) * 100 if cost > 0 else 0.0

    def check_stops(self, current_price: float, high: float = None, low: float = None) -> Optional[str]:
        """
        Verifica se o stop loss ou take profit foi atingido.

        Returns: "sl" | "tp" | None
        """
        check_price_high = high if high else current_price
        check_price_low = low if low else current_price

        if self.direction == "long":
            if self.stop_loss and check_price_low <= self.stop_loss:
                return "sl"
            if self.take_profit and check_price_high >= self.take_profit:
                return "tp"
        else:  # short
            if self.stop_loss and check_price_high >= self.stop_loss:
                return "sl"
            if self.take_profit and check_price_low <= self.take_profit:
                return "tp"

        return None


class PaperExecutor:
    """
    Simulador de execução de ordens em paper trade.

    Gerencia capital virtual, posições e histórico de trades.
    """

    def __init__(self, initial_capital: float = 1000.0):
        self.capital = initial_capital
        self.initial_capital = initial_capital
        self.position: Optional[Position] = None
        self.closed_trades: list = []
        self.daily_pnl: float = 0.0
        self.max_capital_seen: float = initial_capital
        self._daily_pnl_date: datetime = datetime.now(timezone.utc).date()
        self._last_price: Optional[float] = None  # E1 fix: track last price for equity
        # CRIT-06 fix: capital snapshot at the start of the trading day,
        # used by RiskManager to compute daily DD as a fraction of *today's*
        # capital (not capital_initial, which can drift far from current).
        self.capital_day_start: float = initial_capital
        self.execution_logs: list = []
        self._slippage_model_pct: float = 0.05  # Default 0.05% slippage
        self._fee_rate: float = 0.001           # 0.1% per side (Bybit taker)

    def _check_daily_reset(self):
        """Reseta daily_pnl se o dia mudou (UTC). CRIT-06: snapshot day-start capital."""
        today = datetime.now(timezone.utc).date()
        if today != self._daily_pnl_date:
            logger.info(f"[Paper] Reset daily P&L: {self.daily_pnl:+.2f} -> 0.00 (novo dia)")
            self.daily_pnl = 0.0
            self._daily_pnl_date = today
            # CRIT-06: snapshot equity at start of new day. Use last known equity
            # (capital + open position value) when available, else just capital.
            if self._last_price is not None and not self.is_flat:
                self.capital_day_start = self.get_equity(self._last_price)
            else:
                self.capital_day_start = self.capital

    @property
    def is_flat(self) -> bool:
        return self.position is None

    def get_equity(self, current_price: float) -> float:
        """Calcula o patrimônio líquido total (Livre + Valor de Posição Aberta)."""
        if self.is_flat:
            return self.capital

        return self.capital + self.position.usdt_in + self.position.unrealized_pnl(current_price)

    @property
    def equity(self) -> float:
        """E1 fix: Equity total = capital livre + valor da posicao aberta ao preco atual."""
        if self.is_flat or self._last_price is None:
            return self.capital
        return self.get_equity(self._last_price)

    def update_price(self, price: float) -> None:
        """Update _last_price at each tick for accurate equity property."""
        self._last_price = price

    def open_position(
        self,
        direction: str,
        current_price: float,
        position_size: float,
        position_size_type: str = "fixed",
        stop_loss_pct: float = None,
        take_profit_pct: float = None,
        leverage: float = 1.0,
        _skip_internal_costs: bool = False,
    ) -> Optional[dict]:
        """
        Abre uma posição (long ou short).

        Args:
            direction: "long" ou "short"
            current_price: Preço de entrada (mark-to-market)
            position_size: Tamanho em USDT (se "fixed") ou % do capital (se "percent")
            stop_loss_pct: % de stop loss (ex: 2.0 para 2%)
            take_profit_pct: % de take profit (ex: 4.0 para 4%)
            leverage: Alavancagem aplicada ao notional. Margem debitada do
                capital livre = notional / leverage. Default 1.0 (sem alavancagem).
            _skip_internal_costs: CRIT-01 — when True, do not apply internal slippage
                or fee. The caller (e.g., RealisticExecutor) is responsible for those.
                Prevents double-charging when subclass already priced them in.

        Returns:
            dict com detalhes da posição aberta, ou None se sem capital
        """
        if not self.is_flat:
            logger.warning("Já existe uma posição aberta — feche antes de abrir nova")
            return None

        lev = max(1.0, float(leverage))

        # Calcula o NOTIONAL (exposição total). Margem = notional / leverage.
        if position_size_type == "percent":
            notional = self.capital * lev * (position_size / 100.0)
        else:
            # Fixed: position_size é o notional desejado em USDT.
            notional = min(position_size, self.capital * lev)

        margin = notional / lev

        if notional <= 0 or self.capital <= 0 or margin > self.capital:
            logger.warning(
                f"Capital insuficiente: margin={margin:.2f}, capital_livre={self.capital:.2f}, "
                f"notional={notional:.2f}, lev={lev:.2f}"
            )
            return None

        # Apply slippage model: long pays more, short gets less
        # CRIT-01: skip if caller already applied slippage (RealisticExecutor)
        signal_price = current_price
        if _skip_internal_costs:
            executed_price = current_price
        elif direction == "long":
            executed_price = current_price * (1 + self._slippage_model_pct / 100)
        else:
            executed_price = current_price * (1 - self._slippage_model_pct / 100)

        quantity = notional / executed_price

        # Apply fee and deduct from capital
        # CRIT-01: skip if caller will charge fee separately. Fee é sobre notional.
        fee = 0.0 if _skip_internal_costs else executed_price * quantity * self._fee_rate

        # Calcula stop loss e take profit (based on executed price)
        sl = tp = None
        if stop_loss_pct and stop_loss_pct > 0:
            if direction == "long":
                sl = executed_price * (1 - stop_loss_pct / 100)
            else:
                sl = executed_price * (1 + stop_loss_pct / 100)

        if take_profit_pct and take_profit_pct > 0:
            if direction == "long":
                tp = executed_price * (1 + take_profit_pct / 100)
            else:
                tp = executed_price * (1 - take_profit_pct / 100)

        # Position guarda usdt_in = MARGEM (não notional). close_position devolve
        # margem + pnl, mantendo a contabilidade fechada.
        self.position = Position(direction, executed_price, quantity, sl, tp, usdt_in=margin)
        self.capital -= margin  # Bloqueia só a margem
        self.capital -= fee     # Deduz taxa de entrada

        # Log execution
        self.execution_logs.append(ExecutionLog(
            timestamp=datetime.now(timezone.utc),
            action=f"open_{direction}",
            price_expected=signal_price,
            price_executed=executed_price,
            slippage_pct=self._slippage_model_pct,
            fee_paid=fee,
            quantity=quantity,
            direction=direction,
        ))

        logger.info(
            f"[Paper] Abrindo {direction.upper()} | Sinal={signal_price:.4f} | "
            f"Exec={executed_price:.4f} | Slip={self._slippage_model_pct}% | "
            f"Fee=${fee:.4f} | Qtd={quantity:.6f} | SL={sl} | TP={tp}"
        )

        return {
            "id": self.position.id,
            "direction": direction,
            "entry_price": executed_price,
            "quantity": quantity,
            "usdt_amount": margin,
            "notional": notional,
            "leverage": lev,
            "stop_loss": sl,
            "take_profit": tp,
            "entry_time": self.position.entry_time.isoformat(),
        }

    def close_position(
        self,
        current_price: float,
        reason: str = "signal",
        override_price: float = None,
        _skip_internal_costs: bool = False,
    ) -> Optional[dict]:
        """
        Fecha a posição atual.

        Args:
            _skip_internal_costs: CRIT-01 — caller already priced slippage/fee.

        Returns:
            dict com detalhes do trade fechado, ou None se não há posição
        """
        if self.is_flat:
            return None

        signal_exit_price = override_price if override_price else current_price
        pos = self.position

        # v2 2026-05-25: MIN_HOLD_HOURS gate. Stops (sl/tp/liquidation) sempre passam.
        # Apenas 'signal' (saída discricionária) é restringido — para reduzir turnover.
        if reason == "signal":
            from backend.config.settings import settings
            held_h = (datetime.now(timezone.utc) - pos.entry_time).total_seconds() / 3600.0
            min_h = float(settings.min_hold_hours)
            if held_h < min_h:
                logger.info(
                    f"[HOLD GATE] reject close: holding={held_h:.2f}h < min={min_h}h "
                    f"(pos {pos.id[:8]} {pos.direction})"
                )
                return None

        # Apply slippage in opposite direction (closing long sells lower, closing short buys higher)
        # CRIT-01: skip if caller already applied slippage
        if _skip_internal_costs:
            executed_exit = signal_exit_price
        elif pos.direction == "long":
            executed_exit = signal_exit_price * (1 - self._slippage_model_pct / 100)
        else:
            executed_exit = signal_exit_price * (1 + self._slippage_model_pct / 100)

        # Apply fee — CRIT-01: skip if caller will charge fee separately
        fee = 0.0 if _skip_internal_costs else executed_exit * pos.quantity * self._fee_rate

        pnl = pos.unrealized_pnl(executed_exit)
        pnl_pct = pos.unrealized_pnl_pct(executed_exit)
        # E2 fix: use usdt_in (actual capital blocked) instead of entry_price * qty
        usdt_returned = pos.usdt_in + pnl

        self.capital += usdt_returned
        self.capital -= fee  # Deduz taxa de saída
        pnl -= fee  # Fee is part of trade cost
        self._check_daily_reset()
        self.daily_pnl += pnl
        self.max_capital_seen = max(self.max_capital_seen, self.capital)

        # Log execution
        close_action = f"close_{pos.direction}"
        self.execution_logs.append(ExecutionLog(
            timestamp=datetime.now(timezone.utc),
            action=close_action,
            price_expected=signal_exit_price,
            price_executed=executed_exit,
            slippage_pct=self._slippage_model_pct,
            fee_paid=fee,
            quantity=pos.quantity,
            direction=pos.direction,
        ))

        trade = {
            "id": pos.id,
            "direction": pos.direction,
            "entry_price": pos.entry_price,
            "exit_price": executed_exit,
            "quantity": pos.quantity,
            "entry_time": pos.entry_time.isoformat(),
            "exit_time": datetime.now(timezone.utc).isoformat(),
            "pnl": round(pnl, 4),
            "pnl_pct": round(pnl_pct, 4),
            "exit_reason": reason,
        }
        self.closed_trades.append(trade)
        self.position = None

        logger.info(
            f"[Paper] Fechando {pos.direction.upper()} | Sinal={signal_exit_price:.4f} | "
            f"Exec={executed_exit:.4f} | Slip={self._slippage_model_pct}% | "
            f"Fee=${fee:.4f} | P&L={pnl:+.4f} USDT ({pnl_pct:+.2f}%) | Motivo={reason}"
        )
        return trade

    def check_and_apply_stops(
        self, current_price: float, high: float = None, low: float = None
    ) -> Optional[dict]:
        """
        Verifica e aplica stop loss / take profit.
        Inclui liquidacao forcada quando equity chega a zero.

        Returns:
            Trade fechado (dict) se stop ativado, None caso contrário
        """
        if self.is_flat:
            return None

        # Liquidacao forcada: equity total insuficiente (margin call).
        # MED-02 fix: equity inclui capital livre + margem bloqueada (usdt_in) +
        # PnL não realizado. A fórmula antiga ignorava `usdt_in`, liquidando cedo
        # demais — uma vez aberta a posição o `capital` só fica com o resto não
        # alocado, mas `usdt_in` ainda faz parte do patrimônio até o fechamento.
        pos = self.position
        if pos.direction == "long":
            unrealized = (current_price - pos.entry_price) * pos.quantity
        else:
            unrealized = (pos.entry_price - current_price) * pos.quantity
        equity = self.capital + pos.usdt_in + unrealized
        if equity <= 0:
            logger.warning(f"[Paper] LIQUIDACAO FORCADA: equity={equity:.2f}")
            return self.close_position(current_price, reason="liquidation")

        trigger = pos.check_stops(current_price, high, low)
        if trigger:
            exit_price = pos.stop_loss if trigger == "sl" else pos.take_profit
            return self.close_position(current_price, reason=trigger, override_price=exit_price)
        return None

    @property
    def max_drawdown(self) -> float:
        """Calcula drawdown máximo atual em %."""
        if not self.closed_trades:
            return 0.0
        equity_curve = [self.initial_capital]
        running = self.initial_capital
        for t in self.closed_trades:
            running += t["pnl"]
            equity_curve.append(running)
        
        peak = equity_curve[0]
        mdd = 0.0
        for val in equity_curve:
            peak = max(peak, val)
            dd = (peak - val) / peak * 100 if peak > 0 else 0
            mdd = max(mdd, dd)
        return round(mdd, 2)

    @property
    def sharpe_ratio(self) -> float:
        """Calcula Sharpe Ratio simplificado (anualizado)."""
        import numpy as np
        if len(self.closed_trades) < 2:
            return 0.0
        rets = np.array([t["pnl_pct"] / 100 for t in self.closed_trades])
        std = np.std(rets)
        if std < 1e-9:
            return 0.0
        return round(float((np.mean(rets) / std) * np.sqrt(252)), 3)

    def get_stats(self, current_price: float = None) -> dict:
        """Retorna métricas consolidadas do paper executor.

        Args:
            current_price: Preço atual do ativo. Se fornecido, calcula
                           P&L não realizado e equity real.
        """
        total_trades = len(self.closed_trades)
        won = [t for t in self.closed_trades if t["pnl"] > 0]
        lost = [t for t in self.closed_trades if t["pnl"] <= 0]

        realized_pnl = sum(t["pnl"] for t in self.closed_trades)
        win_rate = (len(won) / total_trades * 100) if total_trades > 0 else 0.0

        # Calcula P&L não realizado se houver posição aberta e preço atual
        unrealized_pnl = 0.0
        if not self.is_flat and current_price is not None:
            unrealized_pnl = self.position.unrealized_pnl(current_price)

        total_pnl = realized_pnl + unrealized_pnl
        equity = self.get_equity(current_price) if current_price is not None else self.capital

        return {
            "capital_initial": self.initial_capital,
            "capital_current": round(equity, 2),
            "total_pnl": round(total_pnl, 2),
            "realized_pnl": round(realized_pnl, 2),
            "unrealized_pnl": round(unrealized_pnl, 2),
            "total_pnl_pct": round((total_pnl / self.initial_capital) * 100, 2) if self.initial_capital > 0 else 0.0,
            "total_trades": total_trades,
            "win_trades": len(won),
            "loss_trades": len(lost),
            "win_rate": round(win_rate, 2),
            "max_drawdown_pct": self.max_drawdown,
            "sharpe_ratio": self.sharpe_ratio,
            "daily_pnl": round(self.daily_pnl, 2),
            "has_open_position": not self.is_flat,
            "open_position": {
                "direction": self.position.direction,
                "entry_price": self.position.entry_price,
                "quantity": self.position.quantity,
                "unrealized_pnl": round(unrealized_pnl, 2),
            } if self.position else None,
        }

    def get_slippage_report(self) -> dict:
        """Generate slippage analysis from execution logs."""
        if not self.execution_logs:
            return {"total_executions": 0, "avg_slippage_pct": 0.0, "total_fees": 0.0, "total_slippage_cost": 0.0}

        slippages = [log.slippage_pct for log in self.execution_logs]
        fees = [log.fee_paid for log in self.execution_logs]
        slippage_costs = [abs(log.price_executed - log.price_expected) * log.quantity for log in self.execution_logs]

        return {
            "total_executions": len(self.execution_logs),
            "avg_slippage_pct": round(float(np.mean(slippages)), 4),
            "max_slippage_pct": round(float(max(slippages)), 4),
            "total_fees": round(sum(fees), 4),
            "total_slippage_cost": round(sum(slippage_costs), 4),
            "fee_rate": self._fee_rate,
            "slippage_model_pct": self._slippage_model_pct,
        }
