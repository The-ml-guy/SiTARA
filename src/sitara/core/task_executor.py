import logging
from typing import Dict, Any

from sitara.workflows.task_graph import TaskNode
from sitara.agents.developer_agent import DeveloperAgent
from sitara.agents.tester_agent import TesterAgent
from sitara.agents.ui_agent import UiAgent
from sitara.agents.browser_agent import BrowserAgent
from typing import Optional

logger = logging.getLogger("TaskExecutor")

class TaskExecutor:
    def __init__(self, developer: DeveloperAgent, tester: TesterAgent, ui: UiAgent, browser: Optional[BrowserAgent] = None):
        self.developer = developer
        self.tester = tester
        self.ui = ui
        self.browser = browser

    def stop(self):
        """Signals agents to stop execution immediately."""
        if hasattr(self.developer, "stop_requested"):
            self.developer.stop_requested = True
        if self.ui and hasattr(self.ui, "stop_requested"):
            self.ui.stop_requested = True
        if self.browser and hasattr(self.browser, "stop_requested"):
            self.browser.stop_requested = True

    def execute(self, node: TaskNode, working_mem_summary: str, last_error: str = "") -> Dict[str, Any]:
        """Routes task execution to the assigned agent."""
        logger.info(f"Executing subtask {node.id} with agent {node.agent}: {node.description}")
        
        if node.agent == "developer":
            return self.developer.execute_subtask(node.description, working_mem_summary, last_error)
        elif node.agent == "tester":
            import sys
            import re
            from pathlib import Path
            from sitara.tools.file_tools import FileTools

            desc = node.description
            paths = re.findall(r'["\x60]([^"\x60]+\.\w+)["\x60]|(?<!\S)((?:[A-Za-z]:)?[\w./\\-]+\.\w+)\b', desc)
            if len(paths) == 1:
                target = paths[0][0] or paths[0][1]
                if "/" not in target and "\\" not in target:
                    folder = re.search(r"\b(Desktop|Downloads)\b", desc, re.I)
                    if folder:
                        target = folder[1].title() + "/" + target
                path = Path(FileTools.resolve_path(target))
                if re.search(r"\bexists?\b|existence", desc, re.I):
                    if not path.is_file():
                        return {"status": "failed", "message": f"Missing file: {path}"}
                    if not re.search(r"\b(content|contains|valid|syntax|output|runs?|works?)\b", desc, re.I):
                        return {"status": "success", "message": f"File exists: {path}"}
                elif path.suffix.lower() == ".py" and re.search(r"\b(run|execute|test)\b", desc, re.I):
                    if not re.search(r'["%!\r\n]', str(path)):
                        return self.tester.test_code(desc, f'"{sys.executable}" "{path}"')
            return {"status": "failed", "message": f"No supported verification for: {desc}"}
        elif node.agent == "ui":
            import re
            if re.search(r"\b(layout|flutter|ui_layout_config|theme|widget)\b", node.description, re.I):
                return self.ui.coordinate_ui_task(node.description, working_mem_summary)
            return self.ui.execute_desktop_task(node.description, working_mem_summary, last_error)
        elif node.agent == "browser":
            if not self.browser:
                return {"status": "error", "message": "BrowserAgent not configured in TaskExecutor."}
            return self.browser.execute_browser_task(node.description, working_mem_summary, last_error)
        else:
            return {"status": "error", "message": f"Unsupported agent type: {node.agent}"}
