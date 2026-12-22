import os

os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

# Pre-import openwakeword to initialize scipy/sklearn/onnxruntime cleanly before other C-extensions
try:
    import openwakeword.model  # noqa: F401
except Exception:
    pass

import asyncio
from contextlib import asynccontextmanager
import logging
from logging.handlers import RotatingFileHandler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from sitara.api import api_router
from sitara.api import phone
from sitara.core.paths import LOGS_DIR, UI_WEB_DIR
from sitara.core.runtime import SiTaraRuntime
from sitara.core.settings_manager import SettingsManager
from sitara.core.ws_bus import WebSocketBus
from sitara.skills.registry import SkillRegistry


def _configure_logging() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = str(LOGS_DIR / "sitara_server.log")
    root = logging.getLogger()
    if not any(isinstance(h, RotatingFileHandler) and getattr(h, "baseFilename", "") == log_path for h in root.handlers):
        file_handler = RotatingFileHandler(log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        root.addHandler(file_handler)
    root.setLevel(logging.INFO)


logging.basicConfig(level=logging.INFO)
_configure_logging()
logger = logging.getLogger("SiTaraServer")


class BearerAuthMiddleware(BaseHTTPMiddleware):
    """Protects remote API endpoints with SITARA_API_TOKEN while keeping local loopback UI seamless."""

    async def dispatch(self, request: Request, call_next):
        if request.client and request.client.host in {"127.0.0.1", "::1"}:
            origin = request.headers.get("origin")
            if (request.url.hostname not in {"localhost", "127.0.0.1", "::1"}
                    or (origin and origin != str(request.base_url).rstrip("/"))):
                return JSONResponse({"detail": "Use the local dashboard"}, status_code=403)
        elif os.getenv("SITARA_TAILSCALE_IP"):
            return JSONResponse({"detail": "Use the private phone connection"}, status_code=403)
        token = (
            os.environ.get("SITARA_API_TOKEN")
            or SettingsManager.get_instance().settings.get("api_token", "")
        ).strip()
        if not token:
            return await call_next(request)

        # Allow local desktop loopback and preflight OPTIONS
        client_host = request.client.host if request.client else ""
        if request.method == "OPTIONS" or client_host in {"127.0.0.1", "::1"}:
            return await call_next(request)

        # Allow static web shell assets
        path = request.url.path
        if path == "/" or path.endswith((".html", ".js", ".css", ".png", ".ico", ".json")):
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        if auth_header != f"Bearer {token}":
            return JSONResponse({"detail": "Unauthorized: invalid or missing Bearer token"}, status_code=401)
        return await call_next(request)


class NoCacheMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if request.url.path.endswith((".html", ".js", ".css")) or request.url.path == "/":
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initializes and cleanly shuts down Voice, Dynamic Skills, and Background Scheduler."""
    WebSocketBus.get_instance().bind_loop(asyncio.get_running_loop())
    rt = SiTaraRuntime.get_instance()
    try:
        phone.start_bridge()
    except Exception:
        logger.exception("Phone bridge unavailable")
    try:
        SkillRegistry.initialize()
        rt.task_scheduler.start()
        if rt.settings_mgr.settings.get("wakeword_enabled", False):
            logger.info("Initializing SiTARA Voice Engine on boot...")
            if rt.voice_manager.start_wake_word():
                logger.info("[VOICE] SiTARA is now listening for 'Hey Tara' in the background.")
            else:
                logger.warning("[VOICE] Could not auto-start wake word listening.")
        else:
            logger.info("[VOICE] Background wake word disabled; use desktop orb or /voice/trigger to listen.")
    except Exception as e:
        logger.error(f"[STARTUP] Service initialization exception: {e}")

    yield

    phone.stop_bridge()
    rt.voice_manager.stop_wake_word()
    rt.task_scheduler.stop()


def create_app() -> FastAPI:
    app = FastAPI(title="SiTARA PC Agent Backend", lifespan=lifespan)

    # Restrict CORS to local dashboard/dev origins
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(NoCacheMiddleware)
    app.add_middleware(BearerAuthMiddleware)
    app.include_router(api_router)
    app.include_router(phone.desktop)

    UI_WEB_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/", StaticFiles(directory=str(UI_WEB_DIR), html=True), name="web")
    return app


app = create_app()
