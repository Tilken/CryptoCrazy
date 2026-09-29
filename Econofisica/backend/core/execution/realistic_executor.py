"""
Executor realista para backtests com fees e slippage dinâmico.

Diferenças do PaperExecutor:
  - Fee model: maker -0.01% (rebate), taker +0.06%
  - Slippage dinâmico baseado em volume + Amihud illiquidity + volatilidade
  - Benchmark buy-and-hold sempre calculado junto
  - Probabilidade de ser maker vs taker

Uso no backtest:
  executor = RealisticExecutor(initial_capital=1000.0)
  executor.open_position("long", price=100, ..., volume=1e6, illiquidity=0.3, gk_vol=0.02)
  trade = executor.close_position(price=110, ..., volume=1e6, illiquidity=0.3)
"""
import logging
import math
from typing import Optional

import numpy as np

from backend.core.execution.paper_executor import PaperExecutor, Position

logger = logging.getLogger(__name__)


class RealisticExecutor(PaperExecutor):
    """
    Executor com fees realistas e slippage dinâmico.

    Herda do PaperExecutor e adiciona custos de transação.
    """

    # Bybit fee schedule (perpetuos)
    MAKER_FEE = -0.0001   # -0.01% (rebate)
    TAKER_FEE = 0.0006    # +0.06%
    MAKER_PROBABILITY = 0.08  # ~8% chance de ser maker (market orders sao quase sempre taker)

    # Slippage base
    BASE_SLIPPAGE = 0.0005  # 0.05%

    def __init__(
        self,
        initial_capital: float = 1000.0,
        maker_fee: float = None,
        taker_fee: float = None,
        maker_probability: float = None,
        category: str = "linear"
    ):
        super().__init__(initial_capital)
        self._slippage_model_pct = 0.0
        self._fee_rate = 0.0
        self.category = category.lower()
        self.maker_fee = maker_fee if maker_fee is not None else self.MAKER_FEE
        self.taker_fee = taker_fee if taker_fee is not None else self.TAKER_FEE
        self.maker_probability = maker_probability if maker_probability is not None else self.MAKER_PROBABILITY

        # Tracking de custos
        self.total_fees = 0.0
        self.total_slippage_cost = 0.0
        self.total_funding_fees = 0.0

        # Benchmark buy-and-hold
        self._bh_entry_price: Optional[float] = None
        self._bh_entry_capital: float = initial_capital

    def apply_funding_fee(self, funding_rate: float, current_price: float):
        """
        Aplica taxa de financiamento (Funding Rate).
        Só se aplica a contratos perpétuos (linear/inverse). No Spot é ignorado.
        """
        if self.is_flat or self.category == "spot":
            return

        # Notional = Quantidade * Preço Atual
        notional = self.position.quantity * current_price
        
        # Custo = Notional * Taxa
        # Se long e rate > 0, paga. Se short e rate > 0, recebe.
        cost = notional * funding_rate
        if self.position.direction == "short":
            cost = -cost # Inverte para short
            
        self.capital -= cost
        self.total_funding_fees += cost
        
        if abs(cost) > 0.01:
            logger.debug(f"[Realistic] Funding Applied: {cost:+.4f} USDT (Rate: {funding_rate:.4%})")

    def calculate_slippage(
        self,
        direction: str,
        price: float,
        volume: float = 1e6,
        illiquidity: float = 0.0,
        gk_vol: float = 0.0,
    ) -> float:
        """
        Calcula slippage dinâmico.

        Fatores:
          - Volume baixo = mais slippage
          - Amihud illiquidity alta = mais slippage
          - Volatilidade alta (GK vol) = mais slippage

        Returns:
            Slippage como fração do preço (ex: 0.001 = 0.1%)
        """
        # Volume factor: volume baixo = mais slippage
        # Normaliza para $1M de referência
        vol_ref = max(volume, 1.0)
        volume_factor = np.clip(1e6 / vol_ref, 1.0, 5.0)

        # Illiquidity factor (Amihud, já normalizado via tanh para [0, 1])
        illiquidity_factor = 1.0 + illiquidity * 2.0

        # Volatilidade factor (GK vol, tipicamente 0.01-0.10)
        vol_factor = 1.0 + np.clip(gk_vol, 0.0, 0.2) * 10.0

        total_slippage = self.BASE_SLIPPAGE * volume_factor * illiquidity_factor * vol_factor

        # Cap: máximo 1% de slippage
        return min(total_slippage, 0.01)

    def calculate_fee(self, notional: float) -> tuple[float, bool]:
        """
        Calcula fee de transação.

        Maker fee é negativo (rebate): trader RECEBE dinheiro.
        Taker fee é positivo: trader PAGA.

        Returns:
            (fee_amount, is_maker) — fee_amount pode ser negativo (rebate)
        """
        is_maker = np.random.rand() < self.maker_probability
        fee_rate = self.maker_fee if is_maker else self.taker_fee
        fee = notional * fee_rate  # Preserva sinal: negativo = rebate
        return fee, is_maker

    def execution_price(
        self,
        direction: str,
        price: float,
        volume: float = 1e6,
        illiquidity: float = 0.0,
        gk_vol: float = 0.0,
    ) -> float:
        """
        Calcula preço de execução real (com slippage).

        Buy = preço sobe; Sell = preço desce (pior para o trader).
        """
        slippage = self.calculate_slippage(direction, price, volume, illiquidity, gk_vol)

        if direction in ("long", "buy"):
            return price * (1 + slippage)
        else:
            return price * (1 - slippage)

    def open_position(
        self,
        direction: str,
        current_price: float,
        position_size: float,
        position_size_type: str = "fixed",
        stop_loss_pct: float = None,
        take_profit_pct: float = None,
        volume: float = 1e6,
        illiquidity: float = 0.0,
        gk_vol: float = 0.0,
    ) -> Optional[dict]:
        """Abre posição com slippage e fee realistas."""
        # Calcula preço de execução com slippage
        exec_price = self.execution_price(direction, current_price, volume, illiquidity, gk_vol)

        # Tracking de slippage cost
        slippage_cost = abs(exec_price - current_price) * (position_size / current_price)
        self.total_slippage_cost += slippage_cost

        # Abre posição no preço real de execução
        # CRIT-01 fix: pass _skip_internal_costs=True so PaperExecutor does NOT
        # re-apply slippage or fee — RealisticExecutor handles both itself.
        result = super().open_position(
            direction, exec_price, position_size,
            position_size_type, stop_loss_pct, take_profit_pct,
            _skip_internal_costs=True,
        )

        if result:
            # Aplica fee de entrada
            notional = exec_price * result["quantity"]
            fee, is_maker = self.calculate_fee(notional)
            self.capital -= fee
            self.total_fees += fee
            result["entry_fee"] = fee
            result["is_maker_entry"] = is_maker
            result["slippage_cost"] = slippage_cost
            result["execution_price"] = exec_price

            # Inicia benchmark buy-and-hold se primeira trade
            if self._bh_entry_price is None:
                self._bh_entry_price = current_price
                self._bh_entry_capital = self.initial_capital

        return result

    def close_position(
        self,
        current_price: float,
        reason: str = "signal",
        override_price: float = None,
        volume: float = 1e6,
        illiquidity: float = 0.0,
        gk_vol: float = 0.0,
    ) -> Optional[dict]:
        """Fecha posição com slippage e fee realistas."""
        if self.is_flat:
            return None

        # Direção oposta para slippage de saída
        exit_direction = "sell" if self.position.direction == "long" else "buy"
        base_price = override_price if override_price else current_price
        exec_price = self.execution_price(exit_direction, base_price, volume, illiquidity, gk_vol)

        # Tracking de slippage cost
        slippage_cost = abs(exec_price - base_price) * self.position.quantity
        self.total_slippage_cost += slippage_cost

        # Fecha posição no preço real
        # CRIT-01 fix: skip parent's slippage/fee — RealisticExecutor priced them.
        trade = super().close_position(
            exec_price, reason, override_price=exec_price,
            _skip_internal_costs=True,
        )

        if trade:
            # Aplica fee de saída
            notional = exec_price * trade["quantity"]
            fee, is_maker = self.calculate_fee(notional)
            self.capital -= fee
            self.total_fees += fee
            trade["exit_fee"] = fee
            trade["is_maker_exit"] = is_maker
            trade["slippage_cost"] = slippage_cost

            # Ajusta PnL para incluir fee (já está no capital, mas registra)
            trade["pnl_after_costs"] = trade["pnl"] - trade.get("entry_fee", 0) - fee

        return trade

    def check_and_apply_stops(
        self, current_price: float, high: float = None, low: float = None, volume: float = 1e6
    ) -> Optional[dict]:
        """
        Verifica e aplica stop loss / take profit com slippage realista.
        Inclui liquidacao forcada quando equity chega a zero.
        """
        if self.is_flat:
            return None

        # Liquidacao forcada: equity total insuficiente (margin call).
        # MED-02 fix: equity = capital livre + margem bloqueada (usdt_in) + PnL.
        pos = self.position
        if pos.direction == "long":
            unrealized = (current_price - pos.entry_price) * pos.quantity
        else:
            unrealized = (pos.entry_price - current_price) * pos.quantity
        equity = self.capital + pos.usdt_in + unrealized
        if equity <= 0:
            logger.warning(f"[Realistic] LIQUIDACAO FORCADA: equity={equity:.2f}")
            return self.close_position(current_price, reason="liquidation", volume=volume)

        trigger = pos.check_stops(current_price, high, low)
        if trigger:
            exit_price = pos.stop_loss if trigger == "sl" else pos.take_profit
            return self.close_position(exit_price, reason=trigger, volume=volume)
        return None

    def get_benchmark_bh(self, current_price: float) -> dict:
        """
        Calcula benchmark buy-and-hold.

        Returns:
            dict com retorno do B&H para comparação.
        """
        if self._bh_entry_price is None or self._bh_entry_price <= 0:
            return {
                "bh_return_pct": 0.0,
                "bh_final_capital": self._bh_entry_capital,
                "alpha": 0.0,
            }

        bh_return_pct = (current_price / self._bh_entry_price - 1) * 100
        bh_final = self._bh_entry_capital * (1 + bh_return_pct / 100)

        strategy_return_pct = (self.capital / self.initial_capital - 1) * 100
        alpha = strategy_return_pct - bh_return_pct

        return {
            "bh_return_pct": round(bh_return_pct, 4),
            "bh_final_capital": round(bh_final, 2),
            "strategy_return_pct": round(strategy_return_pct, 4),
            "alpha": round(alpha, 4),
        }

    def get_stats(self, current_price: float = None) -> dict:
        """Retorna stats expandidas com fees, slippage e funding."""
        stats = super().get_stats(current_price)
        stats.update({
            "total_fees": round(self.total_fees, 4),
            "total_slippage_cost": round(self.total_slippage_cost, 4),
            "total_funding_fees": round(self.total_funding_fees, 4),
            "total_transaction_costs": round(self.total_fees + self.total_slippage_cost + self.total_funding_fees, 4),
            "costs_pct_of_capital": round(
                (self.total_fees + self.total_slippage_cost + self.total_funding_fees) / self.initial_capital * 100, 4
            ),
        })
        return stats
