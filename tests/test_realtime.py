import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

import numpy as np
import pytest

from sitara.agents.ui_agent import UiAgent, navigation_command
from sitara.audio.stt_engine import STTEngine
from sitara.audio.tts_engine import TTSEngine
from sitara.audio.voice_manager import VoiceManager
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.core.runtime import SiTaraRuntime


@pytest.fixture
def stt():
    with patch.object(STTEngine, "_load_model"):
        engine = STTEngine(device_index=0)
    engine.transcribe = Mock(return_value="Stop.")
    return engine


def mic_stream(levels):
    levels = iter(levels)
    stream = MagicMock()
    stream.read.side_effect = lambda size: (np.full((size, 1), next(levels), np.int16), False)
    return patch("sounddevice.InputStream", return_value=stream)


@pytest.mark.parametrize("fast,quiet", [(True, 20), (False, 28)])
def test_silence_and_in_memory_transcription(stt, fast, quiet):
    with mic_stream([0] * 12 + [500] * 10 + [0] * quiet) as source:
        assert stt.listen_and_transcribe(fast=fast) == "Stop."
    assert source.return_value.read.call_count == 22 + quiet
    samples = stt.transcribe.call_args.args[0]
    assert samples.ndim == 1 and samples.dtype == np.float32
    assert samples.max() == pytest.approx(500 / 32768)
    assert SiTaraRuntime.is_stop_phrase("Stop.")
    assert not SiTaraRuntime.is_stop_phrase("Stop recording tomorrow.")


def test_a_resumed_utterance_invalidates_early_decode(stt):
    def decode(samples, **kwargs):
        return "open notepad and type hello" if samples.max() > 0.02 else "open notepad"

    stt.transcribe.side_effect = decode
    with mic_stream([500] * 10 + [0] * 16 + [900] * 10 + [0] * 20):
        assert stt.listen_and_transcribe(fast=True) == "open notepad and type hello"


def test_parakeet_command(stt):
    recognizer = stt.parakeet = Mock()
    stream = recognizer.create_stream.return_value
    stream.result.text = "Find trousers in size 30"
    del stt.transcribe
    with mic_stream([500] * 10 + [0] * 15):
        assert stt.listen_and_transcribe(fast=True) == "Find trousers in size 30"
    recognizer.decode_stream.assert_called_once_with(stream)
    assert stream.accept_waveform.call_args.args[0] == 16000


def test_parakeet_error_uses_whisper(stt):
    del stt.transcribe
    stt.parakeet = Mock()
    stt.parakeet.decode_stream.side_effect = RuntimeError()
    stt.model = Mock()
    stt.is_loaded = True
    stt.model.transcribe.return_value = ([SimpleNamespace(text="Who is the best football player in the world?")],
                                         SimpleNamespace(language="en", language_probability=1))
    assert stt.transcribe(np.zeros(16000, np.float32), fast=True) == "Who is the best football player in the world?"


def test_silence_and_stop_cannot_dispatch_a_command(stt):
    with mic_stream([0] * 24):
        assert stt.listen_and_transcribe(fast=True, initial_timeout=0.5) == ""
    stt.transcribe.assert_not_called()
    cancel = threading.Event()
    with mic_stream([500] * 10 + [0] * 20):
        assert stt.listen_and_transcribe(fast=True, cancel=cancel, on_transcribing=cancel.set) == ""


def test_voice_session_stop_and_live_events():
    with patch("sitara.audio.voice_manager.TTSEngine"), patch("sitara.audio.voice_manager.STTEngine"), \
         patch("sitara.audio.voice_manager.microphone_muted", return_value=False), \
         patch("sitara.core.settings_manager.SettingsManager.get_instance") as settings, \
         patch("sitara.audio.voice_manager.WebSocketBus.get_instance") as bus:
        settings.return_value.settings = {"fast_dialogue_mode": True}
        command = Mock()
        vm = VoiceManager(command)

        def listen(**options):
            assert options["fast"]
            assert not vm.trigger_manual_listen()
            options["on_transcribing"]()
            vm.stop()
            assert options["cancel"].is_set()
            return "stale command"

        vm.stt.listen_and_transcribe.side_effect = listen
        vm._handle_wake_word()
        assert not vm.is_processing
        command.assert_not_called()
        states = [c.args[1]["state"] for c in bus.return_value.broadcast.call_args_list]
        assert states[:3] == ["wake_detected", "listening", "transcribing"]
        assert states[-1] == "idle"


@pytest.mark.parametrize("muted", [True, False, None])
def test_voice_microphone_feedback(muted):
    with patch("sitara.audio.voice_manager.TTSEngine"), patch("sitara.audio.voice_manager.STTEngine"), \
         patch("sitara.audio.voice_manager.microphone_muted", return_value=muted), \
         patch("sitara.core.settings_manager.SettingsManager.get_instance") as settings, \
         patch("sitara.audio.voice_manager.WebSocketBus.get_instance"):
        settings.return_value.settings = {}
        command = Mock()
        vm = VoiceManager(command)
        vm.stt.listen_and_transcribe.return_value = ""
        vm._handle_wake_word()
        assert not vm.is_processing
        command.assert_not_called()
        if muted is True:
            vm.stt.listen_and_transcribe.assert_not_called()
            vm.tts.play_chime.assert_not_called()
            assert "muted" in vm.get_status()["caption"]
        else:
            vm.stt.listen_and_transcribe.assert_called_once()
            assert "didn't catch" in vm.get_status()["caption"]


def test_mute_probe_does_not_guess_for_nondefault_or_inaccessible_input():
    from sitara.audio import mic_utils
    with patch.object(mic_utils.sys, "platform", "win32"), \
         patch("sounddevice.default", device=(1, 3)), \
         patch.object(mic_utils, "_windows_mute", side_effect=OSError("unavailable")) as probe:
        assert mic_utils.microphone_muted(7) is None
        probe.assert_not_called()
        assert mic_utils.microphone_muted(1) is None
        probe.assert_called_once()


def test_piper_playback_begins_before_next_phrase_and_stops():
    with patch.object(TTSEngine, "_init_engines"), patch("sounddevice.stop"), \
         patch("sounddevice.RawOutputStream") as playback:
        tts = TTSEngine()
        stream = playback.return_value.__enter__.return_value

        def phrases(text):
            yield SimpleNamespace(audio_int16_bytes=b"first")
            stream.write.assert_called_once_with(b"first")
            tts.stop()
            yield SimpleNamespace(audio_int16_bytes=b"second")

        tts.use_piper = True
        tts.voice = SimpleNamespace(config=SimpleNamespace(sample_rate=22050), synthesize=phrases)
        tts.synthesize_and_play("First. Second.")
        stream.abort.assert_called_once()
        stream.write.assert_called_once_with(b"first")


@pytest.mark.parametrize("command,tool,args", [
    ("Switch to Calculator.", "windows_focus", {"target": "Calculator"}),
    ("Press page down.", "key_press", {"key": "pagedown"}),
    ("Inspect the active window", "ui_inspect", {"window": None, "max_elements": 60}),
])
def test_local_navigation(command, tool, args):
    llm, tools = Mock(), Mock()
    tools.execute_tool.return_value = {"status": "success", "message": "ok"}
    assert OrchestratorAgent._desktop_ui_request(command) == command
    assert navigation_command("Switch to Calculator and press 4") is None
    agent = UiAgent(llm, tools)
    with patch("sitara.agents.ui_agent.SafetyGuard.get_instance") as guard:
        guard.return_value.check_safe_to_act.return_value = None
        assert agent.execute_desktop_task(command)["status"] == "success"
        tools.execute_tool.assert_called_once_with(tool, args)
        llm.generate_structured.assert_not_called()
        guard.return_value.check_safe_to_act.return_value = {"status": "stopped"}
        assert agent.execute_desktop_task(command)["status"] == "stopped"
        assert tools.execute_tool.call_count == 1


def test_one_observation_per_step_and_fresh_focus():
    llm, tools = Mock(), Mock()
    agent = UiAgent(llm, tools)
    click = {"tool_call": {"name": "ui_click", "args": {"target": "#1"}}}
    snap = {"status": "success", "element_count": 2,
            "window": {"title": "A", "hwnd": 5, "is_active": True}}
    inspect = call("ui_inspect", {"window": None, "max_elements": 60})
    with patch("sitara.agents.ui_agent.SafetyGuard.get_instance") as guard, \
         patch("sitara.tools.windows_uia.WindowsUIA.is_foreground") as foreground:
        guard.return_value.check_safe_to_act.return_value = None
        foreground.side_effect = [False, True]
        tools.execute_tool.side_effect = [snap, snap, {"status": "success"}, dict(snap, element_count=1)]
        llm.generate_structured.side_effect = [click, click, {"finished": True}]
        assert agent.execute_desktop_task("click Save in Notepad")["status"] == "success"
        assert tools.execute_tool.call_args_list == [
            inspect, inspect, call("ui_click", {"target": "#1"}), inspect,
        ]
        assert "elements 2 -> 1" in str(llm.generate_structured.call_args)


def test_voice_navigation_to_websocket_without_model_or_duplicate_speech(monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sitara.api.ws import router
    from sitara.core.ws_bus import WebSocketBus

    bus = WebSocketBus()
    monkeypatch.setattr(WebSocketBus, "_instance", bus)
    monkeypatch.delenv("SITARA_TAILSCALE_IP", raising=False)
    monkeypatch.setenv("SITARA_API_TOKEN", "test-token")

    @asynccontextmanager
    async def lifespan(app):
        bus.bind_loop(asyncio.get_running_loop())
        yield

    app = FastAPI(lifespan=lifespan)
    app.include_router(router)
    rt = object.__new__(SiTaraRuntime)
    rt._goal_lock = threading.Lock()
    rt.active_goal = "busy"
    rt.voice_manager = Mock(is_processing=True)
    llm, tools = Mock(), Mock()
    tools.execute_tool.return_value = {"status": "success", "message": "Focused Calculator"}
    executor = Mock(ui=UiAgent(llm, tools))
    rt.orchestrator = OrchestratorAgent(llm, Mock(), Mock(), Mock(), Mock(), executor, Mock())
    command = "Switch to Calculator."
    assert "busy" in rt.handle_voice_command(command)
    rt.active_goal = None
    with patch("sitara.agents.ui_agent.SafetyGuard.get_instance") as guard, TestClient(app) as client:
        guard.return_value.check_safe_to_act.return_value = None
        with client.websocket_connect("/ws?token=test-token") as ws:
            assert rt.handle_voice_command(command) == "Focused Calculator"
            events = [ws.receive_json()["type"] for _ in range(4)]
            assert events == ["task_started", "log", "desktop_action", "task_complete"]
    assert rt.active_goal is None
    assert not llm.mock_calls
    rt.voice_manager.speak.assert_not_called()


def test_synthetic_command_variants_dispatch_without_llm(stt):
    agent = object.__new__(OrchestratorAgent)
    assert stt.clean_transcription("[Music]") == ""
    with patch("sitara.tools.windows_tools.WindowsTools.open_app") as launch, \
         patch("sitara.tools.windows_uia.WindowsUIA.list_windows") as windows:
        launch.return_value = {"status": "success"}
        windows.return_value = {"status": "success", "windows": []}
        assert agent._check_direct_tools("Open note pad.")["status"] == "success"
        launch.assert_called_once_with("notepad.exe")
        assert agent._check_direct_tools("List open windows.")["status"] == "success"
        windows.assert_called_once()
