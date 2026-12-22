import json
import os
import threading
from typing import List, Dict, Optional

from sitara.core.paths import MEMORY_DIR
from sitara.memory.session_history import SessionHistoryStore


class ShortTermMemory:
    def __init__(self, filepath: str = "", archive_store: Optional[SessionHistoryStore] = None):
        self.filepath = filepath or str(MEMORY_DIR / "short_term_memory.json")
        self._lock = threading.RLock()
        self.history: List[Dict[str, str]] = []
        self._archive = archive_store
        self.load()

    def load(self):
        with self._lock:
            if os.path.exists(self.filepath):
                try:
                    with open(self.filepath, "r", encoding="utf-8") as f:
                        self.history = json.load(f)
                except Exception:
                    self.history = []

    def save(self):
        with self._lock:
            try:
                dir_name = os.path.dirname(self.filepath)
                if dir_name:
                    os.makedirs(dir_name, exist_ok=True)
                tmp_path = f"{self.filepath}.tmp_{os.getpid()}_{threading.get_ident()}"
                with open(tmp_path, "w", encoding="utf-8") as f:
                    json.dump(self.history, f, indent=2)
                os.replace(tmp_path, self.filepath)
            except Exception as e:
                print(f"Error saving short term memory: {e}")

    def add_message(self, role: str, content: str):
        with self._lock:
            self.history.append({"role": role, "content": content})
            # Keep only the last 10 messages in active context; older turns live in FTS5 history.db
            if len(self.history) > 10:
                self.history = self.history[-10:]
            self.save()
        try:
            store = self._archive or SessionHistoryStore.get_instance()
            store.add_message(role, content)
        except Exception:
            pass

    def get_messages(self) -> List[Dict[str, str]]:
        with self._lock:
            return list(self.history)

    def clear(self):
        with self._lock:
            self.history = []
            self.save()

    def get_summary(self) -> str:
        with self._lock:
            return "\n".join([f"{msg['role'].upper()}: {msg['content']}" for msg in self.history])
