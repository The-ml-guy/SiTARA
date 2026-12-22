"""Open the SiTARA system tray without a console window (auto-starting backend if offline)."""

from pathlib import Path
import subprocess
import sys

import httpx
from sitara_tray import BASE_URL, main

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    if BASE_URL == "http://127.0.0.1:8000":
        try:
            httpx.get(BASE_URL + "/voice/status", timeout=2, trust_env=False)
        except httpx.ConnectError:
            (root / "data" / "logs").mkdir(parents=True, exist_ok=True)
            with (root / "data" / "logs" / "sitara_server.log").open("a", encoding="utf-8") as log:
                subprocess.Popen(
                    [str(Path(sys.executable).with_name("python.exe")), "main.py"],
                    cwd=root,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
        except httpx.TimeoutException:
            pass
    main()
