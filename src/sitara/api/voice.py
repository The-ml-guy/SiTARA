from typing import Any, Dict, Optional
from fastapi import APIRouter, HTTPException

from sitara.core.runtime import SiTaraRuntime

router = APIRouter(prefix="/voice", tags=["voice"])


@router.get("/status")
def get_voice_status():
    """Returns status of wake-word, STT, and TTS engines."""
    return SiTaraRuntime.get_instance().voice_manager.get_status()


@router.post("/start")
def start_voice_listening():
    """Starts background wake-word listening for 'Hey Tara'."""
    vm = SiTaraRuntime.get_instance().voice_manager
    started = vm.start_wake_word()
    return {"status": "success" if started else "error", "listening": vm.wake_word.is_listening}


@router.post("/stop")
def stop_voice_listening():
    """Stops background wake-word listening."""
    SiTaraRuntime.get_instance().voice_manager.stop_wake_word()
    return {"status": "success", "listening": False}


@router.post("/trigger")
def trigger_voice_session():
    """Triggers a full voice conversation turn on-demand (used by the desktop orb)."""
    vm = SiTaraRuntime.get_instance().voice_manager
    started = vm.trigger_manual_listen()
    return {"status": "started" if started else "busy", "state": vm.state}


@router.post("/listen_once")
def listen_once_endpoint(payload: Dict[str, Any] = None):
    """Records user speech once on-demand and returns the transcription."""
    payload = payload or {}
    duration = payload.get("duration")
    text = SiTaraRuntime.get_instance().voice_manager.listen_once(
        record_seconds=float(duration) if duration else None
    )
    return {"status": "success", "transcription": text}


@router.post("/speak")
def speak_endpoint(payload: Dict[str, str]):
    """Synthesizes text and speaks it out loud."""
    text = payload.get("text", "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text cannot be empty")
    SiTaraRuntime.get_instance().voice_manager.speak(text, blocking=False)
    return {"status": "success", "message": f"Speaking: {text}"}


@router.post("/reload")
def reload_voice_endpoint(payload: Optional[Dict[str, Any]] = None):
    """Reloads the wake-word model from the given path or auto-detected default."""
    vm = SiTaraRuntime.get_instance().voice_manager
    model_path = (payload or {}).get("model_path")
    success = vm.reload_wake_word(model_path)
    return {"status": "success" if success else "error", "voice": vm.get_status()}
