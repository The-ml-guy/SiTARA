"""Native Windows UI Automation (UIA) inspection and control engine (Microsoft UFO pattern)."""

import ctypes
import logging
import os
import threading
import time
from collections import deque
from typing import Any, Dict, List, Optional, Tuple, Union

import psutil

from sitara.core.paths import CACHE_DIR

logger = logging.getLogger("WindowsUIA")

_CONTROL_TYPE_NAMES: Dict[int, str] = {
    50000: "Button",
    50001: "Calendar",
    50002: "CheckBox",
    50003: "ComboBox",
    50004: "Edit",
    50005: "Hyperlink",
    50006: "Image",
    50007: "ListItem",
    50008: "List",
    50009: "Menu",
    50010: "MenuBar",
    50011: "MenuItem",
    50012: "ProgressBar",
    50013: "RadioButton",
    50014: "ScrollBar",
    50015: "Slider",
    50016: "Spinner",
    50017: "StatusBar",
    50018: "Tab",
    50019: "TabItem",
    50020: "Text",
    50021: "ToolBar",
    50022: "ToolTip",
    50023: "Tree",
    50024: "TreeItem",
    50025: "Custom",
    50026: "Group",
    50027: "Thumb",
    50028: "DataGrid",
    50029: "DataItem",
    50030: "Document",
    50031: "SplitButton",
    50032: "Window",
    50033: "Pane",
    50034: "Header",
    50035: "HeaderItem",
    50036: "Table",
    50037: "TitleBar",
    50038: "Separator",
    50039: "SemanticZoom",
    50040: "AppBar",
}

_INTERACTIVE_TYPES = frozenset({
    "Button",
    "CheckBox",
    "ComboBox",
    "Document",
    "Edit",
    "Hyperlink",
    "ListItem",
    "MenuItem",
    "RadioButton",
    "Slider",
    "Spinner",
    "SplitButton",
    "TabItem",
    "TreeItem",
})

_CLSID_CUIAUTOMATION = "{ff48dba4-60ef-4201-aa87-54103eef594e}"


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class WindowsUIA:
    """In-process Windows UIA driver with Win32 window management and semantic control patterns."""

    _tls = threading.local()
    _mod_lock = threading.Lock()
    _uia_mod = None
    _last_snapshot: Dict[int, Dict[str, Any]] = {}

    @classmethod
    def is_supported(cls) -> bool:
        return os.name == "nt"

    @classmethod
    def is_foreground(cls, hwnd: int) -> bool:
        return cls.is_supported() and int(ctypes.windll.user32.GetForegroundWindow() or 0) == hwnd

    @classmethod
    def _ensure_com_and_uia(cls) -> Tuple[Any, Any]:
        if os.name != "nt":
            raise RuntimeError("WindowsUIA is only available on Windows.")

        import comtypes
        import comtypes.client

        if not getattr(cls._tls, "com_initialized", False):
            try:
                comtypes.CoInitializeEx(0)  # COINIT_MULTITHREADED
            except OSError:
                # Thread already initialized COM (e.g. STA on test/main thread); proceed cleanly.
                pass
            cls._tls.com_initialized = True

        with cls._mod_lock:
            if cls._uia_mod is None:
                gen_dir = CACHE_DIR / "comtypes_gen"
                gen_dir.mkdir(parents=True, exist_ok=True)
                comtypes.client.gen_dir = str(gen_dir)
                cls._uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")

        uia = getattr(cls._tls, "uia", None)
        if uia is None:
            uia = comtypes.client.CreateObject(_CLSID_CUIAUTOMATION, interface=cls._uia_mod.IUIAutomation)
            cls._tls.uia = uia
        return uia, cls._uia_mod

    @staticmethod
    def _window_rect(hwnd: int) -> Dict[str, int]:
        user32 = ctypes.windll.user32
        rect = _RECT()
        if user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect)):
            return {
                "x": int(rect.left),
                "y": int(rect.top),
                "w": max(0, int(rect.right - rect.left)),
                "h": max(0, int(rect.bottom - rect.top)),
            }
        return {"x": 0, "y": 0, "w": 0, "h": 0}

    @staticmethod
    def _window_title(hwnd: int) -> str:
        user32 = ctypes.windll.user32
        length = user32.GetWindowTextLengthW(ctypes.c_void_p(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(ctypes.c_void_p(hwnd), buf, length + 1)
        return buf.value

    @staticmethod
    def _window_process(hwnd: int) -> Tuple[int, str]:
        user32 = ctypes.windll.user32
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        pid_val = int(pid.value)
        proc_name = ""
        if pid_val:
            try:
                proc_name = psutil.Process(pid_val).name()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                proc_name = ""
        return pid_val, proc_name

    @classmethod
    def list_windows(cls, include_empty: bool = False) -> Dict[str, Any]:
        """Enumerates visible top-level Windows desktop windows."""
        if not cls.is_supported():
            return {"status": "error", "message": "WindowsUIA requires Windows.", "windows": []}

        user32 = ctypes.windll.user32
        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        windows: List[Dict[str, Any]] = []
        enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def _callback(hwnd_ptr, _lparam):
            hwnd = int(hwnd_ptr)
            if not user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
                return True
            title = cls._window_title(hwnd)
            if not include_empty and not title.strip():
                return True
            rect = cls._window_rect(hwnd)
            if not include_empty and (rect["w"] <= 0 or rect["h"] <= 0):
                return True
            pid, proc_name = cls._window_process(hwnd)
            windows.append({
                "hwnd": hwnd,
                "title": title,
                "process_name": proc_name,
                "pid": pid,
                "rect": rect,
                "is_active": hwnd == fg_hwnd,
            })
            return True

        user32.EnumWindows(enum_proc(_callback), 0)
        return {"status": "success", "count": len(windows), "windows": windows}

    @classmethod
    def _resolve_window(cls, target: Optional[Union[int, str]] = None) -> Optional[Dict[str, Any]]:
        if not cls.is_supported():
            return None
        user32 = ctypes.windll.user32

        if target is None or str(target).strip() == "":
            fg = int(user32.GetForegroundWindow() or 0)
            if not fg:
                return None
            pid, proc_name = cls._window_process(fg)
            return {
                "hwnd": fg,
                "title": cls._window_title(fg),
                "process_name": proc_name,
                "pid": pid,
                "rect": cls._window_rect(fg),
                "is_active": True,
            }

        target_str = str(target).strip()
        if target_str.isdigit():
            hwnd = int(target_str)
            if user32.IsWindow(ctypes.c_void_p(hwnd)):
                pid, proc_name = cls._window_process(hwnd)
                return {
                    "hwnd": hwnd,
                    "title": cls._window_title(hwnd),
                    "process_name": proc_name,
                    "pid": pid,
                    "rect": cls._window_rect(hwnd),
                    "is_active": hwnd == int(user32.GetForegroundWindow() or 0),
                }

        needle = target_str.lower()
        listed = cls.list_windows(include_empty=False).get("windows", [])
        # Prefer exact title/process match, then active window, then substring match
        exact = [
            w for w in listed
            if w["title"].lower() == needle or w["process_name"].lower().removesuffix(".exe") == needle.removesuffix(".exe")
        ]
        if exact:
            return exact[0]
        partial = [
            w for w in listed
            if needle in w["title"].lower() or needle in w["process_name"].lower()
        ]
        if partial:
            return sorted(partial, key=lambda w: (not w["is_active"], len(w["title"])))[0]
        return None

    @classmethod
    def focus_window(cls, target: Union[int, str]) -> Dict[str, Any]:
        """Brings a matching window to the foreground (restoring if minimized)."""
        if not cls.is_supported():
            return {"status": "error", "message": "WindowsUIA requires Windows."}
        win = cls._resolve_window(target)
        if not win:
            return {"status": "failed", "message": f"No visible window matching '{target}'."}

        user32 = ctypes.windll.user32
        hwnd = ctypes.c_void_p(win["hwnd"])
        sw_restore = 9
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, sw_restore)

        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        attached = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
            user32.BringWindowToTop(hwnd)
            ok = bool(user32.SetForegroundWindow(hwnd))
        finally:
            if attached:
                user32.AttachThreadInput(fg_tid, cur_tid, False)

        focused = ok or cls.is_foreground(win["hwnd"])
        return {
            "status": "success" if focused else "failed",
            "message": (f"Focused window '{win['title']}' ({win['process_name']})"
                        if focused else f"Could not focus '{win['title']}'."),
            "window": win,
        }

    @staticmethod
    def _get_pattern(elem: Any, pattern_id: int, interface: Any) -> Optional[Any]:
        try:
            raw = elem.GetCurrentPattern(pattern_id)
            if not raw:
                return None
            return raw.QueryInterface(interface)
        except Exception:
            return None

    @classmethod
    def _read_element_info(cls, elem: Any, mod: Any) -> Optional[Dict[str, Any]]:
        try:
            if elem.CurrentIsOffscreen:
                return None
            ctype_id = int(elem.CurrentControlType)
            ctype = _CONTROL_TYPE_NAMES.get(ctype_id, f"Control({ctype_id})")
            name = (elem.CurrentName or "").strip()
            auto_id = (elem.CurrentAutomationId or "").strip()
            rect_obj = elem.CurrentBoundingRectangle
            x = int(rect_obj.left)
            y = int(rect_obj.top)
            w = max(0, int(rect_obj.right - rect_obj.left))
            h = max(0, int(rect_obj.bottom - rect_obj.top))
            enabled = bool(elem.CurrentIsEnabled)
        except Exception:
            return None

        if w <= 0 or h <= 0:
            return None

        patterns: List[str] = []
        value_text: Optional[str] = None
        is_password = False
        try:
            is_password = bool(elem.CurrentIsPassword)
        except Exception:
            pass

        if cls._get_pattern(elem, mod.UIA_InvokePatternId, mod.IUIAutomationInvokePattern) is not None:
            patterns.append("invoke")
        val_pat = cls._get_pattern(elem, mod.UIA_ValuePatternId, mod.IUIAutomationValuePattern)
        if val_pat is not None:
            patterns.append("value")
            if is_password:
                value_text = "***"
            else:
                try:
                    raw_val = val_pat.CurrentValue
                    if raw_val:
                        value_text = str(raw_val)[:160]
                except Exception:
                    pass
        if cls._get_pattern(elem, mod.UIA_TogglePatternId, mod.IUIAutomationTogglePattern) is not None:
            patterns.append("toggle")
        if cls._get_pattern(elem, mod.UIA_SelectionItemPatternId, mod.IUIAutomationSelectionItemPattern) is not None:
            patterns.append("select")
        if cls._get_pattern(elem, mod.UIA_ExpandCollapsePatternId, mod.IUIAutomationExpandCollapsePattern) is not None:
            patterns.append("expand")

        if not name and not auto_id and not patterns and ctype in {"Pane", "Group", "Custom", "Window"}:
            return None

        info: Dict[str, Any] = {
            "control_type": ctype,
            "name": name[:160],
            "automation_id": auto_id[:120],
            "enabled": enabled,
            "rect": {"x": x, "y": y, "w": w, "h": h, "cx": x + w // 2, "cy": y + h // 2},
            "patterns": patterns,
        }
        if value_text is not None:
            info["value"] = value_text
        return info

    @classmethod
    def _walk_controls(
        cls,
        hwnd: int,
        max_elements: int = 80,
        max_depth: int = 8,
    ) -> Tuple[List[Dict[str, Any]], List[Tuple[Dict[str, Any], Any]]]:
        uia, mod = cls._ensure_com_and_uia()
        root_elem = uia.ElementFromHandle(ctypes.c_void_p(hwnd))
        if not root_elem:
            return [], []

        walker = uia.ControlViewWalker
        queue: deque = deque([(root_elem, 0)])
        elements: List[Dict[str, Any]] = []
        raw_pairs: List[Tuple[Dict[str, Any], Any]] = []
        visited = 0
        visit_cap = max(max_elements * 6, 400)

        while queue and len(elements) < max_elements and visited < visit_cap:
            node, depth = queue.popleft()
            visited += 1
            if depth > 0:
                info = cls._read_element_info(node, mod)
                if info is not None:
                    info["index"] = len(elements) + 1
                    elements.append(info)
                    raw_pairs.append((info, node))

            if depth >= max_depth:
                continue
            try:
                child = walker.GetFirstChildElement(node)
                while child and visited + len(queue) < visit_cap:
                    queue.append((child, depth + 1))
                    child = walker.GetNextSiblingElement(child)
            except Exception:
                continue

        return elements, raw_pairs

    @classmethod
    def inspect_window(
        cls,
        target: Optional[Union[int, str]] = None,
        max_elements: int = 80,
        max_depth: int = 8,
    ) -> Dict[str, Any]:
        """Inspects a window's Windows UIA control tree and returns semantic elements."""
        if not cls.is_supported():
            return {"status": "error", "message": "WindowsUIA requires Windows.", "elements": []}

        t0 = time.perf_counter()
        win = cls._resolve_window(target)
        if not win:
            return {"status": "failed", "message": f"No visible window found for '{target or 'foreground'}'.", "elements": []}

        try:
            elements, _ = cls._walk_controls(win["hwnd"], max_elements=max_elements, max_depth=max_depth)
        except Exception as exc:
            return {
                "status": "error",
                "message": f"UIA inspection failed for '{win['title']}': {exc}",
                "window": win,
                "elements": [],
            }

        cls._last_snapshot[win["hwnd"]] = {e["index"]: e for e in elements}
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "status": "success",
            "window": win,
            "element_count": len(elements),
            "elements": elements,
            "elapsed_ms": elapsed_ms,
        }

    @classmethod
    def get_ui_snapshot(
        cls,
        window: Optional[Union[int, str]] = None,
        max_elements: int = 60,
    ) -> Dict[str, Any]:
        """Fast UI state snapshot for Observe-Act loops and local OS verification."""
        res = cls.inspect_window(target=window, max_elements=max_elements, max_depth=8)
        if res.get("status") != "success":
            return res
        win = res["window"]
        return {
            "status": "success",
            "hwnd": win["hwnd"],
            "active_window": win["title"],
            "process_name": win["process_name"],
            "rect": win["rect"],
            "element_count": res["element_count"],
            "elements": res["elements"],
            "elapsed_ms": res["elapsed_ms"],
        }

    @classmethod
    def _match_control(
        cls,
        target: Union[int, str],
        raw_pairs: List[Tuple[Dict[str, Any], Any]],
        hwnd: int,
    ) -> Optional[Tuple[Dict[str, Any], Any]]:
        target_str = str(target).strip()
        if not target_str:
            return None

        # Match "#12" or integer index directly against current inspection or cached rect
        idx_str = target_str[1:] if target_str.startswith("#") else target_str
        if idx_str.isdigit():
            idx = int(idx_str)
            for info, node in raw_pairs:
                if info["index"] == idx:
                    return info, node
            cached = cls._last_snapshot.get(hwnd, {}).get(idx)
            if cached:
                # Re-match by automation_id/name/rect in fresh tree
                for info, node in raw_pairs:
                    if (
                        (cached["automation_id"] and info["automation_id"] == cached["automation_id"])
                        or (cached["name"] and info["name"] == cached["name"] and info["control_type"] == cached["control_type"])
                    ):
                        return info, node

        needle = target_str.lower()
        scored: List[Tuple[int, Dict[str, Any], Any]] = []
        for info, node in raw_pairs:
            name_l = info["name"].lower()
            aid_l = info["automation_id"].lower()
            interactive_bonus = 10 if info["control_type"] in _INTERACTIVE_TYPES or info["patterns"] else 0
            enabled_bonus = 5 if info["enabled"] else -20
            score = 0
            if aid_l and aid_l == needle:
                score = 100
            elif name_l and name_l == needle:
                score = 90
            elif aid_l and needle in aid_l:
                score = 70
            elif name_l and needle in name_l:
                score = 60
            if score > 0:
                scored.append((score + interactive_bonus + enabled_bonus, info, node))

        if not scored:
            return None
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[0][1], scored[0][2]

    @staticmethod
    def _safety_check() -> Optional[Dict[str, Any]]:
        try:
            from sitara.core.safety_guard import SafetyGuard
            return SafetyGuard.get_instance().check_safe_to_act()
        except Exception:
            return None

    @classmethod
    def invoke_control(
        cls,
        target: Union[int, str],
        window: Optional[Union[int, str]] = None,
    ) -> Dict[str, Any]:
        """Clicks/invokes a Windows UI control via UIA pattern first, falling back to fast rect click."""
        if not cls.is_supported():
            return {"status": "error", "message": "WindowsUIA requires Windows."}
        unsafe = cls._safety_check()
        if unsafe:
            return unsafe

        if window:
            focus_res = cls.focus_window(window)
            if focus_res.get("status") != "success":
                return focus_res

        win = cls._resolve_window(window)
        if not win:
            return {"status": "failed", "message": "No target window available."}

        _, mod = cls._ensure_com_and_uia()
        _, raw_pairs = cls._walk_controls(win["hwnd"], max_elements=120, max_depth=9)
        matched = cls._match_control(target, raw_pairs, win["hwnd"])
        if not matched:
            return {
                "status": "failed",
                "message": f"Control '{target}' not found in window '{win['title']}'.",
                "window": win["title"],
            }

        info, node = matched
        unsafe = cls._safety_check()
        if unsafe:
            return unsafe
        if not info.get("enabled", True):
            return {"status": "failed", "message": f"Control '{info['name'] or target}' is disabled."}

        method = ""
        try:
            inv = cls._get_pattern(node, mod.UIA_InvokePatternId, mod.IUIAutomationInvokePattern)
            if inv is not None:
                inv.Invoke()
                method = "uia_invoke"
            else:
                tog = cls._get_pattern(node, mod.UIA_TogglePatternId, mod.IUIAutomationTogglePattern)
                if tog is not None:
                    tog.Toggle()
                    method = "uia_toggle"
                else:
                    sel = cls._get_pattern(node, mod.UIA_SelectionItemPatternId, mod.IUIAutomationSelectionItemPattern)
                    if sel is not None:
                        sel.Select()
                        method = "uia_select"
                    else:
                        exp = cls._get_pattern(node, mod.UIA_ExpandCollapsePatternId, mod.IUIAutomationExpandCollapsePattern)
                        if exp is not None:
                            exp.Expand()
                            method = "uia_expand"
        except Exception as exc:
            logger.debug(f"UIA pattern invoke fallback to click ({exc})")
            method = ""

        if not method:
            from sitara.tools.input_control import InputControl
            try:
                node.SetFocus()
            except Exception:
                pass
            rect = info["rect"]
            click_res = InputControl.click_mouse(rect["cx"], rect["cy"], duration=0.0)
            if click_res.get("status") not in {"success", "mock"}:
                return click_res
            method = "uia_click_rect"

        return {
            "status": "success",
            "method": method,
            "control": info,
            "window": win["title"],
            "message": f"Invoked {info['control_type']} '{info['name'] or info['automation_id'] or target}' via {method}.",
        }

    @classmethod
    def set_control_text(
        cls,
        target: Union[int, str],
        text: str,
        window: Optional[Union[int, str]] = None,
        press_enter: bool = False,
    ) -> Dict[str, Any]:
        """Sets text on a UI control using UIA ValuePattern first, with fast focus+typing fallback."""
        if not cls.is_supported():
            return {"status": "error", "message": "WindowsUIA requires Windows."}
        unsafe = cls._safety_check()
        if unsafe:
            return unsafe

        if window:
            focus_res = cls.focus_window(window)
            if focus_res.get("status") != "success":
                return focus_res

        win = cls._resolve_window(window)
        if not win:
            return {"status": "failed", "message": "No target window available."}

        _, mod = cls._ensure_com_and_uia()
        _, raw_pairs = cls._walk_controls(win["hwnd"], max_elements=120, max_depth=9)
        matched = cls._match_control(target, raw_pairs, win["hwnd"])
        if not matched:
            return {
                "status": "failed",
                "message": f"Input control '{target}' not found in window '{win['title']}'.",
                "window": win["title"],
            }

        info, node = matched
        unsafe = cls._safety_check()
        if unsafe:
            return unsafe
        method = ""
        val_pat = cls._get_pattern(node, mod.UIA_ValuePatternId, mod.IUIAutomationValuePattern)
        if val_pat is not None:
            try:
                if not bool(val_pat.CurrentIsReadOnly):
                    val_pat.SetValue(str(text))
                    method = "uia_value"
                    if press_enter:
                        try:
                            node.SetFocus()
                        except Exception:
                            pass
                        from sitara.tools.input_control import InputControl
                        InputControl.key_press("enter")
            except Exception as exc:
                logger.debug(f"ValuePattern SetValue fallback ({exc})")
                method = ""

        if not method:
            from sitara.tools.input_control import InputControl
            try:
                node.SetFocus()
            except Exception:
                pass
            rect = info["rect"]
            InputControl.click_mouse(rect["cx"], rect["cy"], duration=0.0)
            type_res = InputControl.type_text(str(text), press_enter=press_enter)
            if type_res.get("status") not in {"success", "mock"}:
                return type_res
            method = "uia_focus_type"

        return {
            "status": "success",
            "method": method,
            "control": info,
            "window": win["title"],
            "message": f"Entered text into {info['control_type']} '{info['name'] or info['automation_id'] or target}' via {method}.",
        }
