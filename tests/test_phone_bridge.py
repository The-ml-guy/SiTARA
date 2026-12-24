import threading
import os
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from sitara.api import phone


PEER = "100.64.1.2"
FILES = "/api/files/downloads"


@pytest.fixture
def bridge(tmp_path):
    sessions = phone.Pairing(tmp_path / "session")
    app = phone.create_bridge(PEER, sessions)
    return sessions, TestClient(app, base_url="https://100.64.1.1", client=(PEER, 5555))


def login(sessions, client, commands=True):
    code = sessions.issue(commands)
    response = client.post("/pair", json={"code": code})
    assert response.status_code == 200
    token = response.json()["token"]
    assert token.encode() not in sessions.path.read_bytes()
    client.headers["Authorization"] = "Bearer " + token
    assert client.post("/pair", json={"code": code}).status_code == 401


def test_phone_boundary(bridge):
    sessions, client = bridge
    assert client.get(FILES).status_code == 401
    login(sessions, client)
    for url, host in [("https://test", "100.64.1.3"), ("http://test", PEER)]:
        other = TestClient(client.app, base_url=url, client=(host, 5555))
        assert other.get(FILES, headers={**client.headers, "X-Forwarded-For": PEER}).status_code == 403
    assert client.get(FILES, headers={"Origin": "https://other"}).status_code == 403
    for route in ("/api/settings", "/ws", "/docs", "/openapi.json"):
        assert client.get(route).status_code == 404
    assert client.post("/api/phone/pair").status_code == 404
    sessions.revoke()
    assert client.get(FILES).status_code == 401


def test_expired_or_exhausted(bridge):
    sessions, client = bridge
    code = sessions.issue()
    sessions.expires = 0
    assert client.post("/pair", json={"code": code}).status_code == 401
    code = sessions.issue()
    for _ in range(5):
        assert client.post("/pair", json={"code": f"{(int(code)+1)%100000000:08}"}).status_code == 401
    assert client.post("/pair", json={"code": code}).status_code == 401


def test_pair_from_desktop_only(bridge, monkeypatch):
    from sitara.app import app

    sessions, android = bridge
    monkeypatch.setattr(phone, "pairing", sessions)
    monkeypatch.setattr(phone, "server", Mock(started=True))
    monkeypatch.setenv("SITARA_TAILSCALE_IP", "100.64.1.1")
    origin = "http://127.0.0.1:8000"
    laptop = TestClient(app, base_url=origin, client=("127.0.0.1", 1243))
    headers = {"Origin": origin, "X-SiTARA-Desktop": "1"}
    path = "/api/phone/pair"
    assert laptop.post(path).status_code == 403
    assert laptop.post(path, headers=headers | {"Origin": "http://other"}).status_code == 403
    assert TestClient(app, base_url=origin, client=(PEER, 1243)).post(path, headers=headers).status_code == 403
    code = laptop.post(path, headers=headers).json()["code"]
    auth = android.post("/pair", json={"code": code}).json()["token"]
    assert auth.startswith("files.") and sessions.valid("Bearer " + auth)
    assert laptop.post("/api/phone/revoke", headers=headers).status_code == 200
    assert not sessions.valid("Bearer " + auth)


def test_download_boundary(bridge, monkeypatch, tmp_path):
    sessions, client = bridge
    login(sessions, client, commands=False)
    for route in ("/tasks", "/screenshot", "/status"):
        assert client.get(route).status_code == 403
    assert client.post("/tasks", json={}).status_code == 403
    forged = client.headers["Authorization"].replace("files.", "agent.")
    assert client.get("/tasks", headers={"Authorization": forged}).status_code == 401
    root = tmp_path / "shared"
    (root / "nested").mkdir(parents=True)
    (root / "nested" / "ok.txt").write_bytes(b"123456")
    (root / "extra").touch()
    (root / "linked").hardlink_to(sessions.path)
    monkeypatch.setattr(phone.files.FileTools, "get_downloads_dir", lambda: str(root))
    data = client.get(FILES, params={"limit": 1, "offset": 1}).json()
    assert data["total"] == 2 and data["entries"][0]["name"] == "extra"
    url = FILES + "/download"
    res = client.get(url, params={"path": "nested/ok.txt"}, headers={"Range": "bytes=2-4"})
    assert res.status_code == 206 and res.content == b"345"
    for path in ("linked", "../session", "nested\\..\\extra", "/extra", "C:extra", "extra:ads", "NUL"):
        assert client.get(url, params={"path": path}).status_code == 403
    assert client.delete(url, params={"path": "extra"}).status_code == 403


def test_task_retry_and_reconnect(bridge, monkeypatch):
    sessions, client = bridge
    login(sessions, client)
    rt = object.__new__(phone.SiTaraRuntime)
    rt._goal_lock = threading.Lock()
    rt.active_goal = rt.active_phone_id = None
    rt.phone_jobs = {}
    release = threading.Event()
    rt.orchestrator = Mock()
    rt.orchestrator.run_goal.side_effect = lambda goal: (
        release.wait(5) and {"status": "success", "message": "done"})
    monkeypatch.setattr(phone.SiTaraRuntime, "get_instance", lambda: rt)
    data = {"id": str(uuid4()), "goal": "Example"}
    path = "/tasks/" + data["id"]
    assert client.post("/tasks", json=data).status_code == 200
    try:
        assert client.get(path).json()["status"] == "running"
        assert client.post("/tasks", json=data).status_code == 200
        for field in ({"goal": "changed"}, {"id": str(uuid4())}):
            assert client.post("/tasks", json=data | field).status_code == 409
    finally:
        release.set()
        rt.execution_thread.join(3)
    assert client.get(path).json()["message"] == "done"
    assert client.get("/tasks").json()["tasks"][0]["id"] == data["id"]
    rt.orchestrator.run_goal.assert_called_once_with("Example")


@pytest.fixture
def calculator_bridge(bridge, monkeypatch):
    sessions, client = bridge
    login(sessions, client)
    rt = object.__new__(phone.SiTaraRuntime)
    rt._goal_lock = threading.Lock()
    rt.active_goal = rt.active_phone_id = None
    rt.phone_jobs = {}
    rt.voice_task = object()
    rt.orchestrator = Mock(stop_requested=False)
    rt.orchestrator.run_goal.return_value = {"status": "success", "message": "Unverified"}
    monkeypatch.setattr(phone.SiTaraRuntime, "get_instance", lambda: rt)
    driver = Mock()
    monkeypatch.setattr("sitara.core.runtime.calculate", driver)
    return client, rt, driver


def phone_result(client, rt, data, timeout=3):
    assert client.post("/tasks", json=data).json()["status"] == "accepted"
    rt.execution_thread.join(timeout)
    assert rt.active_goal is None and rt.active_phone_id is None
    return client.get("/tasks/" + data["id"]).json()


@pytest.mark.parametrize("goal,expression,display", [
    ("Open calculator and do 3+4+8+100", "3+4+8+100", "115"),
    ("Could you please calculate 2 + 2 + 4 + 7 + 9 in Calculator?", "2+2+4+7+9", "24"),
    ("2+2+4+7+9 in calculator", "2+2+4+7+9", "24"),
])
def test_phone_calculator_verified_once(calculator_bridge, goal, expression, display):
    client, rt, driver = calculator_bridge
    original = rt.voice_task
    rt.orchestrator.stop_requested = True  # A previous job was stopped.
    driver.return_value = (object(), "Calculator: " + display)
    data = {"id": str(uuid4()), "goal": goal}
    job = phone_result(client, rt, data)
    assert job["status"] == "success" and job["message"] == "Calculator: " + display
    assert phone_result(client, rt, data) == job
    driver.assert_called_once()
    assert driver.call_args.args[:3] == (True, expression, None)
    assert rt.voice_task is original
    rt.orchestrator.run_goal.assert_not_called()


@pytest.mark.skipif(os.getenv("SITARA_TEST_CALCULATOR") != "1",
                    reason="Opt in to operate the real Windows Calculator")
def test_phone_calculator_live_display(calculator_bridge, monkeypatch):
    from sitara.core.voice_task import Window, calculate
    from sitara.tools.windows_uia import WindowsUIA

    client, rt, _ = calculator_bridge
    monkeypatch.setattr("sitara.core.runtime.calculate", calculate)
    for goal, expected in (("Open calculator and do 3+4+8+100", "115"),
                           ("2+2+4+7+9 in calculator", "24"),
                           ("What does Calculator show?", "24")):
        data = {"id": str(uuid4()), "goal": goal}
        job = phone_result(client, rt, data, timeout=20)
        print(goal, job["status"], job["message"])
        assert job["status"] == "success" and job["message"] == "Calculator: " + expected
        current = Window.current()
        assert current and current.calculator
        _, controls = WindowsUIA._walk_controls(current.hwnd, 150, 16)
        display = next(node.CurrentName for info, node in controls
                       if info["automation_id"] == "CalculatorResults")
        print("Independent display read:", display)
        assert display.strip().split()[-1] == expected
    rt.orchestrator.run_goal.assert_not_called()


def test_phone_calculator_rejects_unverified_or_incomplete(calculator_bridge):
    client, rt, driver = calculator_bridge
    driver.return_value = (None, "I couldn't verify the result on the Calculator display.")
    data = {"id": str(uuid4()), "goal": "Open Calculator and do 3+4+8+100"}
    result = phone_result(client, rt, data)
    assert result["status"] == "error" and "verify" in result["message"]
    result = phone_result(client, rt, {"id": str(uuid4()), "goal": data["goal"] + "+"})
    assert result["status"] == "error"
    driver.assert_called_once()
    rt.orchestrator.run_goal.assert_not_called()


def test_phone_calculator_cancel(calculator_bridge):
    client, rt, driver = calculator_bridge

    def interrupt(launch, expression, task, cancelled):
        assert not cancelled()
        rt.orchestrator.stop_requested = True
        assert cancelled()
        return None, "Calculation interrupted."

    driver.side_effect = interrupt
    result = phone_result(client, rt, {"id": str(uuid4()), "goal": "Open Calculator and do 2+2"})
    assert result["status"] == "stopped"
    rt.orchestrator.run_goal.assert_not_called()


@pytest.mark.parametrize("goal", ["What is 2+2?", "Don't open Calculator and do 2+2",
                                  "How do I calculate 2+2 in Calculator?", "What time is it?"])
def test_phone_other_requests_keep_normal_route(calculator_bridge, goal):
    client, rt, driver = calculator_bridge
    phone_result(client, rt, {"id": str(uuid4()), "goal": goal})
    driver.assert_not_called()
    rt.orchestrator.run_goal.assert_called_once_with(goal)


def test_download_metrics(tmp_path, monkeypatch):
    events = {}
    sessions = phone.Pairing(tmp_path / "session")
    client = TestClient(phone.create_bridge(PEER, sessions, events),
                        base_url="https://100.64.1.1", client=(PEER, 1234))
    login(sessions, client)
    shared = tmp_path / "shared"
    shared.mkdir()
    filename = "private name 📝.txt"
    (shared / filename).write_bytes(b"a" * 131073)
    monkeypatch.setattr(phone.files.FileTools, "get_downloads_dir", lambda: str(shared))
    url = FILES + "/download"
    assert client.get(url, params={"path": filename}).content == b"a" * 131073
    assert events["GET " + url]["bytes"] == 131073 and filename not in str(events)


@pytest.mark.parametrize("mode", ["offline", "local", "api", "gemini"])
def test_task_delivery(bridge, monkeypatch, mode):
    from sitara.core.orchestrator_agent import OrchestratorAgent, ProfileMemory
    from sitara.llm.gemma_client import GemmaClient
    import httpx

    if mode == "local" and not os.getenv("SITARA_TEST_LMSTUDIO"):
        pytest.skip("Opt in with SITARA_TEST_LMSTUDIO=1 for real local inference")
    if mode == "gemini" and not os.getenv("SITARA_TEST_GEMINI"):
        pytest.skip("Opt in with SITARA_TEST_GEMINI=1 for cloud inference")
    sessions, client = bridge
    login(sessions, client)
    model = object.__new__(GemmaClient)
    model.model = "google/gemma-4-e4b"
    model.provider = "gemini" if mode == "api" else "lmstudio"
    model.api_key = ""
    model.timeout = 100
    model.base_url = "http://127.0.0.1:1234/v1"
    if mode == "local":
        model.model = os.getenv("SITARA_TEST_LMSTUDIO_MODEL", model.model)
        port = int(os.getenv("SITARA_TEST_LMSTUDIO_PORT", "1234"))
        model.base_url = f"http://127.0.0.1:{port}/v1"
    if mode == "gemini":
        model.provider = "gemini"
        model.model = "gemini-3.5-flash-lite"
        model.base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        model.api_key = os.environ["GEMINI_API_KEY"]
    def fake_api(request):
        if mode == "offline":
            return httpx.Response(503)
        return httpx.Response(200, json={"choices": [{"message": {"content": "102"}}]})
    transport = None if mode in ("local", "gemini") else httpx.MockTransport(fake_api)
    monkeypatch.setattr(ProfileMemory, "get_prompt_context", lambda *a, **kw: "")
    memory = Mock()
    memory.get_messages.return_value = []
    rt = object.__new__(phone.SiTaraRuntime)
    rt._goal_lock = threading.Lock()
    rt.active_goal = rt.active_phone_id = None
    rt.phone_jobs = {}
    rt.orchestrator = OrchestratorAgent(model, memory, Mock(), Mock(), Mock(), Mock(), Mock())
    monkeypatch.setattr(phone.SiTaraRuntime, "get_instance", lambda: rt)
    with httpx.Client(transport=transport, trust_env=False) as model.client:
        for goal, expected in [("What time is it?", "current time"),
                               ("What is 17 times 6? Give only the number.", "102")]:
            uid = str(uuid4())
            assert client.post("/tasks", json={"id": uid, "goal": goal}).status_code == 200
            rt.execution_thread.join(105)
            result = client.get("/tasks/" + uid).json()
            if mode == "offline" and expected == "102":
                assert result["status"] == "error"
            else:
                assert result["status"] == "success" and expected in result["message"]
            assert client.get("/tasks").json()["tasks"][0] == result
