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
from datetime import datetime, timezone
from typing import Optional
import uuid

logger = logging.getLogger(__name__)


class Position:
    """Representa uma posição aberta no paper trade."""

    def __init__(self, direction: str, entry_price: float, quantity: float,
                 stop_loss: float = None, take_profit: float = None):
        self.id = str(uuid.uuid4())
        self.direction = direction          # "long" | "short"
        self.entry_price = entry_price
        self.quantity = quantity
        self.stop_loss = stop_loss
        self.take_profit = take_profit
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

    def _check_daily_reset(self):
        """Reseta daily_pnl se o dia mudou (UTC)."""
        today = datetime.now(timezone.utc).date()
        if today != self._daily_pnl_date:
            logger.info(f"[Paper] Reset daily P&L: {self.daily_pnl:+.2f} -> 0.00 (novo dia)")
            self.daily_pnl = 0.0
            self._daily_pnl_date = today

    @property
    def is_flat(self) -> bool:
        return self.position is None

    def get_equity(self, current_price: float) -> float:
        """Calcula o patrimônio líquido total (Livre + Valor de Posição Aberta)."""
        if self.is_flat:
            return self.capital
        
        # O capital já foi debitado do usdt_amount na abertura.
        # Equity = Capital Livre + (Quantidade * Preço Atual)
        return self.capital + (self.position.quantity * current_price)

    @property
    def equity(self) -> float:
        """Capital livre disponível para novas ordens."""
        return self.capital

    def open_position(
        self,
        direction: str,
        current_price: float,
        position_size: float,
        position_size_type: str = "fixed",
        stop_loss_pct: float = None,
        take_profit_pct: float = None,
    ) -> Optional[dict]:
        """
        Abre uma posição (long ou short).

        Args:
            direction: "long" ou "short"
            current_price: Preço de entrada (mark-to-market)
            position_size: Tamanho em USDT (se "fixed") ou % do capital (se "percent")
            stop_loss_pct: % de stop loss (ex: 2.0 para 2%)
            take_profit_pct: % de take profit (ex: 4.0 para 4%)

        Returns:
            dict com detalhes da posição aberta, ou None se sem capital
        """
        if not self.is_flat:
            logger.warning("Já existe uma posição aberta — feche antes de abrir nova")
            return None

        # Calcula o capital a alocar
        if position_size_type == "percent":
            usdt_amount = self.capital * (position_size / 100.0)
        else:
            usdt_amount = min(position_size, self.capital)

        if usdt_amount <= 0 or self.capital <= 0:
            logger.warning("Capital insuficiente para abrir posição")
            return None

        quantity = usdt_amount / current_price

        # Calcula stop loss e take profit
        sl = tp = None
        if stop_loss_pct and stop_loss_pct > 0:
            if direction == "long":
                sl = current_price * (1 - stop_loss_pct / 100)
            else:
                sl = current_price * (1 + stop_loss_pct / 100)

        if take_profit_pct and take_profit_pct > 0:
            if direction == "long":
                tp = current_price * (1 + take_profit_pct / 100)
            else:
                tp = current_price * (1 - take_profit_pct / 100)

        self.position = Position(direction, current_price, quantity, sl, tp)
        self.capital -= usdt_amount  # Bloqueia o capital

        logger.info(
            f"[Paper] Abrindo {direction.upper()} | Preço={current_price:.4f} | "
            f"Qtd={quantity:.6f} | SL={sl} | TP={tp}"
        )

        return {
            "id": self.position.id,
            "direction": direction,
            "entry_price": current_price,
            "quantity": quantity,
            "usdt_amount": usdt_amount,
            "stop_loss": sl,
            "take_profit": tp,
            "entry_time": self.position.entry_time.isoformat(),
        }

    def close_position(
        self,
        current_price: float,
        reason: str = "signal",
        override_price: float = None,
    ) -> Optional[dict]:
        """
        Fecha a posição atual.

        Returns:
            dict com detalhes do trade fechado, ou None se não há posição
        """
        if self.is_flat:
            return None

        exit_price = override_price if override_price else current_price
        pos = self.position
        pnl = pos.unrealized_pnl(exit_price)
        pnl_pct = pos.unrealized_pnl_pct(exit_price)
        usdt_returned = (pos.entry_price * pos.quantity) + pnl

        self.capital += usdt_returned
        self._check_daily_reset()
        self.daily_pnl += pnl
        self.max_capital_seen = max(self.max_capital_seen, self.capital)

        trade = {
            "id": pos.id,
            "direction": pos.direction,
            "entry_price": pos.entry_price,
            "exit_price": exit_price,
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
            f"[Paper] Fechando {pos.direction.upper()} | Exit={exit_price:.4f} | "
            f"P&L={pnl:+.4f} USDT ({pnl_pct:+.2f}%) | Motivo={reason}"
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

        # Liquidacao forcada: equity insuficiente (margin call)
        pos = self.position
        if pos.direction == "long":
            unrealized = (current_price - pos.entry_price) * pos.quantity
        else:
            unrealized = (pos.entry_price - current_price) * pos.quantity
        if self.capital + unrealized <= 0:
            logger.warning(f"[Paper] LIQUIDACAO FORCADA: equity={self.capital + unrealized:.2f}")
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

    def get_stats(self) -> dict:
        """Retorna métricas consolidadas do paper executor."""
        total_trades = len(self.closed_trades)
        won = [t for t in self.closed_trades if t["pnl"] > 0]
        lost = [t for t in self.closed_trades if t["pnl"] <= 0]

        total_pnl = sum(t["pnl"] for t in self.closed_trades)
        win_rate = (len(won) / total_trades * 100) if total_trades > 0 else 0.0

        return {
            "capital_initial": self.initial_capital,
            "capital_current": round(self.capital, 2),
            "total_pnl": round(total_pnl, 2),
            "total_pnl_pct": round((total_pnl / self.initial_capital) * 100, 2),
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
            } if self.position else None,
        }
