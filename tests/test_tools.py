import os
import unittest
from sitara.tools.tool_manager import ToolManager
from sitara.tools.file_tools import FileTools

class TestToolExecution(unittest.TestCase):
    def setUp(self):
        self.tool_manager = ToolManager()
        self.test_file = "test_run_file.txt"

    def tearDown(self):
        if os.path.exists(self.test_file):
            os.remove(self.test_file)

    def test_file_write_and_read(self):
        # Test write_file tool
        write_res = self.tool_manager.execute_tool(
            "write_file", {"path": self.test_file, "content": "hello sitara"}
        )
        self.assertEqual(write_res["status"], "success")
        self.assertTrue(os.path.exists(self.test_file))

        # Test read_file tool
        read_res = self.tool_manager.execute_tool(
            "read_file", {"path": self.test_file}
        )
        self.assertEqual(read_res["status"], "success")
        self.assertEqual(read_res["content"], "hello sitara")

    def test_terminal_exec(self):
        # Run a simple echo command
        res = self.tool_manager.execute_tool(
            "run_terminal", {"command": "Write-Output 'EchoTest'"}
        )
        self.assertEqual(res["status"], "success")
        self.assertIn("EchoTest", res["stdout"])

    def test_resolve_path(self):
        # Resolve path for relative desktop
        res_file = FileTools.resolve_path("Desktop/index.html")
        user_profile = os.environ.get("USERPROFILE")
        if user_profile:
            expected = os.path.abspath(os.path.join(user_profile, "Desktop/index.html"))
            self.assertEqual(res_file, expected)

        # Non-desktop paths should resolve to absolute path
        self.assertEqual(FileTools.resolve_path("src/index.py"), os.path.abspath("src/index.py"))

if __name__ == "__main__":
    unittest.main()
