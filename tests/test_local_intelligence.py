from unittest.mock import Mock

import httpx
import pytest

from sitara.agents.tester_agent import TesterAgent as Verifier
from sitara.core.task_executor import TaskExecutor
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.memory.vector_store import VectorStore
from sitara.core.task_planner import TaskPlanner
from sitara.llm.gemma_client import GemmaClient
from sitara.memory.profile_memory import ProfileMemory
from sitara.workflows.task_graph import TaskGraph, TaskNode


def step(name, deps):
    return dict(id=name, agent="browser", description="Read title", dependencies=deps)


@pytest.mark.parametrize("bad", [[], [step("a", ["a"])], [step("a", []), step("a", [])],
                                 [step("a", ["b"]), step("b", ["a"])], [step("a", ["missing"])],
                                 [dict(step("x", []), agent="unknown")]])
def test_invalid_plans_never_install_partial_steps(bad):
    model = Mock()
    model.generate_structured.return_value = {"tasks": bad}
    graph = TaskPlanner(model).plan_goal("Read title", "", TaskGraph())
    assert not graph.nodes and model.generate_structured.call_count == 2


def test_repair():
    model = Mock()
    model.generate_structured.side_effect = [{}, {"tasks": [step("a", [])]}]
    assert TaskPlanner(model).plan_goal("Read title", "", TaskGraph()).nodes["a"].agent == "browser"
    assert model.generate_structured.call_args.kwargs["schema"]["properties"]["tasks"]


def test_recall_after_restart(tmp_path):
    memory = ProfileMemory(tmp_path)
    memory.remember("noise " * 300)
    memory.remember("Project Maple uses teal")
    memory.remember("Project Maple uses teal")
    restored = ProfileMemory(tmp_path)
    assert restored.search("Maple") == ["- Project Maple uses teal"]
    assert "teal" in restored.get_prompt_context(60, "Maple")
    assert not restored.search("unrelated")


def test_memory_shortcuts_before_tools(tmp_path, monkeypatch):
    memory = ProfileMemory(tmp_path)
    monkeypatch.setattr("sitara.core.orchestrator_agent.ProfileMemory", lambda: memory)
    route = OrchestratorAgent._check_direct_tools
    assert route(None, "Remember that Maple is a weather project")["status"] == "success"
    assert "weather project" in route(None, "What do you remember about Maple?")["message"]
    assert route(None, "Check the weather and save it to report.txt") is None


def test_legacy_vector_is_rebuilt(tmp_path):
    store = VectorStore(str(tmp_path / "legacy.json"))
    store.collections["docs"] = [{"text": "maple", "id": "x", "vector": [0]}]
    assert store.search("docs", "maple")[0]["score"] == 1
    assert store.collections["docs"][0]["encoder"]


def test_local_no_cloud_token_or_reasoning(monkeypatch):
    monkeypatch.setattr(GemmaClient, "_auto_detect_provider", lambda self: None)
    model = GemmaClient()
    model.api_key = "cloud"
    model.update_config("lmstudio", model="tiny")
    with model.client:
        model.client.post = Mock(return_value=httpx.Response(
            200, request=httpx.Request("POST", model.base_url),
            json={"choices": [{"message": {"reasoning_content": '{"finished":true}'}}]}))
        assert model.generate_structured([], schema={"type": "object"}) == {}
        kwargs = model.client.post.call_args.kwargs
        assert kwargs["headers"] == {}
        assert kwargs["json"]["response_format"]["type"] == "json_schema"


def test_real_verification(tmp_path):
    executor = TaskExecutor(None, None, None)
    target = tmp_path / "my file.txt"
    node = TaskNode("t", "tester", f'Verify "{target}" exists')
    assert executor.execute(node, "")["status"] == "failed"
    target.write_text("ok")
    assert executor.execute(node, "")["status"] == "success"
    node.description = "Check everything works"
    assert executor.execute(node, "")["status"] == "failed"
    manager = Mock()
    manager.execute_tool.return_value = {"return_code": 1, "stderr": "failure"}
    assert Verifier(None, manager).test_code("test", "example")["status"] == "failed"


def test_browser_observations_and_duplicate_click():
    from sitara.agents.browser_agent import BrowserAgent
    model, tools = Mock(), Mock()
    click = {"tool_call": {"name": "browser_click", "args": {"target": "Show"}}}
    model.generate_structured.side_effect = [click, click, {"finished": True, "final_answer": "Maple"}]
    tools.execute_tool.return_value = {"status": "success", "content": "Maple", "title": "Sample"}
    result = BrowserAgent(model, tools).execute_browser_task("Click Show and read", "")
    assert result["status"] == "success"
    assert sum(call.args[0] == "browser_click" for call in tools.execute_tool.call_args_list) == 1
    assert "Maple" in str(model.generate_structured.call_args)


def test_no_false_completion():
    from sitara.agents.browser_agent import BrowserAgent
    from sitara.agents.developer_agent import DeveloperAgent
    model, tools = Mock(), Mock()
    model.generate_structured.return_value = {"finished": True}
    tools.execute_tool.return_value = {"status": "success", "title": "Site"}
    result = BrowserAgent(model, tools).execute_browser_task("Click Login on https://example.org", "")
    assert result["status"] == "failed"
    tools.reset_mock()
    result = DeveloperAgent(model, tools).execute_subtask("Create report.txt", "")
    assert result["status"] == "failed"
    tools.execute_tool.assert_not_called()


def test_schedule_survives_restart_and_busy_worker(tmp_path):
    from threading import Event
    from sitara.scheduler.scheduler import TaskScheduler
    db = str(tmp_path / "scheduler.db")
    TaskScheduler(db).schedule_once("Read report", 0)
    delivered = Event()
    attempts = []

    def submit(goal):
        attempts.append(goal)
        if len(attempts) == 1:
            return "busy"
        delivered.set()

    scheduler = TaskScheduler(db, submit)
    scheduler.start()
    try:
        assert delivered.wait(5)
        assert scheduler.list_tasks() == []
        assert attempts == ["Read report", "Read report"]
    finally:
        scheduler.stop()


def test_voice_does_not_announce_failed_task_as_success():
    from sitara.core.runtime import SiTaraRuntime
    from threading import Lock
    rt = Mock(_goal_lock=Lock())
    rt.orchestrator.stop_requested = False
    rt.orchestrator.run_goal.return_value = {"status": "failed"}
    SiTaraRuntime.run_agent_loop(rt, "read")
    assert "failed" in rt.maybe_speak.call_args.args[0]


def test_research_filters_duplicates_and_failed_pages(monkeypatch):
    import ddgs
    from sitara.tools import mcp_web_server as web
    search = Mock()
    search.return_value.text.return_value = [
        {"href": "https://example.org/" + suffix} for suffix in ("bad", "a", "a#again", "b")
    ]
    monkeypatch.setattr(ddgs, "DDGS", search)
    fetch = Mock(side_effect=["Error fetching URL", "Result A", "Result B"])
    monkeypatch.setattr(web, "fetch_page_content", fetch)
    result = web.search_and_read("maple")
    assert "Pages read: 2" in result and "Result B" in result and "Error fetching" not in result
    assert fetch.call_count == 3


def test_ocr_without_confidence(monkeypatch):
    from sitara.vision.vision_reasoner import VisionReasoner, OcrEngine
    word = dict(text="Maple", x=22, y=40, w=132, h=46)
    monkeypatch.setattr(OcrEngine, "extract_text_with_coords",
                        lambda _: {"status": "success", "elements": [word]})
    assert VisionReasoner.find_element("Maple")["x"] == 88
