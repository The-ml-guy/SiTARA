import asyncio
import json
import logging
import threading
from typing import Any, Dict, List, Optional, Set
from fastapi import WebSocket

logger = logging.getLogger("WebSocketBus")


class WebSocketBus:
    """Thread-safe WebSocket broadcast hub bridging background agent threads and async FastAPI clients."""

    _instance: Optional["WebSocketBus"] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._clients: Set[WebSocket] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._clients_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "WebSocketBus":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        with self._clients_lock:
            self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        with self._clients_lock:
            self._clients.discard(ws)

    def broadcast(self, event_type: str, payload: Dict[str, Any]) -> None:
        """Schedules a JSON event broadcast from any thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        with self._clients_lock:
            if not self._clients:
                return
            targets = list(self._clients)

        message = json.dumps({"type": event_type, "data": payload})
        asyncio.run_coroutine_threadsafe(self._send_all(targets, message), loop)

    async def _send_all(self, targets: List[WebSocket], message: str) -> None:
        dead: List[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        if dead:
            with self._clients_lock:
                for ws in dead:
                    self._clients.discard(ws)
