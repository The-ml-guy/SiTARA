"""Fast desktop mouse and keyboard input controller guarded by SafetyGuard."""

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger("InputControl")

try:
    import pyautogui

    pyautogui.FAILSAFE = True  # Move mouse to corner to abort
    pyautogui.PAUSE = 0.0
except ImportError:
    pyautogui = None
    logger.warning("pyautogui is not installed or available. InputControl will run in mock mode.")


class InputControl:
    @staticmethod
    def _is_available() -> bool:
        return pyautogui is not None

    @staticmethod
    def _check_safety() -> Optional[Dict[str, Any]]:
        try:
            from sitara.core.safety_guard import SafetyGuard
            return SafetyGuard.get_instance().check_safe_to_act()
        except Exception:
            return None

    @staticmethod
    def _record_input(cursor_pos=None) -> None:
        try:
            from sitara.core.safety_guard import SafetyGuard
            SafetyGuard.get_instance().record_agent_input(cursor_pos=cursor_pos)
        except Exception:
            pass

    @classmethod
    def move_mouse(cls, x: int, y: int, duration: float = 0.0) -> Dict[str, Any]:
        """Moves mouse to coordinate X, Y on the primary monitor screen."""
        unsafe = cls._check_safety()
        if unsafe:
            return unsafe
        if not cls._is_available():
            return {"status": "mock", "message": f"Mock move mouse to ({x}, {y})"}
        try:
            screen_width, screen_height = pyautogui.size()
            if x < 0 or x >= screen_width or y < 0 or y >= screen_height:
                return {
                    "status": "error",
                    "message": f"Coordinates ({x}, {y}) out of screen bounds ({screen_width}x{screen_height})",
                }
            pyautogui.moveTo(x, y, duration=max(0.0, float(duration)))
            cls._record_input((int(x), int(y)))
            return {"status": "success", "message": f"Moved mouse to ({x}, {y})"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @classmethod
    def click_mouse(
        cls,
        x: Optional[int] = None,
        y: Optional[int] = None,
        button: str = "left",
        double: bool = False,
        duration: float = 0.0,
    ) -> Dict[str, Any]:
        """Clicks the mouse at current position or optional coordinate X, Y."""
        unsafe = cls._check_safety()
        if unsafe:
            return unsafe
        if not cls._is_available():
            return {"status": "mock", "message": f"Mock click {button} mouse at ({x}, {y})"}
        try:
            if x is not None and y is not None:
                move_res = cls.move_mouse(x, y, duration=duration)
                if move_res["status"] in {"error", "stopped"}:
                    return move_res

            clicks = 2 if double else 1
            pyautogui.click(button=button, clicks=clicks)
            cls._record_input((int(x), int(y)) if (x is not None and y is not None) else None)
            return {
                "status": "success",
                "message": f"Clicked mouse {button} at current position (double={double})",
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @classmethod
    def type_text(cls, text: str, press_enter: bool = False, interval: float = 0.0) -> Dict[str, Any]:
        """Types string text simulating keyboard input (supports fast paste for Unicode)."""
        unsafe = cls._check_safety()
        if unsafe:
            return unsafe
        if not cls._is_available():
            return {"status": "mock", "message": f"Mock type text: {text} (enter={press_enter})"}
        try:
            if text.isascii():
                pyautogui.write(text, interval=max(0.0, float(interval)))
            else:
                import pyperclip

                prev = None
                try:
                    prev = pyperclip.paste()
                except Exception:
                    pass
                pyperclip.copy(text)
                pyautogui.hotkey("ctrl", "v")
                if prev is not None:
                    try:
                        pyperclip.copy(prev)
                    except Exception:
                        pass
            if press_enter:
                pyautogui.press("enter")
            cls._record_input()
            return {"status": "success", "message": f"Successfully typed: {text}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @classmethod
    def key_press(cls, key: str) -> Dict[str, Any]:
        """Presses a single key or key combination (e.g., 'ctrl+c' or 'enter')."""
        unsafe = cls._check_safety()
        if unsafe:
            return unsafe
        if not cls._is_available():
            return {"status": "mock", "message": f"Mock press key: {key}"}
        try:
            if "+" in key:
                keys = [k.strip() for k in key.split("+") if k.strip()]
                for k in keys:
                    pyautogui.keyDown(k)
                for k in reversed(keys):
                    pyautogui.keyUp(k)
            else:
                pyautogui.press(key)
            cls._record_input()
            return {"status": "success", "message": f"Pressed key: {key}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
