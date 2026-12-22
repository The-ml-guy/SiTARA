from unittest.mock import Mock

from sitara.agents.browser_agent import BrowserAgent, link_route
from sitara.core.orchestrator_agent import OrchestratorAgent


TASK = "Open https://example.org then click Travel then open the first book then take a screenshot"


def test_ordered_route():
    assert OrchestratorAgent._browser_request(TASK) == TASK
    assert link_route(TASK.replace("click Travel", "type Travel")) is None
    assert link_route(TASK.replace("click Travel", "click Travel and delete")) is None
    model, tools = Mock(), Mock()
    model.select_link.return_value = "1"
    root = "https://example.org/"
    travel = root + "travel"
    book = root + "story"
    tools.execute_tool.side_effect = [
        dict(status="success", url=root, title="Store"),
        dict(status="success", url=root, links=[dict(text="Travel", url=travel)]),
        dict(status="success", url=travel, title="Travel"),
        dict(status="success", url=travel, links=[dict(text="Story", url=book, main=True)]),
        dict(status="success", url=book, title="Story"),
        dict(status="success", path="shot.png"),
    ]
    result = BrowserAgent(model, tools).execute_browser_task(TASK, "")
    assert result["url"] == book and result["path"] == "shot.png"
    model.select_link.assert_called_once()
    model.generate_structured.assert_not_called()


def test_route_stops_on_wrong_origin():
    tools = Mock()
    tools.execute_tool.return_value = dict(status="success", url="https://other.example/")
    result = BrowserAgent(Mock(), tools).execute_browser_task(TASK, "")
    assert result["status"] == "failed" and not result["retryable"]
    tools.execute_tool.assert_called_once()
