from pathlib import Path

from sitara.core.settings_manager import SettingsManager
from sitara.memory.long_term_memory import LongTermMemory, _stable_id
from sitara.memory.short_term_memory import ShortTermMemory
from sitara.memory.vector_store import VectorStore
from sitara.memory.working_memory import WorkingMemory
from sitara.tools.windows_tools import WindowsTools


def test_safe_settings_strips_raw_api_keys(tmp_path: Path):
    cfg_path = tmp_path / "settings.json"
    mgr = SettingsManager(filepath=str(cfg_path))
    mgr.update({"gemini_api_key": "fake01SecretKey123456", "groq_api_key": "fake02cretKey987654"})

    safe = mgr.get_safe_settings()
    assert "gemini_api_key" not in safe
    assert "groq_api_key" not in safe
    assert safe["has_gemini_key"] is True
    assert safe["has_groq_key"] is True
    assert safe["gemini_api_key_masked"].startswith("fake01")
    assert safe["groq_api_key_masked"].startswith("fake02")


def test_memory_atomic_persistence_and_stable_ids(tmp_path: Path):
    stm = ShortTermMemory(filepath=str(tmp_path / "stm.json"))
    stm.add_message("user", "hello")
    assert len(stm.get_messages()) == 1

    wm = WorkingMemory(filepath=str(tmp_path / "wm.json"))
    wm.set_agent_state("developer", "working")
    assert wm.agent_states["developer"] == "working"

    vs = VectorStore(storage_path=str(tmp_path / "vec.json"))
    ltm = LongTermMemory(filepath=str(tmp_path / "ltm.json"), vector_store=vs)
    ltm.add_skill("open notepad", [{"id": "t1", "agent": "developer"}])

    assert _stable_id("skill", 0, "open notepad") == _stable_id("skill", 0, "open notepad")
    assert len(ltm.skills) == 1


def test_windows_tools_blocks_destructive_commands():
    res = WindowsTools.run_terminal("format C:")
    assert res["status"] == "blocked"

    res2 = WindowsTools.run_terminal("Remove-Item -Recurse -Force C:\\")
    assert res2["status"] == "blocked"


def test_fastapi_app_routes_registered():
    from sitara.app import create_app

    app = create_app()
    # Included routers can be nested. Check the public API surface.
    paths = app.openapi()["paths"]
    assert "/goal" in paths
    assert "/stream" in paths
    assert "/status" in paths
    assert "/api/settings" in paths
    assert "/voice/status" in paths


def test_intent_triage_distinguishes_conversation_from_tasks(tmp_path: Path):
    from unittest.mock import MagicMock
    from sitara.core.orchestrator_agent import OrchestratorAgent

    orch = OrchestratorAgent(
        gemma_client=MagicMock(),
        short_term=ShortTermMemory(filepath=str(tmp_path / "stm.json")),
        working=WorkingMemory(filepath=str(tmp_path / "wm.json")),
        long_term=LongTermMemory(
            filepath=str(tmp_path / "ltm.json"),
            vector_store=VectorStore(storage_path=str(tmp_path / "vec.json")),
        ),
        planner=MagicMock(),
        executor=MagicMock(),
        reflection=MagicMock(),
    )

    assert orch._is_conversational(
        "You can start translating right away with Google Translate or not."
    ) == (True, None)
    assert orch._is_conversational("Explain how neural networks work.") == (True, None)
    assert orch._is_conversational("Create a python script hello.py") == (False, None)


def test_bearer_auth_protects_remote_requests(monkeypatch):
    from fastapi.testclient import TestClient
    from sitara.app import create_app

    monkeypatch.setenv("SITARA_API_TOKEN", "super-secret-phone-token")
    client = TestClient(create_app())

    # Simulated remote client (non-loopback) without token -> 401
    r_no_auth = client.get("/status", headers={"host": "192.168.1.50:8000"})
    # TestClient sets client.host="testclient" (non-loopback)
    assert r_no_auth.status_code == 401

    # With valid Bearer token -> 200
    r_auth = client.get(
        "/status",
        headers={"Authorization": "Bearer super-secret-phone-token"},
    )
    assert r_auth.status_code == 200


def test_huggingface_new_tab_search_routing(monkeypatch, tmp_path: Path):
    from unittest.mock import MagicMock
    from sitara.core.orchestrator_agent import OrchestratorAgent
    from sitara.tools.browser_tools import BrowserTools

    opened_urls = []
    monkeypatch.setattr(BrowserTools, "open_url", lambda url: opened_urls.append(url) or {"status": "success"})

    orch = OrchestratorAgent(
        gemma_client=MagicMock(),
        short_term=ShortTermMemory(filepath=str(tmp_path / "stm.json")),
        working=WorkingMemory(filepath=str(tmp_path / "wm.json")),
        long_term=LongTermMemory(
            filepath=str(tmp_path / "ltm.json"),
            vector_store=VectorStore(storage_path=str(tmp_path / "vec.json")),
        ),
        planner=MagicMock(),
        executor=MagicMock(),
        reflection=MagicMock(),
    )

    res = orch._check_direct_tools("can you open new tab and search for new model in hugging face")
    assert res is not None
    assert res["status"] == "success"
    assert len(opened_urls) == 1
    assert "huggingface.co/models?search=" in opened_urls[0]


def test_approval_manager_approve_and_deny():
    import threading
    import time
    from sitara.core.approval import ApprovalManager

    mgr = ApprovalManager()
    result_holder = []

    def worker():
        result_holder.append(mgr.request_approval("Elevated PowerShell", "whoami", timeout_seconds=5.0))

    t = threading.Thread(target=worker, daemon=True)
    t.start()

    # Wait briefly for pending request to register
    for _ in range(20):
        pending = mgr.list_pending()
        if pending:
            mgr.resolve(pending[0]["id"], True)
            break
        time.sleep(0.05)

    t.join(timeout=2.0)
    assert result_holder == [True]


def test_decision_engine_ranking_and_intent():
    from unittest.mock import MagicMock
    from sitara.core.decision_engine import DecisionEngine

    best = DecisionEngine.select_optimal_tool(
        [{"name": "read_file"}, {"name": "run_terminal"}, {"name": "write_file"}],
        "please write a python script",
    )
    assert best["name"] == "write_file"

    fake_llm = MagicMock()
    fake_llm.model = "gemini-2.5-flash"
    fake_llm.generate_structured.return_value = {"intent": "browser_search"}
    assert DecisionEngine.classify_intent_llm(fake_llm, "find models on hf") == "browser_search"


def test_websocket_endpoint_connects():
    from fastapi.testclient import TestClient
    from sitara.app import create_app

    client = TestClient(create_app())
    with client.websocket_connect("/ws") as ws:
        ws.send_text("ping")


def test_hermes_profile_memory_fts5_and_markdown_skill(tmp_path: Path):
    from sitara.memory.profile_memory import ProfileMemory
    from sitara.memory.session_history import SessionHistoryStore
    from sitara.skills.registry import SkillRegistry

    # 1. ProfileMemory (USER.md & MEMORY.md)
    pm = ProfileMemory(memory_dir=tmp_path)
    pm.remember("Prefers Tailscale remote access", to_user_profile=True)
    ctx = pm.get_prompt_context()
    assert "Prefers Tailscale remote access" in ctx

    # 2. SQLite FTS5 SessionHistoryStore
    hist = SessionHistoryStore(db_path=tmp_path / "history.db")
    hist.add_message("user", "deploy huggingface model via tailscale")
    hist.add_message("assistant", "Checked huggingface models in a new tab.")
    hits = hist.search("huggingface")
    assert len(hits) == 2

    # 3. SKILL.md loading
    md_path = tmp_path / "SKILL.md"
    md_path.write_text(
        "---\nname: deploy_check\ndescription: Verify deployment health\n---\n1. Run pytest.\n2. Check /status.",
        encoding="utf-8",
    )
    assert SkillRegistry._load_markdown_skill("deploy_check", str(md_path)) is True
    SkillRegistry._initialized = True
    res = SkillRegistry.execute_skill("deploy_check", {})
    assert res["status"] == "success"
    assert res["kind"] == "markdown"
    assert "Run pytest" in res["instructions"]

    # 4. ToolManager native search_memory & read_skill
    from sitara.tools.tool_manager import ToolManager
    tm = ToolManager()
    skill_res = tm.execute_tool("read_skill", {"name": "deploy_check"})
    assert skill_res["status"] == "success"
    assert "Run pytest" in skill_res["instructions"]

    mem_res = tm.execute_tool("search_memory", {"query": "nonexistent_token_xyz", "limit": 3})
    assert mem_res["status"] == "success"
    assert isinstance(mem_res["matches"], list)


def test_close_firefox_routes_to_windows_close_app(monkeypatch, tmp_path: Path):
    from unittest.mock import MagicMock
    from sitara.core.orchestrator_agent import OrchestratorAgent
    from sitara.tools.windows_tools import WindowsTools

    closed = []
    monkeypatch.setattr(
        WindowsTools,
        "close_app",
        lambda proc: closed.append(proc) or {"status": "success", "message": f"Closed 1 instances of {proc}"},
    )

    orch = OrchestratorAgent(
        gemma_client=MagicMock(),
        short_term=ShortTermMemory(filepath=str(tmp_path / "stm.json")),
        working=WorkingMemory(filepath=str(tmp_path / "wm.json")),
        long_term=LongTermMemory(
            filepath=str(tmp_path / "ltm.json"),
            vector_store=VectorStore(storage_path=str(tmp_path / "vec.json")),
        ),
        planner=MagicMock(),
        executor=MagicMock(),
        reflection=MagicMock(),
    )

    res = orch._check_direct_tools("close the firefox")
    assert res is not None
    assert res["status"] == "success"
    assert closed == ["firefox.exe"]

