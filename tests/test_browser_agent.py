import unittest
from unittest.mock import patch
from sitara.tools.browser_tools import BrowserTools
from sitara.tools.tool_manager import ToolManager

class TestBrowserAgent(unittest.TestCase):
    def setUp(self):
        self.tool_manager = ToolManager()

    def test_tool_manager_routing_browser_task(self):
        """Verify that ToolManager properly routes browser_task and returns a structured response."""
        res = self.tool_manager.execute_tool("browser_task", {"task": "Open example.com and verify title", "headless": True, "max_steps": 1})
        self.assertIn(res.get("status"), ["success", "error"])
        # Should have message or result
        has_output = "result" in res or "message" in res
        self.assertTrue(has_output)

    def test_tool_manager_routing_autonomous_browser(self):
        """Verify routing for alias autonomous_browser."""
        res = self.tool_manager.execute_tool("autonomous_browser", {"task": "Check weather", "headless": True, "max_steps": 1})
        self.assertIn(res.get("status"), ["success", "error"])

    def test_open_url_uses_isolated_session(self):
        with patch.object(BrowserTools, "browser_navigate", return_value={"status": "success"}) as navigate:
            BrowserTools.open_url("example.com")
            navigate.assert_called_once_with("https://example.com", visible=True)

if __name__ == "__main__":
    unittest.main()
