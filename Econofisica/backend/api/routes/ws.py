"""
Endpoint WebSocket para atualizações em tempo real.

Clientes conectam em:
  ws://localhost:8001/ws           — recebe todos os eventos
  ws://localhost:8001/ws/{robot_id} — recebe eventos de um robô específico
"""
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.api.websocket.manager import ws_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])


@router.websocket("/ws")
async def websocket_global(websocket: WebSocket):
    """WebSocket global — recebe eventos de todos os robôs."""
    await ws_manager.connect(websocket)
    try:
        while True:
            # Mantém conexão viva (o cliente pode enviar ping)
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket global erro: {e}")
        ws_manager.disconnect(websocket)


@router.websocket("/ws/{robot_id}")
async def websocket_robot(websocket: WebSocket, robot_id: str):
    """WebSocket por robô — recebe apenas eventos daquele robô + globais."""
    await ws_manager.connect(websocket, topic=robot_id)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, topic=robot_id)
    except Exception as e:
        logger.error(f"WebSocket robot {robot_id} erro: {e}")
        ws_manager.disconnect(websocket, topic=robot_id)
