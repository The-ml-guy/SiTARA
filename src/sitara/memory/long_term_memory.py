import hashlib
import json
import os
import logging
import threading
from typing import Dict, List, Any, Optional

from sitara.core.paths import MEMORY_DIR
from sitara.memory.vector_store import VectorStore

logger = logging.getLogger("LongTermMemory")


def _stable_id(prefix: str, idx: int, text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{idx}_{digest}"


class LongTermMemory:
    def __init__(self, filepath: str = "", vector_store: Optional[VectorStore] = None):
        self.filepath = filepath or str(MEMORY_DIR / "long_term_memory.json")
        self._lock = threading.RLock()
        self.skills: List[Dict[str, Any]] = []
        self.failures: List[Dict[str, Any]] = []
        self.user_preferences: Dict[str, Any] = {}
        self.vector_store = vector_store or VectorStore()
        self.load()

    def load(self):
        with self._lock:
            if os.path.exists(self.filepath):
                try:
                    with open(self.filepath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        self.skills = data.get("skills", [])
                        self.failures = data.get("failures", [])
                        self.user_preferences = data.get("user_preferences", {})
                    self._sync_vector_index()
                except Exception as e:
                    logger.error(f"Error loading long term memory: {e}")

    def _sync_vector_index(self):
        """Indexes only missing skills and failures into the vector store, saving once at the end."""
        existing_skills = {d.get("id") for d in self.vector_store.collections.get("skills", [])}
        existing_failures = {d.get("id") for d in self.vector_store.collections.get("failures", [])}
        added = False

        for idx, skill in enumerate(self.skills):
            goal = skill.get("goal", "")
            if goal:
                doc_id = _stable_id("skill", idx, goal)
                if doc_id not in existing_skills:
                    self.vector_store.add(
                        collection="skills",
                        doc_id=doc_id,
                        text=goal,
                        metadata={"index": idx, "workflow": skill.get("workflow", [])},
                        save=False,
                    )
                    existing_skills.add(doc_id)
                    added = True

        for idx, fail in enumerate(self.failures):
            goal = fail.get("goal", "")
            err = fail.get("error", "")
            text = f"Goal: {goal} | Error: {err}"
            doc_id = _stable_id("failure", idx, text)
            if doc_id not in existing_failures:
                self.vector_store.add(
                    collection="failures",
                    doc_id=doc_id,
                    text=text,
                    metadata={"index": idx, "solution": fail.get("solution", "")},
                    save=False,
                )
                existing_failures.add(doc_id)
                added = True

        if added:
            self.vector_store.save()

    def save(self):
        with self._lock:
            try:
                dir_name = os.path.dirname(self.filepath)
                if dir_name:
                    os.makedirs(dir_name, exist_ok=True)
                tmp_path = f"{self.filepath}.tmp_{os.getpid()}_{threading.get_ident()}"
                with open(tmp_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "skills": self.skills,
                        "failures": self.failures,
                        "user_preferences": self.user_preferences
                    }, f, indent=2)
                os.replace(tmp_path, self.filepath)
            except Exception as e:
                logger.error(f"Error saving long term memory: {e}")

    def add_skill(self, goal: str, task_graph_summary: List[Dict[str, Any]]):
        """Saves a successfully executed task graph/workflow and vector-indexes it."""
        with self._lock:
            skill_entry = {
                "goal": goal,
                "workflow": task_graph_summary
            }
            self.skills.append(skill_entry)
            self.save()

            idx = len(self.skills) - 1
            self.vector_store.add(
                collection="skills",
                doc_id=_stable_id("skill", idx, goal),
                text=goal,
                metadata={"index": idx, "workflow": task_graph_summary}
            )

    def add_failure_log(self, goal: str, error_msg: str, solution_applied: str):
        """Saves failure reflection logs to learn from mistakes and vector-indexes it."""
        with self._lock:
            self.failures.append({
                "goal": goal,
                "error": error_msg,
                "solution": solution_applied
            })
            self.save()

            idx = len(self.failures) - 1
            text = f"Goal: {goal} | Error: {error_msg}"
            self.vector_store.add(
                collection="failures",
                doc_id=_stable_id("failure", idx, text),
                text=text,
                metadata={"index": idx, "solution": solution_applied}
            )

    def get_matching_skill(self, goal: str, min_score: float = 0.80) -> Optional[List[Dict[str, Any]]]:
        """
        Retrieves a past workflow matching the goal using strict exact match
        or high-confidence semantic vector similarity with entity consistency checks.
        """
        import re
        goal_lower = goal.lower().strip()
        
        # 1. Exact goal match only (avoiding loose substring matches)
        for skill in self.skills:
            s_goal = skill["goal"].lower().strip()
            if s_goal == goal_lower:
                return skill["workflow"]
                
        # 2. Semantic Vector Similarity Search with strict entity checking
        results = self.vector_store.search("skills", goal, top_k=3, min_score=min_score)
        if results:
            # Extract key entities from query (file extensions and locations)
            exts_in_query = set(re.findall(r"\.(?:html|py|txt|json|md|js|css|csv|xml|yaml|yml|bat|ps1)\b", goal_lower))
            drives_in_query = set(re.findall(r"\b(?:[a-z]\s*drive|[a-z]:|desktop|downloads|documents)\b", goal_lower))

            for match in results:
                match_text = match["text"].lower()
                exts_in_match = set(re.findall(r"\.(?:html|py|txt|json|md|js|css|csv|xml|yaml|yml|bat|ps1)\b", match_text))
                drives_in_match = set(re.findall(r"\b(?:[a-z]\s*drive|[a-z]:|desktop|downloads|documents)\b", match_text))

                # Disqualify if file extensions conflict (e.g. .txt vs .html)
                if exts_in_query and exts_in_match and exts_in_query != exts_in_match:
                    logger.debug(f"Skill rejected due to extension mismatch: {exts_in_query} vs {exts_in_match}")
                    continue

                # Disqualify if drive/location conflicts (e.g. F drive vs Desktop)
                if drives_in_query and drives_in_match and drives_in_query != drives_in_match:
                    logger.debug(f"Skill rejected due to location mismatch: {drives_in_query} vs {drives_in_match}")
                    continue

                logger.info(f"Semantic skill match found (score {match['score']:.3f}): '{match['text']}' for query '{goal}'")
                return match["metadata"].get("workflow")
            
        return None

    def search_skills(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Semantic search over all learned skills."""
        return self.vector_store.search("skills", query, top_k=top_k, min_score=0.25)

    def search_failures(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Semantic search over past failure solutions."""
        return self.vector_store.search("failures", query, top_k=top_k, min_score=0.25)

    def get_summary(self) -> str:
        vec_stats = self.vector_store.get_stats()
        return (
            f"Skills Learned: {len(self.skills)} recorded workflows.\n"
            f"Failures Logged: {len(self.failures)} records.\n"
            f"Vector Index Collections: {vec_stats.get('collections', {})}\n"
            f"User Preferences: {json.dumps(self.user_preferences)}"
        )

