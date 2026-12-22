from unittest.mock import Mock

import httpx

from sitara.agents.browser_agent import BrowserAgent
from sitara.llm.gemma_client import GemmaClient


def test_no_model_loaded_is_not_a_json_retry(monkeypatch):
    monkeypatch.setattr(GemmaClient, "_auto_detect_provider", lambda self: None)
    model = GemmaClient()
    model.update_config("lmstudio", model="gemma_e2b")
    with model.client:
        model.client.post = Mock(return_value=httpx.Response(
            400, request=httpx.Request("POST", model.base_url),
            json={"error": "No models loaded. Please load a model."}))
        tools = Mock()
        tools.execute_tool.return_value = {"status": "error"}
        result = BrowserAgent(model, tools).execute_browser_task("Click trousers", "")
        assert result["retryable"] is False and result["speak_reason"]
        assert "gemma_e2b" in result["message"]
        model.client.post.assert_called_once()


def test_repeated_missing_target_does_not_trigger_more_clicks():
    model, tools = Mock(), Mock()
    model.generate_structured.return_value = {
        "tool_call": {"name": "browser_click", "args": {"target": "URBAN WEAR Black Trousers"}}}
    tools.execute_tool.side_effect = lambda name, args: (
        {"status": "error", "message": "Missing link"} if name == "browser_click"
        else {"status": "success", "url": "https://example.org/results"})
    result = BrowserAgent(model, tools).execute_browser_task("Click trousers", "")
    assert result["retryable"] is False
    assert sum(c.args[0] == "browser_click" for c in tools.execute_tool.call_args_list) == 1


def test_size_needed_stops_before_cart():
    model, tools = Mock(), Mock()
    tools.execute_tool.return_value = {"status": "success", "needs_size": True}
    result = BrowserAgent(model, tools).execute_browser_task("Find trousers and add to cart", "")
    assert result["status"] == "waiting_for_input" and "size" in result["message"]
    tools.execute_tool.assert_called_once_with("browser_get_page_info", {})
    model.generate_structured.assert_not_called()


def test_model_cannot_confirm_cart_after_navigation_alone():
    model, tools = Mock(), Mock()
    tools.execute_tool.return_value = {"status": "success", "title": "Store"}
    model.generate_structured.return_value = {"finished": True, "final_answer": "Added!"}
    result = BrowserAgent(model, tools).execute_browser_task("Find black pant in flipkart website and add to cart", "")
    assert result["status"] == "failed" and not result["retryable"]
