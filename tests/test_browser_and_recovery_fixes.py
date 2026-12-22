import unittest
from unittest.mock import MagicMock

from sitara.agents.browser_agent import BrowserAgent
from sitara.agents.developer_agent import DeveloperAgent
from sitara.agents.tester_agent import TesterAgent
from sitara.agents.ui_agent import UiAgent
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.core.reflection_engine import ReflectionEngine
from sitara.core.task_executor import TaskExecutor
from sitara.core.task_planner import TaskPlanner
from sitara.llm.gemma_client import GemmaClient
from sitara.memory.long_term_memory import LongTermMemory
from sitara.memory.short_term_memory import ShortTermMemory
from sitara.memory.working_memory import WorkingMemory
from sitara.tools.tool_manager import ToolManager
from sitara.workflows.task_graph import TaskGraph


class TestBrowserAndRecoveryFixes(unittest.TestCase):
    def test_extract_json_parses_xml_tool_call(self):
        client = GemmaClient.__new__(GemmaClient)
        raw = (
            "<tool_call>browser_navigate"
            "<arg_key>url</arg_key><arg_value>https://www.google.com</arg_value>"
            "<arg_key>visible</arg_key><arg_value>false</arg_value>"
            "</tool_call>"
        )
        parsed = client.extract_json(raw)
        self.assertEqual(parsed["tool_call"]["name"], "browser_navigate")
        self.assertEqual(parsed["tool_call"]["args"]["url"], "https://www.google.com")
        self.assertIs(parsed["tool_call"]["args"]["visible"], False)
        self.assertIs(parsed["finished"], False)

    def test_browser_agent_handles_finished_without_tool_call(self):
        mock_llm = MagicMock(spec=GemmaClient)
        mock_llm.generate_structured.return_value = {
            "thought": "Already done",
            "finished": True,
            "final_answer": "Unread email from Alice.",
        }
        mock_tools = MagicMock(spec=ToolManager)
        mock_tools.execute_tool.return_value = {
            "status": "success", "title": "Gmail", "url": "https://mail.google.com",
            "content": "Unread email from Alice.",
        }

        agent = BrowserAgent(mock_llm, mock_tools)
        res = agent.execute_browser_task("Read first unread email in Gmail", "")
        self.assertEqual(res["status"], "success")
        self.assertIn("Unread email from Alice.", res["message"])

    def test_browser_agent_heuristic_open_chrome_and_gmail_url(self):
        mock_llm = MagicMock(spec=GemmaClient)
        mock_llm.generate_structured.return_value = {}
        mock_tools = MagicMock(spec=ToolManager)

        def fake_exec(name, args):
            if name == "browser_navigate":
                return {"status": "success", "title": "Google", "url": args["url"]}
            return {"status": "error", "message": "No active browser page open."}

        mock_tools.execute_tool.side_effect = fake_exec
        agent = BrowserAgent(mock_llm, mock_tools)

        self.assertEqual(agent._extract_url_from_desc("Check unread email in gmail"), "https://mail.google.com")
        res = agent.execute_browser_task("Open Chrome browser application.", "")
        self.assertEqual(res["status"], "success")
        self.assertIn("Opened browser", res["message"])

    def test_browser_agent_retries_then_reports_real_error(self):
        mock_llm = MagicMock(spec=GemmaClient)
        mock_llm.generate_structured.return_value = {}
        mock_tools = MagicMock(spec=ToolManager)
        mock_tools.execute_tool.return_value = {"status": "error", "message": "No active browser page open."}

        agent = BrowserAgent(mock_llm, mock_tools)
        res = agent.execute_browser_task("Click the compose button", "")
        self.assertEqual(res["status"], "failed")
        self.assertIn("Failed 'Click the compose button'", res["message"])
        # 1 initial + 2 retries = 3 LLM calls
        self.assertEqual(mock_llm.generate_structured.call_count, 3)

    def test_ui_agent_fails_on_empty_llm_output(self):
        mock_llm = MagicMock(spec=GemmaClient)
        mock_llm.generate_structured.return_value = {}
        mock_tools = MagicMock(spec=ToolManager)

        ui = UiAgent(mock_llm, mock_tools)
        res = ui.coordinate_ui_task("Open Gmail", "")
        self.assertEqual(res["status"], "failed")
        mock_tools.execute_tool.assert_not_called()

    def test_reflection_generates_unique_task_id(self):
        mock_llm = MagicMock(spec=GemmaClient)
        mock_llm.generate_structured.return_value = {
            "reasoning": "Missing step",
            "solution_applied": "Retry via browser",
            "new_remedial_task": {"id": "t1", "agent": "browser", "description": "Navigate to Gmail"},
        }
        mock_ltm = MagicMock(spec=LongTermMemory)
        graph = TaskGraph()
        graph.add_task("t1", "browser", "Open Gmail")
        graph.update_task_status("t1", "failed", "Navigation error")

        engine = ReflectionEngine(mock_llm, mock_ltm)
        res = engine.reflect_on_failure("Open Gmail", "t1", "Navigation error", graph)
        self.assertEqual(res["status"], "replanned")
        self.assertEqual(len(graph.nodes), 2)
        self.assertTrue(any(k != "t1" for k in graph.nodes))

    def test_orchestrator_summary_marks_pending_as_skipped(self):
        mock_llm = MagicMock(spec=GemmaClient)
        mock_llm.generate_structured.side_effect = [
            {
                "tasks": [
                    {"id": "t1", "agent": "browser", "description": "Click missing button", "dependencies": []},
                    {"id": "t2", "agent": "browser", "description": "Read result", "dependencies": ["t1"]},
                ]
            },
            {}, {}, {},  # BrowserAgent 3 tries -> fail
            {},          # ReflectionEngine -> cannot fix
        ]

        short_term = ShortTermMemory("test_stm_recovery.json")
        working = WorkingMemory("test_wm_recovery.json")
        long_term = LongTermMemory("test_ltm_recovery.json")
        tools = MagicMock(spec=ToolManager)
        tools.execute_tool.return_value = {"status": "error", "message": "No active browser page open."}

        dev = DeveloperAgent(mock_llm, tools)
        tester = TesterAgent(mock_llm, tools)
        ui = UiAgent(mock_llm, tools)
        browser = BrowserAgent(mock_llm, tools)
        planner = TaskPlanner(mock_llm)
        executor = TaskExecutor(dev, tester, ui, browser)
        reflection = ReflectionEngine(mock_llm, long_term)
        orch = OrchestratorAgent(mock_llm, short_term, working, long_term, planner, executor, reflection)

        try:
            res = orch.run_goal("Click missing button and read result")
            self.assertEqual(res["status"], "failed")
            self.assertIn("❌ [BROWSER] Click missing button", res["message"])
            self.assertIn("⏭️ [BROWSER] Read result - Skipped (blocked by earlier failure)", res["message"])
        finally:
            import os
            for f in ["test_stm_recovery.json", "test_wm_recovery.json", "test_ltm_recovery.json"]:
                if os.path.exists(f):
                    os.remove(f)

    def test_reflection_rejects_duplicate_remedial_description(self):
        mock_llm = MagicMock(spec=GemmaClient)
        mock_llm.generate_structured.return_value = {
            "reasoning": "Still broken",
            "solution_applied": "Try same thing",
            "new_remedial_task": {"id": "fix_2", "agent": "browser", "description": "Open Gmail"},
        }
        mock_ltm = MagicMock(spec=LongTermMemory)
        graph = TaskGraph()
        graph.add_task("t1", "browser", "Open Gmail")
        graph.update_task_status("t1", "failed", "Closed")

        engine = ReflectionEngine(mock_llm, mock_ltm)
        res = engine.reflect_on_failure("Open Gmail", "t1", "Closed", graph)
        self.assertEqual(res["status"], "failed")
        self.assertEqual(len(graph.nodes), 1)

    def test_playwright_recovers_from_closed_context(self):
        import asyncio
        from unittest.mock import AsyncMock
        from sitara.tools.browser_tools import PlaywrightBrowserSession

        session = PlaywrightBrowserSession.__new__(PlaywrightBrowserSession)
        session.playwright = MagicMock()
        stale_ctx = MagicMock()
        type(stale_ctx).pages = property(lambda self: (_ for _ in ()).throw(Exception("Target page, context or browser has been closed")))
        stale_ctx.close = AsyncMock()
        session.context = stale_ctx
        session.page = MagicMock()
        session.profile_dir = "data/browser_profile"

        fresh_page = MagicMock()
        fresh_ctx = MagicMock()
        fresh_ctx.pages = [fresh_page]
        session.playwright.chromium.launch_persistent_context = AsyncMock(return_value=fresh_ctx)

        page = asyncio.run(session._ensure_browser(headless=True))
        self.assertIs(page, fresh_page)
        self.assertIs(session.context, fresh_ctx)
        session.playwright.chromium.launch_persistent_context.assert_awaited_once()

    def test_voice_manager_manual_trigger_without_wakeword(self):
        from unittest.mock import patch
        from sitara.audio.voice_manager import VoiceManager

        with patch("sitara.audio.voice_manager.TTSEngine"), \
             patch("sitara.audio.voice_manager.STTEngine"), \
             patch("sitara.audio.voice_manager.WakeWordEngine") as mock_ww, \
             patch("sitara.core.settings_manager.SettingsManager.get_instance") as mock_sm:
            mock_sm.return_value.settings = {"wakeword_enabled": False}
            vm = VoiceManager()
            self.assertIsNone(vm.wake_word)
            mock_ww.assert_not_called()

            with patch.object(vm, "_handle_wake_word") as mock_handle:
                started = vm.trigger_manual_listen()
                self.assertTrue(started)
                # Give daemon thread a brief moment to invoke _handle_wake_word
                import time
                time.sleep(0.05)
                mock_handle.assert_called_once()

    def test_triage_routes_natural_action_and_llm_task_classification(self):
        mock_llm = MagicMock(spec=GemmaClient)
        short_term = ShortTermMemory("test_stm_triage.json")
        working = WorkingMemory("test_wm_triage.json")
        long_term = LongTermMemory("test_ltm_triage.json")
        tools = MagicMock(spec=ToolManager)
        orch = OrchestratorAgent(
            mock_llm,
            short_term,
            working,
            long_term,
            TaskPlanner(mock_llm),
            TaskExecutor(DeveloperAgent(mock_llm, tools), TesterAgent(mock_llm, tools), UiAgent(mock_llm, tools)),
            ReflectionEngine(mock_llm, long_term),
        )
        try:
            # Explicit "can you check ... gmail" should route to task without needing LLM triage
            is_conv, _ = orch._is_conversational("can you check latest mail in my gmail")
            self.assertFalse(is_conv)

            # Ambiguous phrasing falls back to LLM classifier -> TASK
            mock_llm.generate_chat.return_value = "TASK"
            is_conv2, _ = orch._is_conversational("I need to see if anyone emailed me today")
            self.assertFalse(is_conv2)

            # Ambiguous phrasing -> CHAT
            mock_llm.generate_chat.return_value = "CHAT"
            is_conv3, _ = orch._is_conversational("I had a great day today")
            self.assertTrue(is_conv3)
        finally:
            import os
            for f in ["test_stm_triage.json", "test_wm_triage.json", "test_ltm_triage.json"]:
                if os.path.exists(f):
                    os.remove(f)

    def test_downloads_file_tools_and_api_endpoints(self):
        import os
        import tempfile
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from sitara.app import app
        from sitara.tools.file_tools import FileTools

        with tempfile.TemporaryDirectory() as tmpdir:
            sample = os.path.join(tmpdir, "report.txt")
            with open(sample, "w", encoding="utf-8") as f:
                f.write("hello tailscale")

            with patch.object(FileTools, "get_downloads_dir", return_value=tmpdir):
                resolved = FileTools.resolve_path("downloads/report.txt")
                self.assertEqual(resolved, sample)

                listed = FileTools.list_files(tmpdir)
                self.assertEqual(listed["status"], "success")
                self.assertEqual(listed["entries"][0]["name"], "report.txt")

                client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345))
                r_list = client.get("/api/files/downloads")
                self.assertEqual(r_list.status_code, 200)
                self.assertEqual(r_list.json()["entries"][0]["name"], "report.txt")

                r_dl = client.get("/api/files/downloads/download", params={"path": "report.txt"})
                self.assertEqual(r_dl.status_code, 200)
                self.assertEqual(r_dl.content, b"hello tailscale")

                r_escape = client.get("/api/files/downloads/download", params={"path": "../secret.txt"})
                self.assertEqual(r_escape.status_code, 403)

    def test_orchestrator_direct_list_downloads(self):
        from unittest.mock import patch
        mock_llm = MagicMock(spec=GemmaClient)
        short_term = ShortTermMemory("test_stm_dl.json")
        working = WorkingMemory("test_wm_dl.json")
        long_term = LongTermMemory("test_ltm_dl.json")
        tools = MagicMock(spec=ToolManager)
        orch = OrchestratorAgent(
            mock_llm,
            short_term,
            working,
            long_term,
            TaskPlanner(mock_llm),
            TaskExecutor(DeveloperAgent(mock_llm, tools), TesterAgent(mock_llm, tools), UiAgent(mock_llm, tools)),
            ReflectionEngine(mock_llm, long_term),
        )
        try:
            with patch("sitara.tools.file_tools.FileTools.list_files") as mock_list:
                mock_list.return_value = {
                    "status": "success",
                    "directory": "C:/Users/test/Downloads",
                    "entries": [{"name": "invoice.pdf", "is_dir": False, "size_bytes": 2048}],
                }
                res = orch._check_direct_tools("list my downloads")
                self.assertIsNotNone(res)
                self.assertEqual(res["status"], "success")
                self.assertIn("invoice.pdf", res["message"])
        finally:
            import os
            for f in ["test_stm_dl.json", "test_wm_dl.json", "test_ltm_dl.json"]:
                if os.path.exists(f):
                    os.remove(f)

    def test_orchestrator_passes_subtask_result_to_next_task_and_resets_browser(self):
        mock_llm = MagicMock(spec=GemmaClient)
        mock_llm.generate_structured.side_effect = [
            {
                "tasks": [
                    {"id": "t1", "agent": "browser", "description": "Extract page title", "dependencies": []},
                    {"id": "t2", "agent": "developer", "description": "Save title to file", "dependencies": ["t1"]},
                ]
            }
        ]
        short_term = ShortTermMemory("test_stm_ctx.json")
        working = WorkingMemory("test_wm_ctx.json")
        long_term = LongTermMemory("test_ltm_ctx.json")
        tools = MagicMock(spec=ToolManager)

        executor = MagicMock(spec=TaskExecutor)
        captured_summaries = []

        def fake_execute(node, working_summary, last_error=""):
            captured_summaries.append((node.id, working_summary))
            if node.id == "t1":
                return {"status": "success", "message": "Title is Example Domain"}
            return {"status": "success", "message": "Saved file"}

        executor.execute.side_effect = fake_execute
        orch = OrchestratorAgent(
            mock_llm, short_term, working, long_term,
            TaskPlanner(mock_llm), executor, ReflectionEngine(mock_llm, long_term),
        )
        try:
            res = orch.run_goal("Extract page title and save to file")
            self.assertEqual(res["status"], "success")
            self.assertEqual(captured_summaries[1][0], "t2")
            self.assertIn("Title is Example Domain", captured_summaries[1][1])
            self.assertEqual(working.agent_states.get("browser"), "idle")
        finally:
            import os
            for f in ["test_stm_ctx.json", "test_wm_ctx.json", "test_ltm_ctx.json"]:
                if os.path.exists(f):
                    os.remove(f)

    def test_mcp_manager_and_tool_manager_rea_routing(self):
        import json
        import os
        import tempfile
        from unittest.mock import MagicMock, patch
        from sitara.tools.mcp_client import McpManager

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "mcp_config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({
                    "mcpServers": {
                        "rea": {"command": "node", "args": ["C:/example/rea-main/scripts/rea.mjs", "mcp"]}
                    }
                }, f)

            mgr = McpManager(config_path=cfg_path)
            fake_conn = MagicMock()
            fake_conn.list_tools.return_value = [
                {"name": "analyze-javascript-application", "description": "Analyze JS/Electron app"},
                {"name": "inspect-binary", "description": "Inspect native binary"},
            ]
            fake_conn.call_tool.return_value = {"status": "success", "tool": "analyze-javascript-application", "content": "ok"}
            mgr._servers["rea"] = fake_conn

            with patch("sitara.tools.mcp_client.McpManager.get_instance", return_value=mgr):
                tm = ToolManager()
                listed = tm.execute_tool("rea_list_tools", {"query": "javascript"})
                self.assertEqual(listed["status"], "success")
                self.assertEqual(listed["count"], 1)
                self.assertEqual(listed["tools"][0]["name"], "analyze-javascript-application")

                called = tm.execute_tool("rea_call", {"tool_name": "analyze-javascript-application", "arguments": {"path": "C:/app"}})
                self.assertEqual(called["status"], "success")
                self.assertEqual(called["content"], "ok")


if __name__ == "__main__":
    unittest.main()
