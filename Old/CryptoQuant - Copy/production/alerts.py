"""
Alert System - Sistema de Alertas

Sistema de alertas para notificações via logs, console e futuramente Telegram/Email.
"""

import logging
from typing import Dict, List, Optional, Callable, Any
from enum import Enum
from datetime import datetime
from dataclasses import dataclass


class AlertLevel(Enum):
    """Níveis de alerta."""
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class Alert:
    """Representa um alerta."""
    level: AlertLevel
    message: str
    timestamp: datetime
    data: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.data is None:
            self.data = {}


class AlertManager:
    """
    Gerenciador de alertas.
    
    Coleta alertas de diferentes fontes e os distribui para handlers configurados.
    """
    
    def __init__(self, logger: Optional[logging.Logger] = None):
        """
        Inicializa gerenciador de alertas.
        
        Args:
            logger: Logger para logs
        """
        self.logger = logger or logging.getLogger(__name__)
        
        # Handlers de alerta
        self.handlers: List[Callable[[Alert], None]] = []
        
        # Histórico de alertas
        self.alert_history: List[Alert] = []
        self.max_history = 1000
        
        # Estatísticas
        self.alert_counts = {level: 0 for level in AlertLevel}
    
    def register_handler(self, handler: Callable[[Alert], None]):
        """
        Registra um handler de alerta.
        
        Args:
            handler: Função que recebe Alert e processa
        """
        self.handlers.append(handler)
    
    def send_alert(
        self,
        level: AlertLevel,
        message: str,
        data: Optional[Dict[str, Any]] = None
    ):
        """
        Envia um alerta.
        
        Args:
            level: Nível do alerta
            message: Mensagem do alerta
            data: Dados adicionais (opcional)
        """
        alert = Alert(
            level=level,
            message=message,
            timestamp=datetime.now(),
            data=data or {}
        )
        
        # Adiciona ao histórico
        self.alert_history.append(alert)
        if len(self.alert_history) > self.max_history:
            self.alert_history = self.alert_history[-self.max_history:]
        
        # Atualiza estatísticas
        self.alert_counts[level] = self.alert_counts.get(level, 0) + 1
        
        # Processa handlers
        for handler in self.handlers:
            try:
                handler(alert)
            except Exception as e:
                self.logger.error(f"Erro ao processar alerta no handler: {e}")
        
        # Log padrão
        log_level_map = {
            AlertLevel.INFO: logging.INFO,
            AlertLevel.WARNING: logging.WARNING,
            AlertLevel.ERROR: logging.ERROR,
            AlertLevel.CRITICAL: logging.CRITICAL
        }
        
        self.logger.log(
            log_level_map.get(level, logging.INFO),
            f"[ALERTA {level.value.upper()}] {message}"
        )
    
    def info(self, message: str, data: Optional[Dict[str, Any]] = None):
        """Envia alerta de nível INFO."""
        self.send_alert(AlertLevel.INFO, message, data)
    
    def warning(self, message: str, data: Optional[Dict[str, Any]] = None):
        """Envia alerta de nível WARNING."""
        self.send_alert(AlertLevel.WARNING, message, data)
    
    def error(self, message: str, data: Optional[Dict[str, Any]] = None):
        """Envia alerta de nível ERROR."""
        self.send_alert(AlertLevel.ERROR, message, data)
    
    def critical(self, message: str, data: Optional[Dict[str, Any]] = None):
        """Envia alerta de nível CRITICAL."""
        self.send_alert(AlertLevel.CRITICAL, message, data)
    
    def get_recent_alerts(
        self,
        level: Optional[AlertLevel] = None,
        limit: int = 10
    ) -> List[Alert]:
        """
        Retorna alertas recentes.
        
        Args:
            level: Filtrar por nível (opcional)
            limit: Número máximo de alertas
            
        Returns:
            Lista de alertas
        """
        alerts = self.alert_history[-limit:] if limit > 0 else self.alert_history
        
        if level is not None:
            alerts = [a for a in alerts if a.level == level]
        
        return alerts
    
    def get_statistics(self) -> Dict[str, Any]:
        """Retorna estatísticas de alertas."""
        return {
            'total_alerts': len(self.alert_history),
            'by_level': {level.value: count for level, count in self.alert_counts.items()},
            'recent_alerts': len([a for a in self.alert_history[-100:]])
        }


def create_console_handler(alert_manager: AlertManager):
    """Cria handler que imprime alertas no console."""
    def console_handler(alert: Alert):
        level_symbol = {
            AlertLevel.INFO: "[INFO]",
            AlertLevel.WARNING: "[AVISO]",
            AlertLevel.ERROR: "[ERRO]",
            AlertLevel.CRITICAL: "[CRITICO]"
        }.get(alert.level, "[?]")
        
        print(f"{level_symbol} {alert.timestamp.strftime('%Y-%m-%d %H:%M:%S')} - {alert.message}")
        if alert.data:
            print(f"  Dados: {alert.data}")
    
    alert_manager.register_handler(console_handler)
    return console_handler
