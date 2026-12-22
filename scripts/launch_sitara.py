"""Quiet Windows sign-in launcher. Also safe to run while SiTARA is open."""
import ctypes
import os
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from sitara_tray import BASE_URL, find_sitara_processes, show_orb_at_login

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = PROJECT_ROOT / "data" / "logs"


def launch(kind, script):
    if find_sitara_processes(kind):
        return
    exe = Path(sys.executable).with_name("python.exe" if kind == "backend" else "pythonw.exe")
    name = "server" if kind == "backend" else kind
    with (LOGS_DIR / f"sitara_{name}.log").open("a", encoding="utf-8") as log:
        subprocess.Popen(
            [str(exe), str(PROJECT_ROOT / script)], cwd=PROJECT_ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
            env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"},
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        )


def main():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, "Local\\SiTARA.SignIn")
    if handle and ctypes.get_last_error() == 183:
        return
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    url = urlsplit(BASE_URL)
    if url.hostname in ("localhost", "127.0.0.1"):
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(("127.0.0.1", url.port or 8000)):
                launch("backend", "main.py")
    launch("tray", "scripts/sitara_tray.py")
    if show_orb_at_login():
        launch("orb", "scripts/sitara_orb.py")


if __name__ == "__main__":
    main()
