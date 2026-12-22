import os
import json
import logging
from typing import Dict, Any, Optional

from sitara.core.paths import CONFIG_DIR

logger = logging.getLogger("SettingsManager")

SETTINGS_FILE = str(CONFIG_DIR / "settings.json")

DEFAULT_SETTINGS: Dict[str, Any] = {
    "llm_provider": "lmstudio",               # gemini, groq, lmstudio, ollama
    "vertex_api_key": "",
    "vertex_model": "gemini-3.5-flash-lite",
    "gemini_api_key": os.environ.get("GEMINI_API_KEY", ""),
    "gemini_model": "gemini-3.5-flash-lite",
    "groq_api_key": os.environ.get("GROQ_API_KEY", ""),
    "groq_model": "llama-3.3-70b-versatile",
    "lmstudio_url": "http://localhost:1234/v1",
    "lmstudio_model": "",
    "ollama_url": "http://localhost:11434/v1",
    "ollama_model": "",
    "follow_up_seconds": 6.0,               # Active conversational follow-up window
    "continuous_conversation": True,        # Whether to wait 5-7s for user replies
    "fast_dialogue_mode": True,             # Short voice commands and overlapping local decoding
    "tts_engine": "piper",                  # piper or browser
    "tts_speed": 1.0,
    "wakeword_enabled": False,
    "wakeword_sensitivity": 0.30,
    "wakeword_model_path": "",              # Custom path or empty for auto-discovery
    "wakeword_phrase": "hey tara",
}

class SettingsManager:
    """
    Manages persistent system configuration across sessions.
    Saves to data/settings.json and syncs changes with GemmaClient and VoiceManager.
    """
    _instance: Optional["SettingsManager"] = None

    def __init__(self, filepath: str = SETTINGS_FILE):
        self.filepath = filepath
        self.settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.load()

    @classmethod
    def get_instance(cls) -> "SettingsManager":
        if cls._instance is None:
            cls._instance = SettingsManager()
        return cls._instance

    def load(self) -> Dict[str, Any]:
        """Loads settings from JSON file, falling back to defaults."""
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                    self.settings.update(saved)
                logger.info(f"Loaded settings from {self.filepath} (provider={self.settings.get('llm_provider')})")
            except Exception as e:
                logger.warning(f"Failed to load settings file: {e}. Using defaults.")
        else:
            self.save()
        return self.settings

    def save(self) -> bool:
        """Persists current settings to disk."""
        try:
            os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=2)
            logger.info("Settings saved successfully.")
            return True
        except Exception as e:
            logger.error(f"Failed to save settings: {e}")
            return False

    def update(self, new_settings: Dict[str, Any]) -> Dict[str, Any]:
        """Updates in-memory settings and saves to disk."""
        for k, v in new_settings.items():
            if v is not None:
                self.settings[k] = v
        self.save()
        return self.settings

    def get_safe_settings(self) -> Dict[str, Any]:
        """Returns settings with raw API keys stripped and masked previews included."""
        safe = dict(self.settings)
        if safe.get("vertex_api_key") or os.getenv("VERTEX_API_KEY"):
            safe["vertex_api_key_masked"] = "Vertex key configured"
        for name in list(safe):
            if name.endswith("_api_key") and name not in {"gemini_api_key", "groq_api_key"}:
                safe.pop(name)
        safe.pop("api_token", None)
        gemini_key = safe.pop("gemini_api_key", "") or ""
        groq_key = safe.pop("groq_api_key", "") or ""

        if gemini_key:
            safe["gemini_api_key_masked"] = gemini_key[:6] + "..." + gemini_key[-4:] if len(gemini_key) > 10 else "***"
            safe["has_gemini_key"] = True
        else:
            safe["gemini_api_key_masked"] = ""
            safe["has_gemini_key"] = False

        if groq_key:
            safe["groq_api_key_masked"] = groq_key[:6] + "..." + groq_key[-4:] if len(groq_key) > 10 else "***"
            safe["has_groq_key"] = True
        else:
            safe["groq_api_key_masked"] = ""
            safe["has_groq_key"] = False

        return safe
