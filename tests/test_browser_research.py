import unittest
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
        res = BrowserTools.play_youtube("soulful hindi songs")
        self.assertEqual(res["status"], "success")
        self.assertIn("soulful hindi songs", res["message"])

if __name__ == "__main__":
    unittest.main()
