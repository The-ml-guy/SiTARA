import os
import unittest
from unittest.mock import MagicMock
from sitara.llm.gemma_client import GemmaClient
from sitara.memory.short_term_memory import ShortTermMemory
from sitara.memory.working_memory import WorkingMemory
from sitara.memory.long_term_memory import LongTermMemory
from sitara.tools.tool_manager import ToolManager
from sitara.workflows.task_graph import TaskGraph
from sitara.core.task_planner import TaskPlanner
from sitara.core.task_executor import TaskExecutor
from sitara.core.reflection_engine import ReflectionEngine
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.agents.developer_agent import DeveloperAgent
from sitara.agents.tester_agent import TesterAgent
from sitara.agents.ui_agent import UiAgent

class TestAgentFlow(unittest.TestCase):
    def setUp(self):
        # Create standard memory and tool managers
        self.short_term = ShortTermMemory("test_short_term.json")
        self.working = WorkingMemory("test_working.json")
        self.long_term = LongTermMemory("test_long_term.json")
        self.tool_manager = ToolManager()

        # Create mock GemmaClient
        self.gemma_client = MagicMock(spec=GemmaClient)

        # Initialize sub-agents
        self.developer = DeveloperAgent(self.gemma_client, self.tool_manager)
        self.tester = TesterAgent(self.gemma_client, self.tool_manager)
        self.ui_agent = UiAgent(self.gemma_client, self.tool_manager)

        # Initialize engines
        self.planner = TaskPlanner(self.gemma_client)
        self.executor = TaskExecutor(self.developer, self.tester, self.ui_agent)
        self.reflection = ReflectionEngine(self.gemma_client, self.long_term)

        # Initialize global Orchestrator
        self.orchestrator = OrchestratorAgent(
            gemma_client=self.gemma_client,
            short_term=self.short_term,
            working=self.working,
            long_term=self.long_term,
            planner=self.planner,
            executor=self.executor,
            reflection=self.reflection
        )

    def tearDown(self):
        import os
        for f in ["test_short_term.json", "test_working.json", "test_long_term.json", "ui_layout_config.json"]:
            if os.path.exists(f):
                os.remove(f)

    def test_planner_and_coordination_loop(self):
        # 1. Mock Gemma outputs for planner
        self.gemma_client.generate_structured.side_effect = [
            # First call (planner): returns task graph DAG
            {
                "tasks": [
                    {"id": "t1", "agent": "developer", "description": "Write a python file math_helper.py", "dependencies": []},
                    {"id": "t2", "agent": "tester", "description": "Run python math_helper.py", "dependencies": ["t1"]}
                ]
            },
            # Second call (developer agent execution decision): writes the math_helper file
            {
                "thought": "Writing helper script",
                "tool_call": {
                    "name": "write_file",
                    "args": {"path": "math_helper.py", "content": "print('Math helper verified')"}
                },
                "finished": False
            },
            # Third call (developer finishes)
            {
                "thought": "All code is ready",
                "tool_call": None,
                "finished": True
            },
            # Fourth call (tester agent logs validation analysis)
            {
                "thought": "Logs contain verified line. Test passed.",
                "status": "success",
                "error_analysis": "none",
                "suggested_fixes": ""
            }
        ]

        goal = "Create and test math helper script"
        res = self.orchestrator.run_goal(goal)
        
        # Verify success
        self.assertEqual(res["status"], "success")
        self.assertTrue(self.orchestrator.task_graph.is_complete())
        
        # Clean up files created during mock run
        if os.path.exists("math_helper.py"):
            os.remove("math_helper.py")

    def test_conversational_input(self):
        # Conversational input should return immediately with direct text and no planned tasks
        res = self.orchestrator.run_goal("hi")
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["message"], "Hello! How may I assist you today?")
        self.assertEqual(len(self.orchestrator.task_graph.nodes), 0)

        res_who = self.orchestrator.run_goal("who are you?")
        self.assertEqual(res_who["status"], "success")
        self.assertIn("SiTARA", res_who["message"])
        self.assertEqual(len(self.orchestrator.task_graph.nodes), 0)

    def test_youtube_playback_goal(self):
        # Media commands should be handled directly by direct tool execution
        from unittest.mock import patch
        with patch("sitara.tools.browser_tools.BrowserTools.play_youtube") as mock_play:
            mock_play.return_value = {
                "status": "success",
                "message": "[YouTube] Playing 'soulful hindi songs' on YouTube (https://www.youtube.com/watch?v=mock)",
            }
            res = self.orchestrator.run_goal("open youtube play hindi song")
        self.assertEqual(res["status"], "success")
        self.assertIn("YouTube", res["message"])
        self.assertIn("hindi song", res["message"].lower())
        mock_play.assert_called_once()

if __name__ == "__main__":
    import os
    unittest.main()
