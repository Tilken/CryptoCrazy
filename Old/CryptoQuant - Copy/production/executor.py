"""
Strategy Executor - Execução de Estratégias em Produção

Gerencia execução de sinais de estratégias, criação de ordens e tracking de posições.
"""

import numpy as np
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import logging


class OrderStatus(Enum):
    """Status de uma ordem."""
    PENDING = "pending"
    SUBMITTED = "submitted"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass
class Order:
    """
    Representa uma ordem de compra/venda.
    
    Attributes:
        strategy_id: ID da estratégia que gerou a ordem
        symbol: Símbolo do ativo (ex: 'BTC/USD')
        side: 'buy' ou 'sell'
        quantity: Quantidade a negociar
        price: Preço limite (opcional, None = market order)
        timestamp: Timestamp da criação da ordem
        status: Status atual da ordem
        filled_quantity: Quantidade já executada
        filled_price: Preço médio de execução
        order_id: ID único da ordem
    """
    strategy_id: str
    symbol: str
    side: str  # 'buy' ou 'sell'
    quantity: float
    price: Optional[float] = None
    timestamp: datetime = field(default_factory=datetime.now)
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0.0
    filled_price: Optional[float] = None
    order_id: str = field(default_factory=lambda: f"ORD_{datetime.now().timestamp()}")
    
    def __post_init__(self):
        """Valida ordem após inicialização."""
        if self.side not in ['buy', 'sell']:
            raise ValueError(f"Side deve ser 'buy' ou 'sell', recebido: {self.side}")
        if self.quantity <= 0:
            raise ValueError(f"Quantity deve ser > 0, recebido: {self.quantity}")
        if self.price is not None and self.price <= 0:
            raise ValueError(f"Price deve ser > 0, recebido: {self.price}")


@dataclass
class Position:
    """
    Representa uma posição aberta.
    
    Attributes:
        strategy_id: ID da estratégia
        symbol: Símbolo do ativo
        quantity: Quantidade da posição (positivo = long, negativo = short)
        entry_price: Preço de entrada médio
        entry_timestamp: Timestamp de entrada
        current_price: Preço atual (atualizado)
        unrealized_pnl: P&L não realizado
    """
    strategy_id: str
    symbol: str
    quantity: float
    entry_price: float
    entry_timestamp: datetime = field(default_factory=datetime.now)
    current_price: Optional[float] = None
    unrealized_pnl: float = 0.0
    
    def update_pnl(self, current_price: float):
        """Atualiza P&L não realizado."""
        self.current_price = current_price
        self.unrealized_pnl = (current_price - self.entry_price) * self.quantity


class StrategyExecutor:
    """
    Executor de estratégias em produção.
    
    Gerencia execução de sinais, criação de ordens e tracking de posições.
    """
    
    def __init__(
        self,
        capital_per_strategy: Optional[Dict[str, float]] = None,
        max_position_size: float = 0.1,  # 10% do capital por posição
        slippage: float = 0.001,  # 0.1% slippage
        fees: float = 0.001,  # 0.1% fees
        logger: Optional[logging.Logger] = None
    ):
        """
        Inicializa executor.
        
        Args:
            capital_per_strategy: Capital alocado por estratégia (dict)
            max_position_size: Tamanho máximo de posição (fração do capital)
            slippage: Slippage estimado (fração)
            fees: Taxa de comissão (fração)
            logger: Logger para logs (opcional)
        """
        self.capital_per_strategy = capital_per_strategy or {}
        self.max_position_size = max_position_size
        self.slippage = slippage
        self.fees = fees
        self.logger = logger or logging.getLogger(__name__)
        
        # Estado interno
        self.orders: Dict[str, Order] = {}
        self.positions: Dict[str, Position] = {}  # key: (strategy_id, symbol)
        self.total_capital = sum(self.capital_per_strategy.values()) if self.capital_per_strategy else 1.0
        
        # Callbacks
        self.on_order_created: Optional[Callable[[Order], None]] = None
        self.on_order_filled: Optional[Callable[[Order], None]] = None
        self.on_position_opened: Optional[Callable[[Position], None]] = None
        self.on_position_closed: Optional[Callable[[Position, float], None]] = None  # (position, realized_pnl)
    
    def execute_signal(
        self,
        strategy_id: str,
        symbol: str,
        signal: bool,
        current_price: float,
        timestamp: Optional[datetime] = None,
        position_size_fraction: Optional[float] = None,
    ) -> Optional[Order]:
        """
        Executa sinal de uma estratégia.

        Args:
            strategy_id: ID da estratégia
            symbol: Símbolo do ativo
            signal: True = comprar, False = vender/fechar
            current_price: Preço atual do ativo
            timestamp: Timestamp do sinal (opcional)
            position_size_fraction: Fração do capital para este trade (opcional).
                Se None, usa self.max_position_size.

        Returns:
            Order criada ou None se não foi possível criar ordem
        """
        if timestamp is None:
            timestamp = datetime.now()

        # Verifica se há capital disponível
        strategy_capital = self.capital_per_strategy.get(strategy_id, 0.0)
        if strategy_capital <= 0:
            strategy_capital = getattr(self, "total_capital", 10000.0) * 0.2

        # Fração do capital para este trade (fixa ou dinâmica)
        fraction = (
            position_size_fraction
            if position_size_fraction is not None
            else self.max_position_size
        )
        fraction = max(0.0, min(1.0, fraction))

        # Calcula quantidade baseada no capital e tamanho de posição
        max_capital_per_trade = strategy_capital * fraction
        quantity = max_capital_per_trade / current_price
        
        # Verifica posição atual
        position_key = (strategy_id, symbol)
        current_position = self.positions.get(position_key)
        
        if signal:
            # Sinal de compra
            if current_position is not None and current_position.quantity > 0:
                # Já tem posição long, não faz nada
                self.logger.debug(f"Estrategia {strategy_id} já tem posição long em {symbol}")
                return None
            
            # Cria ordem de compra
            order = Order(
                strategy_id=strategy_id,
                symbol=symbol,
                side='buy',
                quantity=quantity,
                price=current_price * (1 + self.slippage),  # Preço com slippage
                timestamp=timestamp
            )
            
        else:
            # Sinal de venda/fechar
            if current_position is None or current_position.quantity <= 0:
                # Não tem posição para fechar
                self.logger.debug(f"Estrategia {strategy_id} não tem posição para fechar em {symbol}")
                return None
            
            # Fecha posição (vende tudo)
            quantity = abs(current_position.quantity)
            order = Order(
                strategy_id=strategy_id,
                symbol=symbol,
                side='sell',
                quantity=quantity,
                price=current_price * (1 - self.slippage),  # Preço com slippage
                timestamp=timestamp
            )
        
        # Adiciona ordem
        self.orders[order.order_id] = order
        
        # Callback
        if self.on_order_created:
            self.on_order_created(order)
        
        self.logger.info(
            f"Ordem criada: {order.side.upper()} {order.quantity:.4f} {symbol} "
            f"@ {order.price:.2f} (Estrategia: {strategy_id})"
        )
        
        return order
    
    def fill_order(
        self,
        order_id: str,
        filled_price: Optional[float] = None,
        filled_quantity: Optional[float] = None
    ) -> bool:
        """
        Preenche uma ordem (simula execução).
        
        Args:
            order_id: ID da ordem
            filled_price: Preço de execução (se None, usa preço da ordem)
            filled_quantity: Quantidade executada (se None, executa tudo)
            
        Returns:
            True se ordem foi preenchida, False caso contrário
        """
        if order_id not in self.orders:
            self.logger.warning(f"Ordem {order_id} não encontrada")
            return False
        
        order = self.orders[order_id]
        
        if order.status == OrderStatus.FILLED:
            self.logger.warning(f"Ordem {order_id} já foi preenchida")
            return False
        
        # Define preço e quantidade de execução
        if filled_price is None:
            filled_price = order.price or 0.0
        if filled_quantity is None:
            filled_quantity = order.quantity
        
        # Atualiza ordem
        order.filled_price = filled_price
        order.filled_quantity = filled_quantity
        order.status = OrderStatus.FILLED
        
        # Atualiza posição
        position_key = (order.strategy_id, order.symbol)
        
        if order.side == 'buy':
            # Abre ou aumenta posição long
            if position_key in self.positions:
                # Aumenta posição existente
                pos = self.positions[position_key]
                total_cost = (pos.entry_price * pos.quantity) + (filled_price * filled_quantity)
                total_quantity = pos.quantity + filled_quantity
                pos.entry_price = total_cost / total_quantity
                pos.quantity = total_quantity
            else:
                # Nova posição
                pos = Position(
                    strategy_id=order.strategy_id,
                    symbol=order.symbol,
                    quantity=filled_quantity,
                    entry_price=filled_price,
                    entry_timestamp=order.timestamp,
                    current_price=filled_price
                )
                self.positions[position_key] = pos
                
                if self.on_position_opened:
                    self.on_position_opened(pos)
        
        elif order.side == 'sell':
            # Fecha ou reduz posição
            if position_key not in self.positions:
                self.logger.warning(f"Tentativa de vender sem posição: {order_id}")
                return False
            
            pos = self.positions[position_key]
            
            if filled_quantity >= pos.quantity:
                # Fecha posição completamente
                realized_pnl = (filled_price - pos.entry_price) * pos.quantity
                
                if self.on_position_closed:
                    self.on_position_closed(pos, realized_pnl)
                
                del self.positions[position_key]
                self.logger.info(
                    f"Posição fechada: {order.symbol} | P&L: {realized_pnl:.2f} "
                    f"(Estrategia: {order.strategy_id})"
                )
            else:
                # Reduz posição parcialmente
                realized_pnl = (filled_price - pos.entry_price) * filled_quantity
                pos.quantity -= filled_quantity
                self.logger.info(
                    f"Posição reduzida: {order.symbol} | P&L parcial: {realized_pnl:.2f} "
                    f"(Estrategia: {order.strategy_id})"
                )
        
        # Callback
        if self.on_order_filled:
            self.on_order_filled(order)
        
        self.logger.info(
            f"Ordem preenchida: {order_id} | {filled_quantity:.4f} @ {filled_price:.2f}"
        )
        
        return True
    
    def update_positions(self, prices: Dict[str, float]):
        """
        Atualiza preços atuais e P&L de todas as posições.
        
        Args:
            prices: Dicionário {symbol: current_price}
        """
        for position_key, position in self.positions.items():
            symbol = position.symbol
            if symbol in prices:
                position.update_pnl(prices[symbol])
    
    def get_positions(self, strategy_id: Optional[str] = None) -> List[Position]:
        """
        Retorna lista de posições.
        
        Args:
            strategy_id: Se fornecido, filtra por estratégia
            
        Returns:
            Lista de posições
        """
        positions = list(self.positions.values())
        if strategy_id:
            positions = [p for p in positions if p.strategy_id == strategy_id]
        return positions
    
    def get_total_pnl(self) -> float:
        """Retorna P&L total (realizado + não realizado)."""
        total = 0.0
        for position in self.positions.values():
            total += position.unrealized_pnl
        return total
    
    def get_strategy_pnl(self, strategy_id: str) -> float:
        """Retorna P&L de uma estratégia específica."""
        positions = self.get_positions(strategy_id)
        return sum(p.unrealized_pnl for p in positions)
