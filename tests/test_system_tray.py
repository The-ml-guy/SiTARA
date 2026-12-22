import importlib.util
import os
from pathlib import Path
import threading
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import httpx

from sitara.app import app

spec = importlib.util.spec_from_file_location(
    "sitara_tray",
    Path(__file__).resolve().parents[1] / "scripts" / "sitara_tray.py",
)
tray = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tray)


def test_tray_restart_reloads_visible_orb_and_keeps_hidden_orb_hidden(monkeypatch):
    controller = tray.SitaraTrayApp()
    controller.online = True
    proc = MagicMock()
    try:
        for method in ("stop_backend", "start_backend", "start_orb", "fetch_status"):
            monkeypatch.setattr(controller, method, MagicMock())
        monkeypatch.setattr(tray.time, "sleep", MagicMock())
        with patch.object(tray, "find_sitara_processes", side_effect=[[proc], [], []]):
            controller.restart_backend()
            proc.terminate.assert_called_once()
            proc.wait.assert_called_once_with(timeout=3)
            controller.start_orb.assert_called_once()
            controller.restart_backend()
            controller.start_orb.assert_called_once()
            assert controller.start_backend.call_count == 2
    finally:
        controller._client.close()


def test_login_orb_preference(tmp_path, monkeypatch):
    monkeypatch.setattr(tray, "ORB_PREFERENCE", tmp_path / "orb.txt")
    controller = tray.SitaraTrayApp()
    try:
        assert tray.show_orb_at_login()
        with patch.object(controller, "fetch_status"), patch.object(
            controller, "toggle_orb", side_effect=[False, True]
        ):
            controller.execute_command(tray.CMD_TOGGLE_ORB)
            assert not tray.show_orb_at_login()
            controller.execute_command(tray.CMD_TOGGLE_ORB)
            assert tray.show_orb_at_login()
    finally:
        controller._client.close()


def test_backend_detection_only_matches_current_project(tmp_path):
    def process(pid, directory):
        proc = MagicMock()
        proc.info = {"pid": pid, "name": "python.exe", "cmdline": ["python.exe", "main.py"]}
        proc.cwd.return_value = str(directory)
        return proc

    own = process(10001, tray.PROJECT_ROOT)
    other = process(10002, tmp_path)
    with patch.object(tray.psutil, "process_iter", return_value=[other, own]):
        assert tray.find_sitara_processes("backend") == [own]


def test_tray_icon_rendering_for_all_states():
    for state in tray.TRAY_STYLES:
        img = tray.build_tray_icon_image(state=state, size=64)
        assert img.size == (64, 64)
        assert img.mode == "RGBA"
        # Ensure alpha channel contains non-empty rendered icon pixels
        extrema = img.getextrema()[3]
        assert extrema[1] > 0


def test_tray_status_polling_and_tooltip():
    app_tray = tray.SitaraTrayApp(base_url="http://127.0.0.1:8000")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/status":
            return httpx.Response(
                200,
                json={
                    "active_goal": "Check system metrics",
                    "voice": {"state": "idle", "wake_word_listening": True},
                    "llm": {"model": "google/gemma-4-e4b"},
                },
            )
        return httpx.Response(404)

    app_tray._client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        app_tray.fetch_status()
        assert app_tray.online is True
        assert app_tray.voice_state == "thinking"
        assert app_tray.wake_word_listening is True
        tip = app_tray.build_tooltip()
        assert len(tip) <= 127
        assert "Thinking" in tip

        # Connection failure switches cleanly to offline
        def fail_handler(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        app_tray._client = httpx.Client(transport=httpx.MockTransport(fail_handler))
        app_tray.fetch_status()
        assert app_tray.online is False
        assert app_tray.voice_state == "offline"
        assert "Offline" in app_tray.build_tooltip()
    finally:
        app_tray._client.close()


def test_tray_commands_and_toggle_actions():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, request.headers.get("x-sitara-desktop")))
        if request.url.path == "/status":
            return httpx.Response(200, json={"voice": {"state": "idle", "wake_word_listening": False}, "llm": {}})
        return httpx.Response(200, json={"status": "ok"})

    app_tray = tray.SitaraTrayApp(base_url="http://127.0.0.1:8000")
    app_tray._client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        app_tray.online = True
        app_tray.wake_word_listening = False

        app_tray.execute_command(tray.CMD_LISTEN_NOW)
        app_tray.execute_command(tray.CMD_STOP_ACTIVE)
        app_tray.execute_command(tray.CMD_TOGGLE_WAKEWORD)

        assert ("POST", "/voice/trigger", None) in calls
        assert ("POST", "/stop", None) in calls
        assert ("POST", "/voice/start", None) in calls

        # Toggle wake word off when currently listening
        app_tray.wake_word_listening = True
        app_tray.execute_command(tray.CMD_TOGGLE_WAKEWORD)
        assert ("POST", "/voice/stop", None) in calls

        # Toggle Orb: spawns when not running, terminates when running
        with patch.object(tray, "find_sitara_processes", return_value=[]), \
             patch.object(tray.subprocess, "Popen") as mock_popen:
            app_tray.toggle_orb()
            mock_popen.assert_called_once()

        fake_orb = MagicMock()
        with patch.object(tray, "find_sitara_processes", return_value=[fake_orb]):
            app_tray.toggle_orb()
            fake_orb.terminate.assert_called_once()

        # Dashboard open
        with patch.object(tray.webbrowser, "open") as mock_browser:
            app_tray.execute_command(tray.CMD_OPEN_DASHBOARD)
            mock_browser.assert_called_once_with("http://127.0.0.1:8000")

        # Stop backend hits guarded local shutdown endpoint first
        with patch.object(tray, "find_sitara_processes", return_value=[]):
            app_tray.stop_backend()
        assert ("POST", "/api/settings/shutdown", "1") in calls
    finally:
        app_tray._client.close()


def test_shutdown_endpoint_security_boundary():
    origin = "http://127.0.0.1:8000"
    remote = TestClient(app, base_url=origin, client=("100.64.1.2", 5000))
    assert remote.post("/api/settings/shutdown", headers={"X-SiTARA-Desktop": "1"}).status_code == 403

    local = TestClient(app, base_url=origin, client=("127.0.0.1", 5001))
    assert local.post("/api/settings/shutdown").status_code == 403
    assert local.post(
        "/api/settings/shutdown",
        headers={"Origin": "http://evil.example", "X-SiTARA-Desktop": "1"},
    ).status_code == 403

    with patch("sitara.api.settings.threading.Timer") as mock_timer:
        resp = local.post("/api/settings/shutdown", headers={"X-SiTARA-Desktop": "1"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "shutting_down"
        mock_timer.assert_called_once()
        mock_timer.return_value.start.assert_called_once()


def test_tray_win32_message_loop_exit():
    if os.name != "nt" or tray.win32gui is None:
        return
    app_tray = tray.SitaraTrayApp(base_url="http://127.0.0.1:8000")
    with patch.object(app_tray, "fetch_status"):
        threading.Timer(0.15, app_tray.exit_tray).start()
        app_tray.run()
