import os
import shutil
from typing import Dict, Any, List

class FileTools:
    @staticmethod
    def get_downloads_dir() -> str:
        """Returns the current user's Windows Downloads directory."""
        user_profile = os.environ.get("USERPROFILE", os.path.expanduser("~"))
        return os.path.abspath(os.getenv("SITARA_DOWNLOADS_DIR") or os.path.join(user_profile, "Downloads"))

    @staticmethod
    def resolve_path(filepath: str) -> str:
        """Resolves the filepath, mapping relative 'Desktop'/'Downloads' and 'C:\\Desktop' paths to actual user folders."""
        if not filepath:
            return filepath
        
        user_profile = os.environ.get("USERPROFILE", os.path.expanduser("~"))
        real_desktop = os.path.join(user_profile, "Desktop")
        real_downloads = FileTools.get_downloads_dir()
        
        # Standardize and strip quotes/leading relative indicators
        cleaned = filepath.strip().strip('"').strip("'")
        if cleaned.startswith("./") or cleaned.startswith(".\\"):
            cleaned = cleaned[2:]
            
        normalized = cleaned.replace("\\", "/")
        
        # Handle "F drive/..." or "F drive" or "in F drive"
        import re
        drive_match = re.match(r"^(?:in\s+|on\s+)?([a-zA-Z])\s*drive[/\\]?(.*)$", normalized, re.IGNORECASE)
        if drive_match:
            drive_letter = drive_match.group(1).upper()
            subpath = drive_match.group(2).lstrip("/\\")
            drive_root = f"{drive_letter}:/"
            return os.path.abspath(os.path.join(drive_root, subpath)) if subpath else os.path.abspath(drive_root)

        # Handle ~ / ~/Desktop / ~/Downloads
        if normalized.startswith("~/Desktop") or normalized.startswith("~\\Desktop"):
            subpath = normalized[len("~/Desktop"):].lstrip("/\\")
            return os.path.abspath(os.path.join(real_desktop, subpath)) if subpath else real_desktop
        elif normalized.startswith("~/Downloads") or normalized.startswith("~\\Downloads"):
            subpath = normalized[len("~/Downloads"):].lstrip("/\\")
            return os.path.abspath(os.path.join(real_downloads, subpath)) if subpath else real_downloads
        elif normalized == "~":
            return user_profile

        # Handle C:/Desktop/... or /Desktop/... or Downloads/... (common LLM relative/root paths)
        lower_norm = normalized.lower()
        if lower_norm.startswith("c:/desktop") or lower_norm.startswith("/desktop") or lower_norm.startswith("desktop"):
            if lower_norm.startswith("c:/desktop"):
                subpath = normalized[len("c:/desktop"):].lstrip("/\\")
            elif lower_norm.startswith("/desktop"):
                subpath = normalized[len("/desktop"):].lstrip("/\\")
            else:
                subpath = normalized[len("desktop"):].lstrip("/\\")
            return os.path.abspath(os.path.join(real_desktop, subpath)) if subpath else real_desktop

        if lower_norm.startswith("c:/downloads") or lower_norm.startswith("/downloads") or lower_norm.startswith("downloads"):
            if lower_norm.startswith("c:/downloads"):
                subpath = normalized[len("c:/downloads"):].lstrip("/\\")
            elif lower_norm.startswith("/downloads"):
                subpath = normalized[len("/downloads"):].lstrip("/\\")
            else:
                subpath = normalized[len("downloads"):].lstrip("/\\")
            return os.path.abspath(os.path.join(real_downloads, subpath)) if subpath else real_downloads
                
        return os.path.abspath(os.path.expanduser(filepath))

    @staticmethod
    def read_file(filepath: str) -> Dict[str, Any]:
        """Reads content from a file."""
        filepath = FileTools.resolve_path(filepath)
        if not os.path.exists(filepath):
            return {"status": "error", "message": f"File does not exist: {filepath}"}
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            return {"status": "success", "content": content}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def write_file(filepath: str, content: str) -> Dict[str, Any]:
        """Creates or overwrites a file with content."""
        filepath = FileTools.resolve_path(filepath)
        try:
            # Ensure directories exist
            dir_name = os.path.dirname(filepath)
            if dir_name and not os.path.exists(dir_name):
                os.makedirs(dir_name, exist_ok=True)
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)
            return {"status": "success", "message": f"Successfully wrote to {filepath}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def search_files(directory: str, query: str) -> Dict[str, Any]:
        """Lists files matching query in a directory."""
        directory = FileTools.resolve_path(directory)
        if not os.path.exists(directory):
            return {"status": "error", "message": f"Directory not found: {directory}"}
        
        matches = []
        try:
            for root, dirs, files in os.walk(directory):
                for file in files:
                    if query.lower() in file.lower():
                        matches.append(os.path.join(root, file))
            return {"status": "success", "matches": matches[:50]}  # Limit to 50 results
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def list_files(directory: str = "downloads", limit: int = 100) -> Dict[str, Any]:
        """Lists files and folders in a directory sorted by most recently modified."""
        resolved = FileTools.resolve_path(directory)
        if not os.path.isdir(resolved):
            return {"status": "error", "message": f"Directory not found: {resolved}"}

        entries = []
        try:
            with os.scandir(resolved) as it:
                for entry in it:
                    try:
                        stat = entry.stat()
                        entries.append({
                            "name": entry.name,
                            "path": entry.path,
                            "is_dir": entry.is_dir(),
                            "size_bytes": 0 if entry.is_dir() else stat.st_size,
                            "modified_ts": stat.st_mtime,
                        })
                    except OSError:
                        continue
            entries.sort(key=lambda x: (not x["is_dir"], -x["modified_ts"]))
            return {"status": "success", "directory": resolved, "entries": entries[:limit]}
        except Exception as e:
            return {"status": "error", "message": str(e)}
