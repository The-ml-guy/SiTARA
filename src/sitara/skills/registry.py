import os
import sys
import importlib.util
import inspect
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger("SkillRegistry")

LEARNED_DIR = os.path.join(os.path.dirname(__file__), "learned")
os.makedirs(LEARNED_DIR, exist_ok=True)


class SkillRegistry:
    """
    Hermes/OpenClaw-style Dynamic Skill Registry.
    Scans, hot-reloads, and executes Python skills written by the agent on-the-fly.
    """
    _skills: Dict[str, Dict[str, Any]] = {}
    _initialized: bool = False

    @classmethod
    def initialize(cls):
        """Scans the learned directory and registers all available Python skills."""
        cls._skills.clear()
        if not os.path.exists(LEARNED_DIR):
            os.makedirs(LEARNED_DIR, exist_ok=True)

        for filename in os.listdir(LEARNED_DIR):
            full_path = os.path.join(LEARNED_DIR, filename)
            if filename.endswith(".py") and not filename.startswith("__"):
                skill_name = filename[:-3]
                cls._load_skill_file(skill_name, full_path)
            elif filename.endswith(".md") and filename.upper() != "README.MD":
                skill_name = filename[:-3].lower()
                cls._load_markdown_skill(skill_name, full_path)
            elif os.path.isdir(full_path):
                skill_md = os.path.join(full_path, "SKILL.md")
                if os.path.isfile(skill_md):
                    cls._load_markdown_skill(filename.lower(), skill_md)

        cls._initialized = True
        logger.info(f"SkillRegistry initialized. Loaded {len(cls._skills)} skills from {LEARNED_DIR}")

    @classmethod
    def _load_skill_file(cls, name: str, file_path: str) -> bool:
        """Dynamically imports a Python skill module and extracts metadata."""
        try:
            spec = importlib.util.spec_from_file_location(f"sitara.skills.learned.{name}", file_path)
            if spec is None or spec.loader is None:
                return False
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            # Look for run or execute function
            entrypoint = getattr(mod, "run", None) or getattr(mod, "execute", None) or getattr(mod, "main", None)
            if not callable(entrypoint):
                logger.warning(f"Skill '{name}' in {file_path} does not export a callable 'run', 'execute', or 'main'.")
                return False

            doc = getattr(mod, "DESCRIPTION", None) or inspect.getdoc(mod) or inspect.getdoc(entrypoint) or f"Dynamic skill: {name}"
            params = getattr(mod, "PARAMETERS", None) or {}

            cls._skills[name] = {
                "name": name,
                "file_path": file_path,
                "module": mod,
                "entrypoint": entrypoint,
                "description": doc.strip(),
                "parameters": params,
            }
            logger.info(f"Registered learned skill: '{name}'")
            return True
        except Exception as e:
            logger.error(f"Failed to load skill '{name}' from {file_path}: {e}")
            return False

    @classmethod
    def _load_markdown_skill(cls, name: str, file_path: str) -> bool:
        """Loads a Hermes-style SKILL.md procedure skill with progressive disclosure."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            doc = f"Markdown skill: {name}"
            body = content
            if content.startswith("---"):
                parts = content.split("---", 2)
                if len(parts) == 3:
                    frontmatter, body = parts[1], parts[2].strip()
                    for line in frontmatter.splitlines():
                        if line.lower().startswith("description:"):
                            doc = line.split(":", 1)[1].strip().strip('"').strip("'")
                        elif line.lower().startswith("name:"):
                            parsed_name = line.split(":", 1)[1].strip().strip('"').strip("'")
                            if parsed_name:
                                name = parsed_name.lower()

            cls._skills[name] = {
                "name": name,
                "kind": "markdown",
                "file_path": file_path,
                "module": None,
                "entrypoint": None,
                "instructions": body,
                "description": doc,
                "parameters": {},
            }
            logger.info(f"Registered Markdown SKILL.md: '{name}'")
            return True
        except Exception as e:
            logger.error(f"Failed to load Markdown skill '{name}' from {file_path}: {e}")
            return False

    @classmethod
    def has_skill(cls, name: str) -> bool:
        if not cls._initialized:
            cls.initialize()
        return name in cls._skills

    @classmethod
    def get_skill(cls, name: str) -> Optional[Dict[str, Any]]:
        if not cls._initialized:
            cls.initialize()
        return cls._skills.get(name)

    @classmethod
    def list_skills(cls) -> List[Dict[str, Any]]:
        if not cls._initialized:
            cls.initialize()
        return [
            {
                "name": s["name"],
                "description": s["description"],
                "parameters": s["parameters"],
                "file_path": s["file_path"],
            }
            for s in cls._skills.values()
        ]

    @classmethod
    def execute_skill(cls, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Executes a registered skill with the provided argument dictionary."""
        if not cls._initialized:
            cls.initialize()

        skill = cls._skills.get(name)
        if not skill:
            return {"status": "error", "message": f"Skill '{name}' is not registered."}

        if skill.get("kind") == "markdown":
            return {
                "status": "success",
                "kind": "markdown",
                "name": name,
                "instructions": skill.get("instructions", ""),
            }

        entrypoint = skill["entrypoint"]
        try:
            # Check function signature
            sig = inspect.signature(entrypoint)
            if len(sig.parameters) == 1 and next(iter(sig.parameters.values())).annotation in [dict, Dict[str, Any]]:
                output = entrypoint(args)
            elif len(sig.parameters) == 0:
                output = entrypoint()
            else:
                # Unpack matching kwargs
                matching_kwargs = {k: v for k, v in args.items() if k in sig.parameters}
                output = entrypoint(**matching_kwargs)

            if isinstance(output, dict):
                if "status" not in output:
                    output["status"] = "success"
                return output
            return {"status": "success", "result": output}
        except Exception as e:
            logger.exception(f"Execution error in skill '{name}': {e}")
            return {"status": "error", "message": f"Error running skill '{name}': {str(e)}"}

    @classmethod
    def save_skill(cls, name: str, code: str, description: str = "", parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Hermes-style continuous learning: saves new Python code to skills/learned/
        and hot-reloads it immediately.
        """
        # Sanitize name
        safe_name = "".join(c if c.isalnum() or c == "_" else "_" for c in name).strip("_").lower()
        if not safe_name:
            return {"status": "error", "message": "Invalid skill name."}

        file_path = os.path.join(LEARNED_DIR, f"{safe_name}.py")

        # Basic syntax validation before saving
        try:
            compile(code, file_path, "exec")
        except SyntaxError as e:
            return {"status": "error", "message": f"Syntax error in skill code: {e}"}

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(code)

            success = cls._load_skill_file(safe_name, file_path)
            if success:
                logger.info(f"✨ Successfully synthesized and hot-loaded new skill: '{safe_name}'")
                return {
                    "status": "success",
                    "skill": safe_name,
                    "file_path": file_path,
                    "message": f"Skill '{safe_name}' saved and ready for execution."
                }
            return {"status": "error", "message": f"Skill saved to disk but failed loading entrypoint."}
        except Exception as e:
            logger.error(f"Failed to save skill '{safe_name}': {e}")
            return {"status": "error", "message": str(e)}

    @classmethod
    def delete_skill(cls, name: str) -> bool:
        """Deletes a skill from disk and unregisters it."""
        if not cls._initialized:
            cls.initialize()

        skill = cls._skills.pop(name, None)
        if skill and os.path.exists(skill["file_path"]):
            try:
                os.remove(skill["file_path"])
                logger.info(f"Deleted skill '{name}'")
                return True
            except Exception as e:
                logger.error(f"Error removing skill file: {e}")
        return False
