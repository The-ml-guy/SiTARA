import threading
from unittest.mock import Mock, patch

from sitara.agents.browser_agent import BrowserAgent
from sitara.core.task_questions import TaskQuestions
from sitara.core.ws_bus import WebSocketBus


def test_waiting_for_size_then_resume_same_product():
    picker = TaskQuestions()
    ready = threading.Event()
    model, tools, session = Mock(), Mock(), Mock()
    tools.execute_tool.return_value = {"status": "success", "url": "store/product",
                                       "needs_size": True, "size_links": {"30": "variant-30"}}
    agent = BrowserAgent(model, tools)
    agent.ask_user = lambda q, context, choices: picker.ask(q, context, choices, lambda: False)
    session.select_size.return_value = "verified-url"
    session.click.return_value = {"cart_confirmed": True}
    results = []
    with patch.object(WebSocketBus.get_instance(), "broadcast", side_effect=lambda *_: ready.set()), \
            patch("sitara.agents.browser_agent.PlaywrightBrowserSession.get_instance", return_value=session):
        worker = threading.Thread(target=lambda: results.append(
            agent.execute_browser_task("Find black trousers and add to cart", "")), daemon=True)
        worker.start()
        try:
            assert ready.wait(2)
            request = picker.snapshot()
            assert request["choices"] == ["30"]
            assert not picker.resolve("stale-id", "30")
            assert not picker.resolve(request["id"], "32")
            session.click.assert_not_called()
            assert "continue" in picker.reply("30")
            assert not picker.resolve(request["id"], "30")
            worker.join(2)
        finally:
            picker.cancel()
    assert results[0]["status"] == "success"
    session.select_size.assert_called_once_with("store/product", "30", "variant-30")
    session.click.assert_called_once()
    tools.execute_tool.assert_called_once_with("browser_get_page_info", {})
    model.generate_structured.assert_not_called()


def test_free_text_keeps_previous_steps():
    model, tools = Mock(), Mock()
    agent = BrowserAgent(model, tools)
    agent.ask_user = Mock(return_value="Lucknow")
    model.generate_structured.side_effect = [
        {"question": "Which city?"}, {"finished": True, "final_answer": "Done"}]
    tools.execute_tool.return_value = {"status": "success", "title": "Page", "url": "https://example.org"}
    result = agent.execute_browser_task("Open https://example.org", "")
    assert result["status"] == "success"
    assert "Lucknow" in str(model.generate_structured.call_args)
    assert sum(c.args[0] == "browser_navigate" for c in tools.execute_tool.call_args_list) == 1


def test_cancel_prompt_stops_without_cart_click():
    tools = Mock()
    tools.execute_tool.return_value = {"status": "success", "needs_size": True}
    agent = BrowserAgent(Mock(), tools)
    agent.ask_user = Mock(return_value=None)
    assert agent.execute_browser_task("Add to cart", "")["status"] == "stopped"
    tools.execute_tool.assert_called_once_with("browser_get_page_info", {})
