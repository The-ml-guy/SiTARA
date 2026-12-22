import os
from pathlib import Path


def _find_project_root() -> Path:
    """Walks upward from this file to locate the repository root."""
    current = Path(__file__).resolve().parent
    for parent in [current, *current.parents]:
        if (parent / "pyproject.toml").is_file() or (parent / "ui").is_dir():
            return parent
    return Path.cwd().resolve()


PROJECT_ROOT: Path = _find_project_root()
DATA_DIR: Path = PROJECT_ROOT / "data"
MEMORY_DIR: Path = DATA_DIR / "memory"
CONFIG_DIR: Path = DATA_DIR / "config"
DB_DIR: Path = DATA_DIR / "db"
CACHE_DIR: Path = DATA_DIR / "cache"
LOGS_DIR: Path = DATA_DIR / "logs"

MODELS_DIR: Path = PROJECT_ROOT / "models"
AUDIO_MODELS_DIR: Path = MODELS_DIR / "audio"
VISION_MODELS_DIR: Path = MODELS_DIR / "vision"

_CUSTOM_WEB_DIR: Path = PROJECT_ROOT / "ui" / "web"
_FLUTTER_WEB_DIR: Path = PROJECT_ROOT / "ui" / "jarvis_dashboard" / "build" / "web"
UI_WEB_DIR: Path = _CUSTOM_WEB_DIR if _CUSTOM_WEB_DIR.is_dir() else _FLUTTER_WEB_DIR


def ensure_runtime_dirs() -> None:
    """Creates standard runtime data directories if they do not exist."""
    for d in (DATA_DIR, MEMORY_DIR, CONFIG_DIR, DB_DIR, CACHE_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
