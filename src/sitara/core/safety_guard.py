"""Low-latency Windows safety guard: double-Esc kill switch, human takeover pause, and HUD exclusion."""

import ctypes
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

logger = logging.getLogger("SafetyGuard")

_VK_ESCAPE = 0x1B
_WDA_EXCLUDEFROMCAPTURE = 0x00000011


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def exclude_window_from_capture(hwnd: int) -> bool:
    """Excludes a Win32 window handle from desktop screenshots using WDA_EXCLUDEFROMCAPTURE."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(ctypes.c_void_p(int(hwnd)), _WDA_EXCLUDEFROMCAPTURE))
    except Exception as exc:
        logger.debug(f"SetWindowDisplayAffinity failed for hwnd={hwnd}: {exc}")
        return False


class SafetyGuard:
    """Guards autonomous desktop UI/input execution against runaway actions and cursor fights."""

    _instance: Optional["SafetyGuard"] = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.session_active = False
        self.abort_requested = False
        self.abort_reason = ""
        self._on_abort: Optional[Callable[[], Any]] = None

        self._monitor_thread: Optional[threading.Thread] = None
        self._stop_monitor = threading.Event()

        self._last_agent_input_ms: int = 0
        self._last_agent_cursor: Optional[Tuple[int, int]] = None
        self._last_esc_tap: float = 0.0
        self._esc_was_down: bool = False
        self.double_esc_window: float = 0.65

    @classmethod
    def get_instance(cls) -> "SafetyGuard":
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def set_abort_callback(self, callback: Optional[Callable[[], Any]]) -> None:
        with self._lock:
            self._on_abort = callback

    @staticmethod
    def _get_tick_and_last_input_ms() -> Tuple[int, int]:
        if os.name != "nt":
            return 0, 0
        try:
            lii = _LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                tick = int(ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF)
                return tick, int(lii.dwTime)
        except Exception:
            pass
        return 0, 0

    @staticmethod
    def _get_cursor_pos() -> Optional[Tuple[int, int]]:
        if os.name != "nt":
            return None
        try:
            pt = _POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                return int(pt.x), int(pt.y)
        except Exception:
            pass
        return None

    @staticmethod
    def _is_escape_pressed() -> bool:
        if os.name != "nt":
            return False
        try:
            return bool(ctypes.windll.user32.GetAsyncKeyState(_VK_ESCAPE) & 0x8000)
        except Exception:
            return False

    def begin_session(self, on_abort: Optional[Callable[[], Any]] = None) -> None:
        """Arms the global double-Esc kill switch and human-takeover baseline for a UI session."""
        with self._lock:
            self.abort_requested = False
            self.abort_reason = ""
            self.session_active = True
            if on_abort is not None:
                self._on_abort = on_abort
            _, last_ms = self._get_tick_and_last_input_ms()
            self._last_agent_input_ms = last_ms
            self._last_agent_cursor = self._get_cursor_pos()
            self._last_esc_tap = 0.0
            self._esc_was_down = self._is_escape_pressed()
            self._stop_monitor.clear()
            if os.name == "nt" and (self._monitor_thread is None or not self._monitor_thread.is_alive()):
                self._monitor_thread = threading.Thread(
                    target=self._watch_escape_loop, daemon=True, name="SafetyEscMonitor"
                )
                self._monitor_thread.start()

    def end_session(self) -> None:
        """Disarms active UI session monitoring."""
        with self._lock:
            self.session_active = False
            self._last_agent_cursor = None
            self._stop_monitor.set()

    def reset_abort(self) -> None:
        with self._lock:
            self.abort_requested = False
            self.abort_reason = ""

    def trigger_abort(self, reason: str) -> None:
        """Marks execution aborted and invokes the registered runtime stop callback once."""
        cb: Optional[Callable[[], Any]] = None
        with self._lock:
            already = self.abort_requested
            self.abort_requested = True
            self.abort_reason = reason
            self.session_active = False
            self._stop_monitor.set()
            if not already:
                cb = self._on_abort
        if cb is not None:
            logger.warning(f"[SafetyGuard] {reason}")
            try:
                cb()
            except Exception as exc:
                logger.debug(f"SafetyGuard abort callback error: {exc}")

    def record_agent_input(self, cursor_pos: Optional[Tuple[int, int]] = None) -> None:
        """Updates baseline timestamp/cursor immediately after SiTARA sends synthetic input."""
        with self._lock:
            _, last_ms = self._get_tick_and_last_input_ms()
            self._last_agent_input_ms = last_ms
            self._last_agent_cursor = cursor_pos if cursor_pos is not None else self._get_cursor_pos()

    def process_escape_sample(self, pressed: bool, now: Optional[float] = None) -> bool:
        """Processes a single Escape key sample; returns True if double-Esc abort triggered."""
        ts = time.monotonic() if now is None else now
        triggered = False
        with self._lock:
            if not self.session_active or self.abort_requested:
                self._esc_was_down = pressed
                return False
            if pressed and not self._esc_was_down:
                if self._last_esc_tap and (ts - self._last_esc_tap) <= self.double_esc_window:
                    triggered = True
                else:
                    self._last_esc_tap = ts
            self._esc_was_down = pressed
        if triggered:
            self.trigger_abort("Emergency double-Escape abort triggered by user.")
        return triggered

    def _watch_escape_loop(self) -> None:
        while not self._stop_monitor.is_set():
            if not self.session_active:
                break
            self.process_escape_sample(self._is_escape_pressed())
            self._stop_monitor.wait(0.015)

    def check_safe_to_act(self) -> Optional[Dict[str, Any]]:
        """Returns a stopped error dict if aborted or if physical user takeover occurred, else None."""
        with self._lock:
            if self.abort_requested:
                return {"status": "stopped", "message": self.abort_reason or "Execution aborted by SafetyGuard."}
            if not self.session_active:
                return None
            baseline_ms = self._last_agent_input_ms
            baseline_cursor = self._last_agent_cursor

        # Check physical mouse displacement or recent user input during an active session
        cur_pos = self._get_cursor_pos()
        if baseline_cursor is not None and cur_pos is not None:
            dx = abs(cur_pos[0] - baseline_cursor[0])
            dy = abs(cur_pos[1] - baseline_cursor[1])
            if dx > 60 or dy > 60:
                reason = "Paused: physical mouse movement detected (human takeover)."
                self.trigger_abort(reason)
                return {"status": "stopped", "message": reason}

        tick, last_ms = self._get_tick_and_last_input_ms()
        if tick and baseline_ms and last_ms > baseline_ms + 80:
            # Verify input happened recently rather than wrapping
            if (tick - last_ms) & 0xFFFFFFFF < 5000:
                reason = "Paused: physical keyboard/mouse input detected (human takeover)."
                self.trigger_abort(reason)
                return {"status": "stopped", "message": reason}

        return None
