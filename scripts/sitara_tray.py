"""SiTARA Windows System Tray Controller.

Lives in the Windows notification area to monitor status, trigger voice listening,
toggle wake-word / floating orb, open the dashboard, and start/restart/close SiTARA.
"""

import ctypes
import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Dict, List, Optional
import webbrowser

import httpx
from PIL import Image, ImageDraw
import psutil

if os.name == "nt":
    import win32api
    import win32con
    import win32gui
else:  # pragma: no cover - Windows-only module
    win32api = None
    win32con = None
    win32gui = None

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = PROJECT_ROOT / "data" / "logs"
ICON_CACHE_DIR = PROJECT_ROOT / "data" / "cache" / "tray_icons"
ORB_PREFERENCE = PROJECT_ROOT / "data" / "config" / "show_orb_at_login.txt"
BASE_URL = os.environ.get("SITARA_URL", "http://127.0.0.1:8000").rstrip("/")

logger = logging.getLogger("SiTaraTray")

TRAY_STYLES: Dict[str, Dict[str, str]] = {
    "idle": {"ring": "#7c8cff", "core": "#0f172a", "accent": "#22d3ee", "label": "Online (Idle)"},
    "wake_detected": {"ring": "#00ffaa", "core": "#0b2e26", "accent": "#a7f3d0", "label": "Wake Detected"},
    "listening": {"ring": "#22d3ee", "core": "#082f49", "accent": "#67e8f9", "label": "Listening"},
    "transcribing": {"ring": "#38bdf8", "core": "#0c4a6e", "accent": "#bae6fd", "label": "Transcribing"},
    "thinking": {"ring": "#f59e0b", "core": "#451a03", "accent": "#fde68a", "label": "Thinking / Working"},
    "speaking": {"ring": "#34d399", "core": "#064e3b", "accent": "#a7f3d0", "label": "Speaking"},
    "waiting_reply": {"ring": "#2dd4bf", "core": "#134e4a", "accent": "#99f6e4", "label": "Waiting Reply"},
    "offline": {"ring": "#64748b", "core": "#1e293b", "accent": "#94a3b8", "label": "Backend Offline"},
}

WM_TRAYICON = (win32con.WM_USER + 20) if win32con else 1044
WM_REFRESH_ICON = (win32con.WM_USER + 21) if win32con else 1045

CMD_OPEN_DASHBOARD = 1001
CMD_LISTEN_NOW = 1002
CMD_STOP_ACTIVE = 1003
CMD_TOGGLE_WAKEWORD = 1004
CMD_TOGGLE_ORB = 1005
CMD_PHONE_HEALTH = 1006
CMD_OPEN_LOGS = 1007
CMD_START_RESTART_BACKEND = 1008
CMD_STOP_BACKEND = 1009
CMD_QUIT_ALL = 1010
CMD_EXIT_TRAY = 1011


def _hex_rgba(hex_color: str, alpha: int = 255):
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def build_tray_icon_image(state: str = "idle", size: int = 64) -> Image.Image:
    """Renders an anti-aliased SiTARA tray icon for the given runtime state."""
    style = TRAY_STYLES.get(state, TRAY_STYLES["idle"])
    scale = 4
    n = size * scale
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(n * 0.08)
    ring_w = max(4, int(n * 0.13))
    draw.ellipse((pad, pad, n - pad, n - pad), fill=_hex_rgba(style["core"], 255))
    draw.ellipse(
        (pad, pad, n - pad, n - pad),
        outline=_hex_rgba(style["ring"], 255),
        width=ring_w,
    )

    # Inner minimal 3-bar waveform glyph that stays legible at 16x16
    cx, cy = n // 2, n // 2
    bar_w = max(3, int(n * 0.075))
    gap = int(n * 0.14)
    heights = (0.16, 0.28, 0.16)
    accent = _hex_rgba(style["accent"], 255)
    for idx, frac in enumerate(heights):
        bx = cx + (idx - 1) * gap
        bh = int(n * frac)
        draw.rounded_rectangle(
            (bx - bar_w // 2, cy - bh, bx + bar_w // 2, cy + bh),
            radius=bar_w // 2,
            fill=accent,
        )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def _python_exe(gui: bool = False) -> str:
    cur = Path(sys.executable)
    if gui:
        pyw = cur.with_name("pythonw.exe")
        if pyw.is_file():
            return str(pyw)
    else:
        py = cur.with_name("python.exe")
        if py.is_file():
            return str(py)
    return str(cur)


def show_orb_at_login() -> bool:
    try:
        return ORB_PREFERENCE.read_text(encoding="utf-8").strip() != "off"
    except OSError:
        return True


def find_sitara_processes(kind: str) -> List[psutil.Process]:
    """Only match the corresponding scripts from this copy of SiTARA."""
    matches: List[psutil.Process] = []
    targets = {
        "backend": ("main.py",),
        "orb": ("scripts/sitara_orb.py", "scripts/start_orb.pyw"),
        "tray": ("scripts/sitara_tray.py", "scripts/start_tray.pyw"),
    }[kind]
    scripts = {PROJECT_ROOT / name for name in targets}
    current_pid = os.getpid()

    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            pid = proc.info["pid"]
            if pid == current_pid:
                continue
            name = (proc.info.get("name") or "").lower()
            if "python" not in name:
                continue
            cmdline = proc.info.get("cmdline") or []
            if len(cmdline) < 2 or cmdline[1].startswith("-"):
                continue
            script = Path(cmdline[1])
            if not script.is_absolute():
                script = Path(proc.cwd()) / script
            if script.resolve() in scripts:
                matches.append(proc)
        except (psutil.Error, OSError, ValueError):
            continue

    return matches


class SitaraTrayApp:
    """Native Win32 notification-area controller for SiTARA."""

    def __init__(self, base_url: str = BASE_URL) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=2.5, trust_env=False)
        self._stop_event = threading.Event()
        self._icons: Dict[str, int] = {}
        self.hwnd: Optional[int] = None
        self._taskbar_created_msg: int = 0

        self.online: bool = False
        self.voice_state: str = "offline"
        self.wake_word_listening: bool = False
        self.active_goal: Optional[str] = None
        self.model_name: str = ""
        self._last_visual_key = None

    def fetch_status(self) -> None:
        """Polls backend telemetry and updates cached tray state."""
        try:
            resp = self._client.get(f"{self.base_url}/status")
            if resp.status_code == 200:
                data = resp.json()
                voice = data.get("voice") or {}
                self.online = True
                self.active_goal = data.get("active_goal")
                self.wake_word_listening = bool(voice.get("wake_word_listening", False))
                raw_state = str(voice.get("state") or "idle").lower()
                if self.active_goal and raw_state == "idle":
                    raw_state = "thinking"
                self.voice_state = raw_state if raw_state in TRAY_STYLES else "idle"
                llm = data.get("llm") or {}
                self.model_name = str(llm.get("model") or "")
                return
        except Exception:
            pass

        self.online = False
        self.voice_state = "offline"
        self.wake_word_listening = False
        self.active_goal = None

    def build_tooltip(self) -> str:
        style = TRAY_STYLES.get(self.voice_state, TRAY_STYLES["idle"])
        if not self.online:
            return "SiTARA — Offline (click to start or manage)"
        parts = [f"SiTARA — {style['label']}"]
        if self.active_goal:
            parts.append(f"Task: {self.active_goal[:40]}")
        elif self.model_name:
            parts.append(self.model_name[:35])
        return " | ".join(parts)[:127]

    def _get_hicon(self, state: str) -> int:
        if state in self._icons:
            return self._icons[state]
        ICON_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        ico_path = ICON_CACHE_DIR / f"tray_{state}.ico"
        img = build_tray_icon_image(state=state, size=64)
        img.save(str(ico_path), format="ICO", sizes=[(32, 32), (16, 16)])
        hicon = win32gui.LoadImage(
            0,
            str(ico_path),
            win32con.IMAGE_ICON,
            0,
            0,
            win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE,
        )
        self._icons[state] = hicon
        return hicon

    def _wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == self._taskbar_created_msg and self._taskbar_created_msg:
            self._add_tray_icon()
            return 0
        if msg == WM_TRAYICON:
            return self._on_tray_notify(hwnd, msg, wparam, lparam)
        if msg == WM_REFRESH_ICON:
            return self._on_refresh_icon(hwnd, msg, wparam, lparam)
        if msg == win32con.WM_COMMAND:
            return self._on_command(hwnd, msg, wparam, lparam)
        if msg == win32con.WM_CLOSE:
            win32gui.DestroyWindow(hwnd)
            return 0
        if msg == win32con.WM_DESTROY:
            return self._on_destroy(hwnd, msg, wparam, lparam)
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _create_window(self) -> None:
        self._taskbar_created_msg = win32gui.RegisterWindowMessage("TaskbarCreated")
        wc = win32gui.WNDCLASS()
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpszClassName = "SiTARASystemTrayWindow"
        wc.lpfnWndProc = self._wndproc
        try:
            class_atom = win32gui.RegisterClass(wc)
        except Exception:
            class_atom = wc.lpszClassName

        self.hwnd = win32gui.CreateWindow(
            class_atom,
            "SiTARA Tray",
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            wc.hInstance,
            None,
        )
        self._add_tray_icon()

    def _add_tray_icon(self) -> None:
        if not self.hwnd:
            return
        nid = (
            self.hwnd,
            0,
            win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
            WM_TRAYICON,
            self._get_hicon(self.voice_state),
            self.build_tooltip(),
        )
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)
        except Exception as exc:
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)
            except Exception:
                logger.warning(f"Shell_NotifyIcon deferred (waiting for Explorer tray): {exc}")

    def _update_tray_icon(self) -> None:
        if not self.hwnd:
            return
        key = (self.voice_state, self.build_tooltip())
        if key == self._last_visual_key:
            return
        self._last_visual_key = key
        nid = (
            self.hwnd,
            0,
            win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
            WM_TRAYICON,
            self._get_hicon(self.voice_state),
            key[1],
        )
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)
        except Exception:
            self._add_tray_icon()

    def _remove_tray_icon(self) -> None:
        if self.hwnd:
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, 0))
            except Exception:
                pass
        for hicon in list(self._icons.values()):
            try:
                win32gui.DestroyIcon(hicon)
            except Exception:
                pass
        self._icons.clear()

    def _on_refresh_icon(self, _hwnd, _msg, _wparam, _lparam) -> int:
        self._update_tray_icon()
        return 0

    def _on_tray_notify(self, hwnd, _msg, _wparam, lparam) -> int:
        if lparam == win32con.WM_LBUTTONDBLCLK:
            self._dispatch_action(CMD_OPEN_DASHBOARD)
        elif lparam in (win32con.WM_RBUTTONUP, win32con.WM_LBUTTONUP):
            self._show_context_menu(hwnd)
        return 0

    def _show_context_menu(self, hwnd: int) -> None:
        menu = win32gui.CreatePopupMenu()
        style = TRAY_STYLES.get(self.voice_state, TRAY_STYLES["idle"])
        status_text = f"SiTARA: {style['label']}" if self.online else "SiTARA: Offline"
        win32gui.AppendMenu(menu, win32con.MF_STRING | win32con.MF_GRAYED, 0, status_text)
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")

        if self.online:
            win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_OPEN_DASHBOARD, "Open Dashboard")
            win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_LISTEN_NOW, "Listen Now (Voice)")
            win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_STOP_ACTIVE, "Stop Active Task / Audio")
            ww_label = "Disable Wake Word ('Hey Tara')" if self.wake_word_listening else "Enable Wake Word ('Hey Tara')"
            win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_TOGGLE_WAKEWORD, ww_label)
        else:
            win32gui.AppendMenu(menu, win32con.MF_STRING | win32con.MF_GRAYED, CMD_OPEN_DASHBOARD, "Open Dashboard (Offline)")

        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        orb_running = bool(find_sitara_processes("orb"))
        orb_label = "Hide Floating Orb" if orb_running else "Show Floating Orb"
        win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_TOGGLE_ORB, orb_label)
        if self.online:
            win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_PHONE_HEALTH, "Phone Diagnostics")
        win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_OPEN_LOGS, "Open Logs Folder")

        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        backend_label = "Restart Backend" if self.online else "Start Backend"
        win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_START_RESTART_BACKEND, backend_label)
        if self.online or find_sitara_processes("backend"):
            win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_STOP_BACKEND, "Stop Backend")
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_QUIT_ALL, "Quit SiTARA Completely")
        win32gui.AppendMenu(menu, win32con.MF_STRING, CMD_EXIT_TRAY, "Exit Tray Only")

        pos = win32gui.GetCursorPos()
        win32gui.SetForegroundWindow(hwnd)
        win32gui.TrackPopupMenu(
            menu,
            win32con.TPM_LEFTALIGN | win32con.TPM_BOTTOMALIGN | win32con.TPM_RIGHTBUTTON,
            pos[0],
            pos[1],
            0,
            hwnd,
            None,
        )
        win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
        win32gui.DestroyMenu(menu)

    def _on_command(self, _hwnd, _msg, wparam, _lparam) -> int:
        cmd_id = win32api.LOWORD(wparam)
        self._dispatch_action(cmd_id)
        return 0

    def _on_destroy(self, _hwnd, _msg, _wparam, _lparam) -> int:
        self._stop_event.set()
        self._remove_tray_icon()
        win32gui.PostQuitMessage(0)
        return 0

    def _dispatch_action(self, cmd_id: int) -> None:
        if cmd_id == CMD_EXIT_TRAY:
            self.exit_tray()
            return
        threading.Thread(target=self.execute_command, args=(cmd_id,), daemon=True).start()

    def execute_command(self, cmd_id: int) -> None:
        """Executes a tray menu command without blocking the Win32 message loop."""
        try:
            if cmd_id == CMD_OPEN_DASHBOARD:
                webbrowser.open(self.base_url)
            elif cmd_id == CMD_PHONE_HEALTH:
                webbrowser.open(f"{self.base_url}/api/phone/health")
            elif cmd_id == CMD_OPEN_LOGS:
                LOGS_DIR.mkdir(parents=True, exist_ok=True)
                os.startfile(str(LOGS_DIR))
            elif cmd_id == CMD_LISTEN_NOW:
                self._client.post(f"{self.base_url}/voice/trigger")
            elif cmd_id == CMD_STOP_ACTIVE:
                self._client.post(f"{self.base_url}/stop")
            elif cmd_id == CMD_TOGGLE_WAKEWORD:
                endpoint = "/voice/stop" if self.wake_word_listening else "/voice/start"
                self._client.post(f"{self.base_url}{endpoint}")
            elif cmd_id == CMD_TOGGLE_ORB:
                visible = self.toggle_orb()
                ORB_PREFERENCE.parent.mkdir(parents=True, exist_ok=True)
                ORB_PREFERENCE.write_text("on" if visible else "off", encoding="utf-8")
            elif cmd_id == CMD_START_RESTART_BACKEND:
                self.restart_backend()
            elif cmd_id == CMD_STOP_BACKEND:
                self.stop_backend()
            elif cmd_id == CMD_QUIT_ALL:
                self.quit_all()
        except Exception as exc:
            logger.debug(f"Tray command {cmd_id} error: {exc}")
        finally:
            if not self._stop_event.is_set():
                self.fetch_status()
                if self.hwnd and win32gui:
                    try:
                        win32gui.PostMessage(self.hwnd, WM_REFRESH_ICON, 0, 0)
                    except Exception:
                        pass

    def start_backend(self) -> None:
        """Starts main.py silently in the background."""
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        log_path = LOGS_DIR / "sitara_server.log"
        with log_path.open("a", encoding="utf-8") as log_file:
            subprocess.Popen(
                [_python_exe(gui=False), "main.py"],
                cwd=str(PROJECT_ROOT),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=flags,
                env=env,
                close_fds=True,
            )

    def stop_backend(self) -> None:
        """Gracefully requests backend shutdown, falling back to process termination if needed."""
        try:
            resp = self._client.post(
                f"{self.base_url}/api/settings/shutdown",
                headers={"X-SiTARA-Desktop": "1"},
                timeout=2.0,
            )
            if resp.status_code == 200:
                for _ in range(25):
                    if not find_sitara_processes("backend"):
                        return
                    time.sleep(0.15)
        except Exception:
            pass

        for proc in find_sitara_processes("backend"):
            try:
                proc.terminate()
            except Exception:
                pass
        for proc in find_sitara_processes("backend"):
            try:
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def restart_backend(self) -> None:
        orbs = find_sitara_processes("orb")
        if self.online or find_sitara_processes("backend"):
            self.stop_backend()
            time.sleep(0.4)
        self.start_backend()
        if orbs:
            # Wait for the previous process to release the floating orb mutex.
            for proc in orbs:
                try:
                    proc.terminate()
                    proc.wait(timeout=3)
                except psutil.Error:
                    pass
            if not find_sitara_processes("orb"):
                self.start_orb()
        for _ in range(20):
            self.fetch_status()
            if self.online:
                break
            time.sleep(0.25)

    def toggle_orb(self) -> bool:
        running = find_sitara_processes("orb")
        if running:
            for proc in running:
                try:
                    proc.terminate()
                except Exception:
                    pass
            return False
        self.start_orb()
        return True

    def start_orb(self) -> None:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(
            [_python_exe(gui=True), "scripts/sitara_orb.py"],
            cwd=str(PROJECT_ROOT),
            creationflags=flags,
            close_fds=True,
        )

    def stop_orb(self) -> None:
        for proc in find_sitara_processes("orb"):
            try:
                proc.terminate()
            except Exception:
                pass

    def quit_all(self) -> None:
        self.stop_orb()
        self.stop_backend()
        self.exit_tray()

    def exit_tray(self) -> None:
        self._stop_event.set()
        try:
            self._client.close()
        except Exception:
            pass
        if self.hwnd and win32gui:
            try:
                win32gui.PostMessage(self.hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            self.fetch_status()
            if self.hwnd and win32gui:
                try:
                    win32gui.PostMessage(self.hwnd, WM_REFRESH_ICON, 0, 0)
                except Exception:
                    pass
            self._stop_event.wait(1.0 if self.voice_state != "idle" else 2.0)

    def run(self) -> None:
        if os.name != "nt" or not win32gui:
            raise RuntimeError("SitaraTrayApp requires Windows and pywin32.")
        self.fetch_status()
        self._create_window()
        threading.Thread(target=self._poll_loop, daemon=True, name="SiTaraTrayPoll").start()
        win32gui.PumpMessages()


def main() -> None:
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel.CreateMutexW(None, False, "Local\\SiTARA.SystemTray")
        if handle and ctypes.get_last_error() == 183:
            return
    SitaraTrayApp().run()


if __name__ == "__main__":
    main()
