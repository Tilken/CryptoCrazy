"""
Gerenciador de conexões WebSocket.

Mantém uma lista de clientes conectados e permite broadcast de mensagens
para todos os assinantes ou para um robô específico.
"""
import json
import logging
from typing import Dict, Set
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """
    Gerencia conexões WebSocket ativas.

    Suporta:
      - Broadcast global (todos os clientes)
      - Broadcast por tópico (ex: robot_id específico)
    """

    def __init__(self):
        # Conexões globais (dashboard)
        self._global: Set[WebSocket] = set()
        # Conexões por tópico (robot_id → set de websockets)
        self._topics: Dict[str, Set[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, topic: str = None):
        await websocket.accept()
        if topic:
            if topic not in self._topics:
                self._topics[topic] = set()
            self._topics[topic].add(websocket)
        else:
            self._global.add(websocket)
        logger.debug(f"WebSocket conectado | tópico={topic} | total={self.count}")

    def disconnect(self, websocket: WebSocket, topic: str = None):
        if topic and topic in self._topics:
            self._topics[topic].discard(websocket)
        else:
            self._global.discard(websocket)
        logger.debug(f"WebSocket desconectado | tópico={topic}")

    @property
    def count(self) -> int:
        total = len(self._global)
        for sockets in self._topics.values():
            total += len(sockets)
        return total

    async def broadcast(self, data: dict, topic: str = None):
        """
        Envia mensagem para todos os clientes (ou apenas os do tópico).
        """
        message = json.dumps(data, default=str)
        targets = set()

        if topic and topic in self._topics:
            targets = self._topics[topic].copy()

        # Sempre envia para o global
        targets |= self._global.copy()

        dead = set()
        for ws in targets:
            try:
                await ws.send_text(message)
            except Exception:
                dead.add(ws)

        # Remove conexões mortas
        for ws in dead:
            self._global.discard(ws)
            for s in self._topics.values():
                s.discard(ws)

    async def send_robot_update(self, robot_id: str, event: str, data: dict):
        """Atalho para enviar atualização de um robô específico."""
        await self.broadcast({"event": event, "robot_id": robot_id, "data": data}, topic=robot_id)

    async def send_trade(self, robot_id: str, trade: dict):
        """Notifica novo trade (aberto ou fechado)."""
        await self.send_robot_update(robot_id, "trade", trade)

    async def send_signal(self, robot_id: str, signal: dict):
        """Notifica novo sinal gerado."""
        await self.send_robot_update(robot_id, "signal", signal)

    async def send_error(self, robot_id: str, message: str):
        """Notifica erro em um robô."""
        await self.send_robot_update(robot_id, "error", {"message": message})


# Instância global compartilhada
ws_manager = ConnectionManager()
