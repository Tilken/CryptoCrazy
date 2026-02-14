"""
Performance Monitor - Monitoramento em Tempo Real

Monitora performance de estratégias, métricas de portfólio e gera alertas.
"""

import numpy as np
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from collections import deque
import logging


@dataclass
class MetricSnapshot:
    """Snapshot de métricas em um momento específico."""
    timestamp: datetime
    total_pnl: float
    total_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    num_trades: int
    strategy_metrics: Dict[str, Dict[str, float]] = field(default_factory=dict)


class MetricTracker:
    """
    Rastreia métricas de performance ao longo do tempo.
    """
    
    def __init__(self, window_size: int = 100):
        """
        Inicializa tracker.
        
        Args:
            window_size: Tamanho da janela para cálculos móveis
        """
        self.window_size = window_size
        
        # Histórico de retornos
        self.returns: deque = deque(maxlen=window_size)
        self.timestamps: deque = deque(maxlen=window_size)
        
        # Métricas acumuladas
        self.total_trades = 0
        self.winning_trades = 0
        self.total_pnl = 0.0
        self.peak_equity = 0.0
        self.max_drawdown = 0.0
        
        # Histórico de snapshots
        self.snapshots: List[MetricSnapshot] = []
    
    def add_return(self, return_value: float, timestamp: Optional[datetime] = None):
        """
        Adiciona retorno ao histórico.
        
        Args:
            return_value: Retorno (fração, ex: 0.01 = 1%)
            timestamp: Timestamp do retorno
        """
        if timestamp is None:
            timestamp = datetime.now()
        
        self.returns.append(return_value)
        self.timestamps.append(timestamp)
        
        # Atualiza métricas acumuladas
        self.total_pnl += return_value
        if return_value > 0:
            self.winning_trades += 1
        self.total_trades += 1
        
        # Atualiza peak e drawdown
        current_equity = 1.0 + self.total_pnl
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity
        
        drawdown = (self.peak_equity - current_equity) / self.peak_equity
        if drawdown > self.max_drawdown:
            self.max_drawdown = drawdown
    
    def get_current_metrics(self) -> Dict[str, float]:
        """
        Calcula métricas atuais.
        
        Returns:
            Dicionário com métricas
        """
        if len(self.returns) == 0:
            return {
                'total_return': 0.0,
                'sharpe_ratio': 0.0,
                'max_drawdown': 0.0,
                'win_rate': 0.0,
                'num_trades': 0,
                'volatility': 0.0
            }
        
        returns_array = np.array(self.returns)
        
        # Retorno total
        total_return = self.total_pnl
        
        # Sharpe Ratio (anualizado, assumindo retornos diários)
        mean_return = np.mean(returns_array)
        std_return = np.std(returns_array)
        sharpe_ratio = (mean_return / std_return * np.sqrt(252)) if std_return > 0 else 0.0
        
        # Win rate
        win_rate = self.winning_trades / self.total_trades if self.total_trades > 0 else 0.0
        
        # Volatilidade (anualizada)
        volatility = std_return * np.sqrt(252) if std_return > 0 else 0.0
        
        return {
            'total_return': total_return,
            'sharpe_ratio': sharpe_ratio,
            'max_drawdown': self.max_drawdown,
            'win_rate': win_rate,
            'num_trades': self.total_trades,
            'volatility': volatility,
            'mean_return': mean_return,
            'std_return': std_return
        }
    
    def take_snapshot(self, strategy_metrics: Optional[Dict[str, Dict[str, float]]] = None) -> MetricSnapshot:
        """
        Cria snapshot das métricas atuais.
        
        Args:
            strategy_metrics: Métricas por estratégia (opcional)
            
        Returns:
            Snapshot das métricas
        """
        current_metrics = self.get_current_metrics()
        
        snapshot = MetricSnapshot(
            timestamp=datetime.now(),
            total_pnl=current_metrics['total_return'],
            total_return=current_metrics['total_return'],
            sharpe_ratio=current_metrics['sharpe_ratio'],
            max_drawdown=current_metrics['max_drawdown'],
            win_rate=current_metrics['win_rate'],
            num_trades=current_metrics['num_trades'],
            strategy_metrics=strategy_metrics or {}
        )
        
        self.snapshots.append(snapshot)
        
        # Mantém apenas últimos N snapshots
        if len(self.snapshots) > self.window_size:
            self.snapshots = self.snapshots[-self.window_size:]
        
        return snapshot


class PerformanceMonitor:
    """
    Monitor de performance em tempo real.
    
    Monitora múltiplas estratégias e gera alertas baseados em métricas.
    """
    
    def __init__(
        self,
        check_interval: timedelta = timedelta(minutes=5),
        logger: Optional[logging.Logger] = None
    ):
        """
        Inicializa monitor.
        
        Args:
            check_interval: Intervalo entre verificações
            logger: Logger para logs
        """
        self.check_interval = check_interval
        self.logger = logger or logging.getLogger(__name__)
        
        # Trackers por estratégia
        self.strategy_trackers: Dict[str, MetricTracker] = {}
        self.portfolio_tracker = MetricTracker()
        
        # Última verificação
        self.last_check = datetime.now()
        
        # Limites de alerta
        self.max_drawdown_threshold = 0.20  # 20% drawdown
        self.min_sharpe_threshold = 0.5
        self.max_volatility_threshold = 0.50  # 50% volatilidade anual
    
    def register_strategy(self, strategy_id: str):
        """Registra uma estratégia para monitoramento."""
        if strategy_id not in self.strategy_trackers:
            self.strategy_trackers[strategy_id] = MetricTracker()
            self.logger.info(f"Estrategia {strategy_id} registrada para monitoramento")
    
    def update_strategy_return(
        self,
        strategy_id: str,
        return_value: float,
        timestamp: Optional[datetime] = None
    ):
        """
        Atualiza retorno de uma estratégia.
        
        Args:
            strategy_id: ID da estratégia
            return_value: Retorno (fração)
            timestamp: Timestamp
        """
        if strategy_id not in self.strategy_trackers:
            self.register_strategy(strategy_id)
        
        self.strategy_trackers[strategy_id].add_return(return_value, timestamp)
        self.portfolio_tracker.add_return(return_value, timestamp)
    
    def check_conditions(self) -> List[Dict[str, Any]]:
        """
        Verifica condições de alerta.
        
        Returns:
            Lista de alertas gerados
        """
        alerts = []
        current_time = datetime.now()
        
        # Verifica se é hora de checar
        if (current_time - self.last_check) < self.check_interval:
            return alerts
        
        self.last_check = current_time
        
        # Verifica métricas do portfólio
        portfolio_metrics = self.portfolio_tracker.get_current_metrics()
        
        if portfolio_metrics['max_drawdown'] > self.max_drawdown_threshold:
            alerts.append({
                'level': 'warning',
                'type': 'high_drawdown',
                'message': f"Drawdown alto: {portfolio_metrics['max_drawdown']*100:.2f}%",
                'value': portfolio_metrics['max_drawdown'],
                'threshold': self.max_drawdown_threshold
            })
        
        if portfolio_metrics['sharpe_ratio'] < self.min_sharpe_threshold:
            alerts.append({
                'level': 'info',
                'type': 'low_sharpe',
                'message': f"Sharpe Ratio baixo: {portfolio_metrics['sharpe_ratio']:.2f}",
                'value': portfolio_metrics['sharpe_ratio'],
                'threshold': self.min_sharpe_threshold
            })
        
        if portfolio_metrics['volatility'] > self.max_volatility_threshold:
            alerts.append({
                'level': 'warning',
                'type': 'high_volatility',
                'message': f"Volatilidade alta: {portfolio_metrics['volatility']*100:.2f}%",
                'value': portfolio_metrics['volatility'],
                'threshold': self.max_volatility_threshold
            })
        
        # Verifica métricas por estratégia
        for strategy_id, tracker in self.strategy_trackers.items():
            metrics = tracker.get_current_metrics()
            
            if metrics['max_drawdown'] > self.max_drawdown_threshold:
                alerts.append({
                    'level': 'warning',
                    'type': 'strategy_high_drawdown',
                    'strategy_id': strategy_id,
                    'message': f"Estrategia {strategy_id}: Drawdown alto {metrics['max_drawdown']*100:.2f}%",
                    'value': metrics['max_drawdown'],
                    'threshold': self.max_drawdown_threshold
                })
        
        return alerts
    
    def get_portfolio_summary(self) -> Dict[str, Any]:
        """
        Retorna resumo do portfólio.
        
        Returns:
            Dicionário com resumo
        """
        portfolio_metrics = self.portfolio_tracker.get_current_metrics()
        
        strategy_summaries = {}
        for strategy_id, tracker in self.strategy_trackers.items():
            strategy_summaries[strategy_id] = tracker.get_current_metrics()
        
        return {
            'portfolio': portfolio_metrics,
            'strategies': strategy_summaries,
            'num_strategies': len(self.strategy_trackers),
            'last_check': self.last_check
        }
    
    def get_snapshot(self) -> MetricSnapshot:
        """Cria snapshot completo do estado atual."""
        strategy_metrics = {
            strategy_id: tracker.get_current_metrics()
            for strategy_id, tracker in self.strategy_trackers.items()
        }
        
        return self.portfolio_tracker.take_snapshot(strategy_metrics)
