import importlib.util
import threading
from pathlib import Path
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sitara.api import voice
from sitara.audio.voice_manager import VoiceManager
from sitara.core.runtime import SiTaraRuntime

spec = importlib.util.spec_from_file_location(
    "orb", Path(__file__).resolve().parents[1] / "scripts" / "sitara_orb.py")
orb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(orb)


def test_one_tap_to_voice_task(monkeypatch, tmp_path):
    rt = object.__new__(SiTaraRuntime)
    rt.orchestrator = Mock()
    rt.orchestrator._check_direct_tools.return_value = None
    rt.orchestrator._handle_conversational.return_value = (False, None)
    rt.try_start_background_goal = Mock(return_value=None)
    vm = rt.voice_manager = object.__new__(VoiceManager)
    vm.is_processing = False
    vm.state = "idle"
    vm.wake_word = None
    vm.auto_speak_response = False
    vm.tts = Mock(use_piper=False, pyttsx3_engine=None)
    vm.stt = Mock(is_loaded=True, model_size="small", parakeet=object())
    vm.stt.listen_and_transcribe.side_effect = ["organize my notes", ""]
    vm.on_command_callback = rt.handle_voice_command
    monkeypatch.setattr(SiTaraRuntime, "get_instance", lambda: rt)
    monkeypatch.setattr(orb, "POSITION", tmp_path / "orb.json")
    app = FastAPI()
    app.include_router(voice.router)
    widget = object.__new__(orb.SitaraOrbApp)
    widget._draw_orb = Mock()
    widget.root = Mock()
    widget.root.winfo_x.return_value = 30
    widget.root.winfo_y.return_value = 40
    widget._pending = False
    widget._last_tap = 0
    widget.voice_state = "idle"
    widget._moved = True
    widget._on_release(None)
    assert vm.tts.play_chime.call_count == 0
    widget._moved = False
    with TestClient(app) as client:
        widget._client = client
        widget._on_release(None)
        widget._on_release(None)
        for _ in range(200):
            if not widget._pending and not vm.is_processing and rt.try_start_background_goal.called:
                break
            threading.Event().wait(.01)
        vm.tts.play_chime.assert_called_once()
        rt.try_start_background_goal.assert_called_once_with("organize my notes", voice=True)
        status = client.get("/voice/status").json()
        assert status["caption"] == "On it."
        rt.run_agent_loop = Mock(return_value={"status": "success", "message": "Notes organized."})
        rt.orchestrator.stop_requested = False
        rt._run_voice_goal("organize my notes")
        assert client.get("/voice/status").json()["caption"] == "Notes organized."
        assert vm.state == "idle"


def test_caption_pages_and_repeated_replies(monkeypatch):
    widget = object.__new__(orb.SitaraOrbApp)
    widget.label = Mock()
    widget.root = Mock()
    widget.subtitle = Mock()
    widget._position_caption = Mock()
    widget._exclude_from_capture = Mock()
    widget._paused_at = None
    widget._caption_at = 10
    widget._recent = []
    widget.history_window = None
    widget._caption_until = 0
    widget._incoming_caption = (9, "Old answer")
    widget._update_caption()
    widget.label.configure.assert_not_called()
    now = 100
    monkeypatch.setattr(orb.time, "monotonic", lambda: now)
    text = "A long answer with multiple sentences. " * 4
    widget._incoming_caption = (11, text)
    widget._update_caption()
    widget._paused_at = now
    now += 30
    widget._update_caption()
    assert widget.label.configure.call_count == 1
    widget._resume_caption(None)
    now += 10
    widget._update_caption()
    assert " ".join(c.kwargs["text"] for c in widget.label.configure.call_args_list) == text.strip()
    widget._hide_caption()
    widget._update_caption()
    assert widget.label.configure.call_count == 2
    widget._incoming_caption = (12, text)
    widget._update_caption()
    assert widget.label.configure.call_count == 3
