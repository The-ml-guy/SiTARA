import re
import threading

_MEMORY_LOCK = threading.RLock()
from pathlib import Path
from typing import Optional

from sitara.core.paths import MEMORY_DIR

_DEFAULT_USER_MD = (
    "# User Profile\n"
    "- Name: User\n"
    "- Preferences: Concise, direct answers.\n"
)

_DEFAULT_MEMORY_MD = (
    "# SiTARA Durable Memory\n"
    "- Runtime: Local-first PC agent with Morphic Web UI & Android remote bridge.\n"
)


class ProfileMemory:
    """
    Hermes-style durable plain-Markdown memory (USER.md & MEMORY.md).
    Stored in data/memory/ so preferences and facts persist across model swaps.
    """

    def __init__(self, memory_dir: Optional[Path] = None) -> None:
        base = Path(memory_dir) if memory_dir else MEMORY_DIR
        base.mkdir(parents=True, exist_ok=True)
        self.user_path = base / "USER.md"
        self.memory_path = base / "MEMORY.md"
        self._lock = _MEMORY_LOCK

        if not self.user_path.exists():
            self.user_path.write_text(_DEFAULT_USER_MD, encoding="utf-8")
        if not self.memory_path.exists():
            self.memory_path.write_text(_DEFAULT_MEMORY_MD, encoding="utf-8")

    def read_user_profile(self) -> str:
        with self._lock:
            return self.user_path.read_text(encoding="utf-8").strip()

    def read_memory(self) -> str:
        with self._lock:
            return self.memory_path.read_text(encoding="utf-8").strip()

    def remember(self, fact: str, to_user_profile: bool = False) -> None:
        cleaned = fact.strip()
        if not cleaned:
            return
        line = cleaned if cleaned.startswith("-") else f"- {cleaned}"
        target = self.user_path if to_user_profile else self.memory_path
        with self._lock:
            current = target.read_text(encoding="utf-8")
            if line in current.splitlines():
                return
            sep = "" if current.endswith("\n") else "\n"
            target.write_text(f"{current}{sep}{line}\n", encoding="utf-8")

    def search(self, query: str, limit: int = 5) -> list[str]:
        """Rank exact word matches, preferring recent entries on ties."""
        def terms(text):
            return set(re.findall(r"\w+", text.casefold())) - {
                "the", "a", "an", "about", "is", "are", "my", "what", "i", "me", "to", "for", "and", "of"
            }
        wanted = terms(query)
        lines = (self.read_user_profile() + "\n" + self.read_memory()).splitlines()
        scored = [(len(wanted & terms(line)), i, line) for i, line in enumerate(lines)
                  if line.startswith("- ")]
        return [line for score, _, line in sorted(scored, reverse=True) if score][:limit]

    def get_prompt_context(self, max_chars: int = 800, query: str = "") -> str:
        if query:
            hits = self.search(query)
            profile = self.read_user_profile().splitlines()
            return "\n".join(dict.fromkeys(hits + profile))[:max_chars]
        return (self.read_user_profile() + "\n\n" + self.read_memory())[:max_chars]
