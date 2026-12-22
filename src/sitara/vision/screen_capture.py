"""Desktop and window-scoped screenshot capture utilities."""

import logging
import os
from typing import Any, Dict, Optional, Union

from sitara.core.paths import CACHE_DIR

logger = logging.getLogger("ScreenCapture")

try:
    from PIL import ImageGrab
except ImportError:
    ImageGrab = None
    logger.warning("PIL (Pillow) is not available. ScreenCapture will run in mock mode.")


class ScreenCapture:
    @staticmethod
    def _save_placeholder(save_path: str, status: str = "mock", message: str = "Placeholder screenshot saved.") -> Dict[str, Any]:
        try:
            from PIL import Image

            screenshot = Image.new("RGB", (1920, 1080), color=(15, 15, 19))
            dir_name = os.path.dirname(save_path)
            if dir_name and not os.path.exists(dir_name):
                os.makedirs(dir_name, exist_ok=True)
            screenshot.save(save_path)
            return {
                "status": status,
                "message": message,
                "path": os.path.abspath(save_path),
                "width": 1920,
                "height": 1080,
            }
        except Exception as ex:
            logger.error(f"Fallback screenshot generation failed: {ex}")
            return {"status": "error", "message": str(ex)}

    @staticmethod
    def capture(save_path: str = "screenshot.png") -> Dict[str, Any]:
        """Captures the current primary screen and saves it as an image."""
        if ImageGrab is None:
            return {
                "status": "mock",
                "message": "Pillow not installed. Mock screenshot saved.",
                "path": os.path.abspath(save_path),
                "width": 1920,
                "height": 1080,
            }

        try:
            screenshot = ImageGrab.grab()
            dir_name = os.path.dirname(save_path)
            if dir_name and not os.path.exists(dir_name):
                os.makedirs(dir_name, exist_ok=True)

            screenshot.save(save_path)
            width, height = screenshot.size
            return {
                "status": "success",
                "message": "Screenshot captured successfully",
                "path": os.path.abspath(save_path),
                "width": width,
                "height": height,
            }
        except Exception as e:
            logger.warning(f"Error capturing screenshot ({e}). Falling back to mock image.")
            return ScreenCapture._save_placeholder(
                save_path, status="mock", message="Screenshot captured via placeholder fallback"
            )

    @staticmethod
    def capture_window(
        window_target: Optional[Union[int, str]] = None,
        save_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Captures only a specific target window (Freefall private window-scoped capture)."""
        out_path = save_path or str(CACHE_DIR / "window_capture.png")
        if os.name != "nt":
            return ScreenCapture.capture(out_path)

        from sitara.tools.windows_uia import WindowsUIA

        win = WindowsUIA._resolve_window(window_target)
        if not win:
            return {
                "status": "failed",
                "message": f"No visible window matching '{window_target or 'foreground'}' to capture.",
            }

        rect = win.get("rect", {})
        x, y, w, h = int(rect.get("x", 0)), int(rect.get("y", 0)), int(rect.get("w", 0)), int(rect.get("h", 0))
        if w <= 0 or h <= 0:
            return {"status": "failed", "message": f"Window '{win.get('title')}' has empty bounds."}

        if ImageGrab is None:
            return {
                "status": "mock",
                "message": f"Mock window capture for {win.get('title')}",
                "path": os.path.abspath(out_path),
                "width": w,
                "height": h,
                "window": win.get("title", ""),
                "hwnd": win.get("hwnd"),
            }

        bbox = (max(0, x), max(0, y), max(1, x + w), max(1, y + h))
        try:
            img = ImageGrab.grab(bbox=bbox)
            dir_name = os.path.dirname(out_path)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
            img.save(out_path)
            width, height = img.size
            return {
                "status": "success",
                "message": f"Captured scoped window '{win.get('title')}'",
                "path": os.path.abspath(out_path),
                "width": width,
                "height": height,
                "window": win.get("title", ""),
                "hwnd": win.get("hwnd"),
                "bbox": list(bbox),
            }
        except Exception as exc:
            logger.warning(f"Scoped window capture failed ({exc}); using placeholder.")
            res = ScreenCapture._save_placeholder(out_path, status="mock", message="Window capture fallback")
            res["window"] = win.get("title", "")
            res["hwnd"] = win.get("hwnd")
            return res
