import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("DecisionEngine")

_TOOL_CAPABILITIES: Dict[str, List[str]] = {
    "write_file": ["write", "create", "save", "file", "script", "code"],
    "read_file": ["read", "inspect", "view", "open file", "cat"],
    "search_files": ["find file", "search file", "locate", "directory"],
    "run_terminal": ["run", "execute", "compile", "test", "pytest", "pip", "terminal", "command"],
    "browser_navigate": ["browse", "website", "url", "tab", "huggingface", "open site"],
    "web_search": ["search", "google", "lookup", "latest", "news"],
    "screenshot": ["screenshot", "screen", "capture", "see", "display"],
    "ocr_search": ["ocr", "text on screen", "click", "ui element"],
}


class DecisionEngine:
    @staticmethod
    def select_optimal_tool(tool_choices: List[Dict[str, Any]], context: str) -> Dict[str, Any]:
        """Ranks candidate tools by capability keyword overlap against the current subtask context."""
        if not tool_choices:
            return {}

        context_lower = context.lower()
        best_choice = tool_choices[0]
        best_score = -1

        for choice in tool_choices:
            name = str(choice.get("name", "")).lower()
            caps = _TOOL_CAPABILITIES.get(name, [])
            score = sum(2 for kw in caps if kw in context_lower)
            if name and name in context_lower:
                score += 3
            if score > best_score:
                best_score = score
                best_choice = choice

        logger.info(
            f"DecisionEngine selected '{best_choice.get('name')}' (score={best_score}) from {len(tool_choices)} options."
        )
        return best_choice

    @staticmethod
    def classify_intent_llm(gemma_client: Any, goal: str) -> Optional[str]:
        """
        Uses a fast structured LLM call to disambiguate borderline prompts into:
        'chat' | 'browser_search' | 'os_task'. Returns None if unavailable.
        """
        if gemma_client is None or not getattr(gemma_client, "model", ""):
            return None
        try:
            prompt = (
                "Classify the user message into exactly one intent:\n"
                "- 'chat': conversation, explanation, translation, or general Q&A\n"
                "- 'browser_search': opening a browser tab or searching a website\n"
                "- 'os_task': creating/editing local files, running code/commands, or automating apps\n"
                f"Message: {goal}\n"
                'Return JSON: {"intent": "chat" | "browser_search" | "os_task"}'
            )
            res = gemma_client.generate_structured(prompt, {"intent": "string"})
            intent = str((res or {}).get("intent", "")).strip().lower()
            if intent in {"chat", "browser_search", "os_task"}:
                return intent
        except Exception as e:
            logger.debug(f"LLM intent classification skipped: {e}")
        return None
