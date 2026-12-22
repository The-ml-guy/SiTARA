import json
import os
import threading
from typing import Dict, Any

from sitara.core.paths import MEMORY_DIR


class WorkingMemory:
    def __init__(self, filepath: str = ""):
        self.filepath = filepath or str(MEMORY_DIR / "working_memory.json")
        self._lock = threading.RLock()
        self.current_goal: str = ""
        self.active_task_id: str = ""
        self.variables: Dict[str, Any] = {}
        self.agent_states: Dict[str, str] = {
            "orchestrator": "idle",
            "developer": "idle",
            "tester": "idle",
            "ui": "idle",
            "browser": "idle"
        }
        self.load()

    def load(self):
        with self._lock:
            if os.path.exists(self.filepath):
                try:
                    with open(self.filepath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        self.current_goal = data.get("current_goal", "")
                        self.active_task_id = data.get("active_task_id", "")
                        self.variables = data.get("variables", {})
                        self.agent_states = data.get("agent_states", self.agent_states)
                except Exception:
                    pass

    def save(self):
        with self._lock:
            try:
                dir_name = os.path.dirname(self.filepath)
                if dir_name:
                    os.makedirs(dir_name, exist_ok=True)
                tmp_path = f"{self.filepath}.tmp_{os.getpid()}_{threading.get_ident()}"
                with open(tmp_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "current_goal": self.current_goal,
                        "active_task_id": self.active_task_id,
                        "variables": self.variables,
                        "agent_states": self.agent_states
                    }, f, indent=2)
                os.replace(tmp_path, self.filepath)
            except Exception as e:
                print(f"Error saving working memory: {e}")

    def update_variable(self, key: str, value: Any):
        with self._lock:
            self.variables[key] = value
            self.save()

    def get_variable(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self.variables.get(key, default)

    def set_agent_state(self, agent: str, state: str):
        with self._lock:
            if agent in self.agent_states and self.agent_states[agent] != state:
                self.agent_states[agent] = state
                self.save()

    def get_summary(self) -> str:
        with self._lock:
            return (
                f"Current Goal: {self.current_goal}\n"
                f"Active Subtask ID: {self.active_task_id}\n"
                f"Agent States: {json.dumps(self.agent_states)}\n"
                f"Variables Tracked: {json.dumps(self.variables)}"
            )

    def clear(self):
        with self._lock:
            self.current_goal = ""
            self.active_task_id = ""
            self.variables = {}
            self.agent_states = {k: "idle" for k in self.agent_states}
            self.save()
