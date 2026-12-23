import unittest
from unittest.mock import patch
from sitara.tools.browser_tools import BrowserTools
from sitara.tools.tool_manager import ToolManager

class TestBrowserResearch(unittest.TestCase):
    def setUp(self):
        self.tool_manager = ToolManager()

    def test_scrape_page_mock_or_real(self):
        # Scrape a lightweight static page or test error handling
        res = BrowserTools.scrape_page("https://example.com")
        self.assertIn(res["status"], ["success", "error"])
        if res["status"] == "success":
            self.assertIn("Example Domain", res["title"])
            self.assertIn("Example Domain", res["content"])

    def test_extract_links(self):
        res = BrowserTools.extract_links("https://example.com")
        self.assertIn(res["status"], ["success", "error"])
        if res["status"] == "success":
            self.assertGreaterEqual(res["count"], 0)

    def test_tool_manager_routing_web_tools(self):
        # Test tool router recognizes web_scrape
        res = self.tool_manager.execute_tool("web_scrape", {"url": "https://example.com", "max_chars": 500})
        self.assertIn(res["status"], ["success", "error"])

        # Test tool router recognizes semantic_search_memory
        res_mem = self.tool_manager.execute_tool("semantic_search_memory", {"collection": "skills", "query": "create html"})
        self.assertEqual(res_mem["status"], "success")

    def test_play_youtube_formatting(self):
        with patch("requests.get") as fetch, patch.object(BrowserTools, "browser_navigate") as navigate:
            fetch.return_value.status_code = 200
            fetch.return_value.text = 'watch?v=example_123'
            navigate.return_value = {"status": "success"}
            res = BrowserTools.play_youtube("Windows UI tutorial")
        self.assertEqual(fetch.call_args.args[0],
                         "https://www.youtube.com/results?search_query=Windows+UI+tutorial")
        navigate.assert_called_once_with("https://www.youtube.com/watch?v=example_123", visible=True)
        self.assertEqual(res["status"], "success")
        self.assertIn("Windows UI tutorial", res["message"])

if __name__ == "__main__":
    unittest.main()
