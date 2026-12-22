import logging
from typing import Dict, Any
from sitara.llm.gemma_client import GemmaClient

from sitara.tools.tool_manager import ToolManager

logger = logging.getLogger("TesterAgent")

class TesterAgent:
    def __init__(self, gemma_client: GemmaClient, tool_manager: ToolManager):
        self.gemma_client = gemma_client
        self.tool_manager = tool_manager

    def test_code(self, task_desc: str, test_command: str) -> Dict[str, Any]:
        """Runs the validation command, grabs logs, and uses Gemma to analyze pass/fail status."""
        logger.info(f"Tester Agent running test command: {test_command}")
        
        # 1. Execute the command using terminal tool
        tool_res = self.tool_manager.execute_tool("run_terminal", {"command": test_command})
        
        return_code = tool_res.get("return_code", -1)
        stdout = tool_res.get("stdout", "")
        stderr = tool_res.get("stderr", "")
        run_logs = f"STDOUT:\n{stdout}\nSTDERR:\n{stderr}"

        passed = return_code == 0 and tool_res.get("status", "success") == "success"
        return {
            "status": "success" if passed else "failed",
            "return_code": return_code,
            "message": f"Exit code {return_code}. " + (stderr or stdout or tool_res.get("message", ""))[:1000],
            "logs": run_logs,
        }
