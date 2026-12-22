import os
import signal
import threading
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, Request

from sitara.core.runtime import SiTaraRuntime

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_system_settings():
    """Returns current system configuration with raw API keys stripped."""
    return SiTaraRuntime.get_instance().settings_mgr.get_safe_settings()


@router.post("")
def update_system_settings(payload: Dict[str, Any]):
    """Updates and persists system settings, dynamically reconfiguring LLM and Voice."""
    rt = SiTaraRuntime.get_instance()
    updated = rt.settings_mgr.update(payload)

    provider = updated.get("llm_provider", "gemini")
    import os
    api_key = (updated.get(f"{provider}_api_key") or os.getenv(f"{provider.upper()}_API_KEY", "")) if provider in {"groq", "gemini", "vertex"} else ""
    model = updated.get(f"{provider}_model", "")
    base_url = updated.get(f"{provider}_url", "")
    rt.gemma_client.update_config(provider=provider, api_key=api_key, model=model, base_url=base_url)

    if "follow_up_seconds" in payload:
        rt.voice_manager.follow_up_seconds = float(payload["follow_up_seconds"])
    if "continuous_conversation" in payload:
        rt.voice_manager.continuous_conversation = bool(payload["continuous_conversation"])
    if "wakeword_sensitivity" in payload and rt.voice_manager.wake_word:
        rt.voice_manager.wake_word.threshold = float(payload["wakeword_sensitivity"])
    if "wakeword_model_path" in payload and rt.voice_manager.wake_word:
        rt.voice_manager.reload_wake_word(str(payload["wakeword_model_path"]).strip() or None)

    return {"status": "success", "settings": rt.settings_mgr.get_safe_settings()}


@router.post("/test-llm")
def test_llm_connection(payload: Dict[str, Any] = None):
    """Tests LLM provider connectivity and returns latency."""
    rt = SiTaraRuntime.get_instance()
    if not payload:
        return rt.gemma_client.test_connection()
    from copy import copy
    import os
    probe = copy(rt.gemma_client)
    provider = payload.get("provider", probe.provider)
    if provider not in {"vertex", "gemini", "groq", "lmstudio", "ollama"}:
        return {"status": "error", "message": "Unknown provider"}
    cfg = rt.settings_mgr.settings
    key = payload.get("api_key") or cfg.get(f"{provider}_api_key") or os.getenv(f"{provider.upper()}_API_KEY", "")
    probe.update_config(provider, key, payload.get("model") or cfg.get(f"{provider}_model", ""),
                        cfg.get(f"{provider}_url"))
    return probe.test_connection()


def _trigger_process_shutdown() -> None:
    try:
        signal.raise_signal(signal.SIGINT)
    except Exception:
        os._exit(0)


@router.post("/shutdown", include_in_schema=False)
def shutdown_backend(request: Request):
    """Gracefully shuts down the local backend server when invoked by the desktop tray/dashboard."""
    client_host = request.client.host if request.client else ""
    origin = request.headers.get("origin")
    if (
        client_host not in {"127.0.0.1", "::1"}
        or request.url.hostname not in {"localhost", "127.0.0.1", "::1"}
        or (origin and origin != str(request.base_url).rstrip("/"))
        or request.headers.get("x-sitara-desktop") != "1"
    ):
        raise HTTPException(status_code=403, detail="Local desktop request required")
    threading.Timer(0.15, _trigger_process_shutdown).start()
    return {"status": "shutting_down", "message": "SiTARA backend is shutting down."}
