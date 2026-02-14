"""
Portfolio Manager - Gerenciador Principal de Produção

Integra executor, monitor e alertas para gerenciar portfólio completo de estratégias.
Suporta position sizing dinâmico (Kelly, Volatility Targeting).
"""

import numpy as np
from typing import Dict, List, Optional, Callable, Any
from datetime import datetime, timedelta
import logging

from .executor import StrategyExecutor, Order, Position
from .monitor import PerformanceMonitor, MetricTracker
from .alerts import AlertManager, AlertLevel, create_console_handler

try:
    from ..risk.position_sizing import (
        KellyCriterion,
        VolatilityTargeting,
        RiskParity,
    )
except ImportError:
    KellyCriterion = None
    VolatilityTargeting = None
    RiskParity = None


class PortfolioManager:
    """
    Gerenciador principal de portfólio em produção.
    
    Integra execução, monitoramento e alertas.
    """
    
    def __init__(
        self,
        total_capital: float = 100000.0,
        capital_allocation: Optional[Dict[str, float]] = None,
        max_position_size: float = 0.1,
        slippage: float = 0.001,
        fees: float = 0.001,
        logger: Optional[logging.Logger] = None,
        position_sizing_method: str = "fixed",
        vol_target: float = 0.02,
        kelly_fraction: float = 0.5,
    ):
        """
        Inicializa gerenciador de portfólio.

        Args:
            total_capital: Capital total disponível
            capital_allocation: Alocação de capital por estratégia (dict)
            max_position_size: Tamanho máximo de posição (fração)
            slippage: Slippage estimado
            fees: Taxa de comissão
            logger: Logger
            position_sizing_method: 'fixed' | 'kelly' | 'vol_targeting'
            vol_target: Volatilidade alvo para vol_targeting (ex: 0.02 = 2%)
            kelly_fraction: Fração do Kelly (ex: 0.5 = half-Kelly)
        """
        self.total_capital = total_capital
        self.capital_allocation = capital_allocation or {}
        self.max_position_size = max_position_size
        self.logger = logger or logging.getLogger(__name__)
        self.position_sizing_method = position_sizing_method
        self.vol_target = vol_target
        self.kelly_fraction = kelly_fraction
        
        # Inicializa componentes
        self.executor = StrategyExecutor(
            capital_per_strategy=self.capital_allocation,
            max_position_size=max_position_size,
            slippage=slippage,
            fees=fees,
            logger=self.logger,
        )
        
        self.monitor = PerformanceMonitor(logger=self.logger)
        self.alerts = AlertManager(logger=self.logger)
        
        # Registra handler de console para alertas
        create_console_handler(self.alerts)
        
        # Estratégias registradas
        self.strategies: Dict[str, Dict[str, Any]] = {}
        
        # Preços atuais
        self.current_prices: Dict[str, float] = {}
        
        # Callbacks
        self.on_signal: Optional[Callable[[str, str, bool], None]] = None
    
    def register_strategy(
        self,
        strategy_id: str,
        strategy_func: Callable,
        symbol: str,
        capital: Optional[float] = None
    ):
        """
        Registra uma estratégia para operação.
        
        Args:
            strategy_id: ID único da estratégia
            strategy_func: Função da estratégia (aceita dict de dados, retorna bool)
            symbol: Símbolo do ativo (ex: 'BTC/USD')
            capital: Capital alocado para esta estratégia (se None, divide igualmente)
        """
        if capital is None:
            # Divide capital igualmente entre estratégias já registradas + esta
            n_strategies = len(self.strategies) + 1
            capital = self.total_capital / n_strategies
            # Ajusta capital das outras estratégias
            for sid in self.strategies:
                self.capital_allocation[sid] = capital
        
        self.capital_allocation[strategy_id] = capital
        self.executor.capital_per_strategy[strategy_id] = capital
        
        self.strategies[strategy_id] = {
            'func': strategy_func,
            'symbol': symbol,
            'capital': capital
        }
        
        self.monitor.register_strategy(strategy_id)
        
        self.logger.info(
            f"Estrategia {strategy_id} registrada | Symbol: {symbol} | Capital: ${capital:,.2f}"
        )
        
        self.alerts.info(
            f"Estrategia {strategy_id} registrada",
            {'strategy_id': strategy_id, 'symbol': symbol, 'capital': capital}
        )

    def get_strategy_trade_history(self, strategy_id: str) -> List[float]:
        """Retorna lista de retornos (P&L por trade) da estratégia para Kelly dinâmico."""
        if strategy_id not in self.monitor.strategy_trackers:
            return []
        tracker = self.monitor.strategy_trackers[strategy_id]
        return list(tracker.returns)

    def estimate_current_volatility(self, strategy_id: str) -> float:
        """Estima volatilidade atual da estratégia (std dos retornos recentes)."""
        trades = self.get_strategy_trade_history(strategy_id)
        if len(trades) < 5:
            return 0.02
        return float(np.std(trades))

    def calculate_position_size(
        self,
        strategy_id: str,
        signal_confidence: float = 1.0,
    ) -> float:
        """
        Calcula tamanho de posição (fração do capital) dinamicamente.

        Returns:
            Fração do capital da estratégia a usar (0-1).
        """
        base_capital = self.capital_allocation.get(strategy_id, 0.0)
        if base_capital <= 0:
            return self.max_position_size

        if self.position_sizing_method == "fixed":
            return self.max_position_size * signal_confidence

        if self.position_sizing_method == "kelly" and KellyCriterion is not None:
            trades = self.get_strategy_trade_history(strategy_id)
            kelly_size = KellyCriterion.dynamic_kelly(
                trades,
                kelly_fraction=self.kelly_fraction,
            )
            return min(
                self.max_position_size,
                float(kelly_size * signal_confidence),
            )

        if (
            self.position_sizing_method == "vol_targeting"
            and VolatilityTargeting is not None
        ):
            current_vol = self.estimate_current_volatility(strategy_id)
            base_size = base_capital * self.max_position_size
            vol_size = VolatilityTargeting.calculate_vol_adjusted_size(
                target_vol=self.vol_target,
                current_vol=current_vol,
                base_size=base_size,
            )
            fraction = vol_size / base_capital if base_capital > 0 else self.max_position_size
            return min(1.0, float(fraction * signal_confidence))

        return self.max_position_size * signal_confidence

    def update_prices(self, prices: Dict[str, float]):
        """
        Atualiza preços atuais dos ativos.
        
        Args:
            prices: Dicionário {symbol: price}
        """
        self.current_prices.update(prices)
        self.executor.update_positions(prices)
    
    def process_signals(
        self,
        data: Dict[str, np.ndarray],
        timestamp: Optional[datetime] = None
    ):
        """
        Processa sinais de todas as estratégias registradas.
        
        Args:
            data: Dicionário com dados de mercado (usado pelas estratégias)
            timestamp: Timestamp dos dados
        """
        if timestamp is None:
            timestamp = datetime.now()
        
        for strategy_id, strategy_info in self.strategies.items():
            try:
                # Gera sinal da estratégia
                signal = strategy_info['func'](data)
                
                # Converte para booleano se necessário
                if isinstance(signal, np.ndarray):
                    # Pega último sinal
                    signal = bool(signal[-1]) if len(signal) > 0 else False
                else:
                    signal = bool(signal)
                
                symbol = strategy_info['symbol']
                current_price = self.current_prices.get(symbol)
                
                if current_price is None:
                    self.logger.warning(
                        f"Preco nao disponivel para {symbol} (Estrategia: {strategy_id})"
                    )
                    continue
                
                # Callback
                if self.on_signal:
                    self.on_signal(strategy_id, symbol, signal)

                # Tamanho de posição (dinâmico ou fixo)
                position_fraction = self.calculate_position_size(
                    strategy_id, signal_confidence=1.0
                )

                # Executa sinal
                order = self.executor.execute_signal(
                    strategy_id=strategy_id,
                    symbol=symbol,
                    signal=signal,
                    current_price=current_price,
                    timestamp=timestamp,
                    position_size_fraction=position_fraction,
                )
                
                # Se ordem foi criada, preenche imediatamente (simulação)
                if order:
                    self.executor.fill_order(order.order_id)
                    
                    # Atualiza monitor com retorno
                    # Calcula retorno aproximado (simplificado)
                    if order.side == 'sell' and order.filled_price and order.filled_quantity:
                        # Fechou posição, calcula retorno
                        position_key = (strategy_id, symbol)
                        if position_key in self.executor.positions:
                            pos = self.executor.positions[position_key]
                            return_pct = (order.filled_price - pos.entry_price) / pos.entry_price
                            self.monitor.update_strategy_return(strategy_id, return_pct, timestamp)
                
            except Exception as e:
                self.logger.error(
                    f"Erro ao processar sinal da estrategia {strategy_id}: {e}",
                    exc_info=True
                )
                self.alerts.error(
                    f"Erro ao processar estrategia {strategy_id}",
                    {'strategy_id': strategy_id, 'error': str(e)}
                )
    
    def check_conditions(self):
        """Verifica condições e gera alertas."""
        alerts = self.monitor.check_conditions()
        
        for alert_data in alerts:
            level = AlertLevel.WARNING if alert_data['level'] == 'warning' else AlertLevel.INFO
            self.alerts.send_alert(level, alert_data['message'], alert_data)
    
    def get_portfolio_summary(self) -> Dict[str, Any]:
        """
        Retorna resumo completo do portfólio.
        
        Returns:
            Dicionário com resumo
        """
        # Métricas do monitor
        monitor_summary = self.monitor.get_portfolio_summary()
        
        # Posições
        positions = self.executor.get_positions()
        positions_summary = []
        for pos in positions:
            positions_summary.append({
                'strategy_id': pos.strategy_id,
                'symbol': pos.symbol,
                'quantity': pos.quantity,
                'entry_price': pos.entry_price,
                'current_price': pos.current_price,
                'unrealized_pnl': pos.unrealized_pnl,
                'pnl_pct': (pos.unrealized_pnl / (pos.entry_price * abs(pos.quantity)) * 100) 
                            if pos.entry_price > 0 else 0
            })
        
        # P&L total
        total_pnl = self.executor.get_total_pnl()
        
        # Capital utilizado
        total_used = sum(
            abs(pos.quantity) * (pos.current_price or pos.entry_price)
            for pos in positions
        )
        
        return {
            'timestamp': datetime.now(),
            'total_capital': self.total_capital,
            'capital_used': total_used,
            'capital_available': self.total_capital - total_used,
            'total_pnl': total_pnl,
            'total_return_pct': (total_pnl / self.total_capital * 100) if self.total_capital > 0 else 0,
            'num_strategies': len(self.strategies),
            'num_positions': len(positions),
            'positions': positions_summary,
            'performance': monitor_summary,
            'alert_stats': self.alerts.get_statistics()
        }
    
    def run_cycle(
        self,
        data: Dict[str, np.ndarray],
        prices: Dict[str, float],
        timestamp: Optional[datetime] = None
    ):
        """
        Executa um ciclo completo: atualiza preços, processa sinais, verifica condições.
        
        Args:
            data: Dados de mercado
            prices: Preços atuais
            timestamp: Timestamp
        """
        # Atualiza preços
        self.update_prices(prices)
        
        # Processa sinais
        self.process_signals(data, timestamp)
        
        # Verifica condições
        self.check_conditions()
        
        # Retorna resumo
        return self.get_portfolio_summary()
