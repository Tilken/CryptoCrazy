"""
WebSocket Manager para comunicação em tempo real.

Uso:
- Progresso de evolução genética
- Updates de preços
- Alertas de posição
- Tópicos: evolution_progress, prices, alerts
"""

from fastapi import WebSocket
from typing import Dict, List
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class WebSocketManager:
    """Gerencia conexões WebSocket."""

    def __init__(self):
        # client_id -> WebSocket
        self.active_connections: Dict[str, WebSocket] = {}
        # client_id -> subscription topics
        self.subscriptions: Dict[str, List[str]] = {}

    async def connect(self, websocket: WebSocket, client_id: str):
        """Aceita nova conexão."""
        await websocket.accept()
        self.active_connections[client_id] = websocket
        self.subscriptions[client_id] = []

        # Envia mensagem de boas-vindas
        await self.send_personal_message(
            json.dumps({
                "type": "connection",
                "message": "Connected to CryptoQuant API",
                "client_id": client_id,
                "timestamp": datetime.now().isoformat(),
            }),
            client_id,
        )
        logger.info("WebSocket connected: %s", client_id)

    def disconnect(self, client_id: str):
        """Remove conexão."""
        if client_id in self.active_connections:
            del self.active_connections[client_id]
        if client_id in self.subscriptions:
            del self.subscriptions[client_id]
        logger.info("WebSocket disconnected: %s", client_id)

    async def send_personal_message(self, message: str, client_id: str):
        """Envia mensagem para cliente específico."""
        if client_id in self.active_connections:
            try:
                await self.active_connections[client_id].send_text(message)
            except Exception as e:
                logger.warning("Send to %s failed: %s", client_id, e)

    async def broadcast(self, message: str):
        """Broadcast para todos os clientes."""
        disconnected = []

        for client_id, connection in self.active_connections.items():
            try:
                await connection.send_text(message)
            except Exception:
                disconnected.append(client_id)

        for client_id in disconnected:
            self.disconnect(client_id)

    async def send_to_topic(self, topic: str, message: dict):
        """Envia para clientes inscritos em um tópico."""
        message_json = json.dumps({
            "topic": topic,
            "data": message,
            "timestamp": datetime.now().isoformat(),
        })

        for client_id, topics in list(self.subscriptions.items()):
            if topic in topics:
                await self.send_personal_message(message_json, client_id)

    def subscribe(self, client_id: str, topic: str):
        """Inscreve cliente em tópico."""
        if client_id in self.subscriptions:
            if topic not in self.subscriptions[client_id]:
                self.subscriptions[client_id].append(topic)

    def unsubscribe(self, client_id: str, topic: str):
        """Remove inscrição."""
        if client_id in self.subscriptions:
            if topic in self.subscriptions[client_id]:
                self.subscriptions[client_id].remove(topic)


# Singleton global
ws_manager = WebSocketManager()
