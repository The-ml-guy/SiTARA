"""Open the desktop orb without opening a browser or console."""
from pathlib import Path
import subprocess
import sys

import httpx
from sitara_orb import BASE_URL, main

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    if BASE_URL == "http://127.0.0.1:8000":
        try:
            httpx.get(BASE_URL + "/voice/status", timeout=2, trust_env=False)
        except httpx.ConnectError:
            (root / "data" / "logs").mkdir(parents=True, exist_ok=True)
            with (root / "data" / "logs" / "orb-backend.log").open("a", encoding="utf-8") as log:
                subprocess.Popen([sys.executable, "main.py"], cwd=root,
                                 stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        except httpx.TimeoutException:
            pass
    main()
