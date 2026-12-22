import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from sitara.core.ws_bus import WebSocketBus


class ApprovalManager:
    """
    Human-in-the-loop approval gate for risky operations (e.g. elevated PowerShell).
    Blocks the calling worker thread until the user approves/denies via API or timeout expires.
    """

    _instance: Optional["ApprovalManager"] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._pending: Dict[str, Dict[str, Any]] = {}
        self._events: Dict[str, threading.Event] = {}
        self._decisions: Dict[str, bool] = {}
        self._state_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "ApprovalManager":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def list_pending(self) -> List[Dict[str, Any]]:
        with self._state_lock:
            return [dict(v) for v in self._pending.values()]

    def request_approval(
        self,
        action: str,
        detail: str,
        timeout_seconds: float = 60.0,
    ) -> bool:
        req_id = uuid.uuid4().hex[:8]
        ev = threading.Event()
        entry = {
            "id": req_id,
            "action": action,
            "detail": detail,
            "created_at": time.time(),
        }
        with self._state_lock:
            self._pending[req_id] = entry
            self._events[req_id] = ev

        WebSocketBus.get_instance().broadcast("approval_request", entry)
        completed = ev.wait(timeout=timeout_seconds)

        with self._state_lock:
            self._pending.pop(req_id, None)
            self._events.pop(req_id, None)
            approved = self._decisions.pop(req_id, False) and completed

        WebSocketBus.get_instance().broadcast(
            "approval_resolved", {"id": req_id, "approved": approved}
        )
        return approved

    def resolve(self, req_id: str, approved: bool) -> bool:
        with self._state_lock:
            ev = self._events.get(req_id)
            if ev is None or ev.is_set():
                return False
            self._decisions[req_id] = approved
            ev.set()
            return True
