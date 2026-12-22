import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent

# Load .env file if present (without overriding explicit environment variables)
_env_file = ROOT_DIR / ".env"
if _env_file.is_file():
    for _raw in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _raw.strip()
        if not _line or _line.startswith("#") or "=" not in _line:
            continue
        _k, _v = _line.split("=", 1)
        os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

# Ensure src/ is importable even if package is not installed in editable mode
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sitara.app import app  # noqa: E402, F401

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("SITARA_PORT", "8000"))
    uvicorn.run(app, host="127.0.0.1", port=port, proxy_headers=False)
