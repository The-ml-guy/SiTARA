import re
import subprocess
import os
import psutil
import pyperclip
from typing import Dict, Any

_DANGEROUS_PATTERNS = [
    re.compile(r"\bchrome\b|\b(?:start|Start-Process)\s+['\"]?https?://", re.I),
    re.compile(r"\bformat\s+[a-zA-Z]:", re.IGNORECASE),
    re.compile(r"\b(?:rm\s+-rf|del\s+/[sqf]+|rd\s+/[sq]+)\s+['\"]?(?:[a-zA-Z]:\\?$|/+$|\*)", re.IGNORECASE),
    re.compile(r"\bRemove-Item\b.*\s-Recurse\b.*\s(?:[a-zA-Z]:\\?['\"]?\s*$|/\s*$)", re.IGNORECASE),
    re.compile(r"\b(?:bcdedit|diskpart|cipher\s+/w)\b", re.IGNORECASE),
]


class WindowsTools:
    @staticmethod
    def is_admin() -> bool:
        """Checks whether the current process has Administrator privileges."""
        try:
            import ctypes
            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            return False

    @staticmethod
    def _is_dangerous_command(command: str) -> bool:
        return any(p.search(command) for p in _DANGEROUS_PATTERNS)

    @staticmethod
    def run_terminal(command: str, timeout: float = 30.0, as_admin: bool = False) -> Dict[str, Any]:
        """Runs a powershell command (optionally elevated as Administrator) and returns output, errors, and return code."""
        if WindowsTools._is_dangerous_command(command):
            return {
                "status": "blocked",
                "return_code": -1,
                "stdout": "",
                "stderr": "Blocked potentially destructive system command by safety policy."
            }
        try:
            if as_admin and not WindowsTools.is_admin():
                # Launch elevated PowerShell execution
                escaped_cmd = command.replace('"', '`"')
                elevated_cmd = f'Start-Process powershell -Verb RunAs -Wait -ArgumentList "-NoProfile -Command \\"{escaped_cmd}\\""'
                process = subprocess.Popen(
                    ["powershell.exe", "-Command", elevated_cmd],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    shell=False
                )
                stdout, stderr = process.communicate(timeout=timeout)
                return {
                    "status": "success" if process.returncode == 0 else "failed",
                    "return_code": process.returncode,
                    "stdout": stdout or "[Elevated Command Dispatched with Admin Privileges]",
                    "stderr": stderr
                }

            # Normal or already-elevated execution
            clean_cmd = command.strip()
            if clean_cmd and not clean_cmd.startswith("&") and (clean_cmd.startswith('"') or clean_cmd.startswith("'")):
                clean_cmd = f"& {clean_cmd}"

            process = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-Command", clean_cmd],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                shell=False
            )
            try:
                stdout, stderr = process.communicate(timeout=timeout)
                return {
                    "status": "success" if process.returncode == 0 else "failed",
                    "return_code": process.returncode,
                    "stdout": stdout,
                    "stderr": stderr
                }
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
                return {
                    "status": "failed",
                    "return_code": -1,
                    "stdout": stdout + "\n[COMMAND KILLED DUE TO TIMEOUT]",
                    "stderr": stderr
                }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def open_app(app_path_or_command: str) -> Dict[str, Any]:
        """Launches an application or runs a start command."""
        try:
            if re.search(r"\bchrome\b", app_path_or_command, re.I):
                return {"status": "blocked", "message": "Use isolated Chromium instead."}
            if app_path_or_command.lower().startswith(("https://", "http://")):
                from sitara.tools.browser_tools import BrowserTools
                return BrowserTools.open_url(app_path_or_command)
            # First try using start shell
            os.system(f'start "" "{app_path_or_command}"')
            return {"status": "success", "message": f"Successfully launched {app_path_or_command}"}
        except Exception as e:
            try:
                # Fallback to subprocess launch
                subprocess.Popen(app_path_or_command, shell=True)
                return {"status": "success", "message": f"Successfully launched via fallback {app_path_or_command}"}
            except Exception as ex:
                return {"status": "error", "message": f"Failed to launch: {ex}"}

    @staticmethod
    def close_app(process_name: str) -> Dict[str, Any]:
        """Finds and terminates processes by process name (e.g. 'chrome.exe')."""
        closed_count = 0
        try:
            for proc in psutil.process_iter(['pid', 'name']):
                if proc.info['name'] and 'chrome' not in proc.info['name'].lower() and process_name.lower() in proc.info['name'].lower():
                    proc.terminate()
                    closed_count += 1
            if closed_count > 0:
                return {"status": "success", "message": f"Closed {closed_count} instances of {process_name}"}
            else:
                return {"status": "failed", "message": f"No process named {process_name} was found running"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def clipboard_write(text: str) -> Dict[str, Any]:
        """Copies text to the system clipboard."""
        try:
            pyperclip.copy(text)
            return {"status": "success", "message": "Text copied to clipboard"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def clipboard_read() -> Dict[str, Any]:
        """Reads text from the system clipboard."""
        try:
            text = pyperclip.paste()
            return {"status": "success", "text": text}
        except Exception as e:
            return {"status": "error", "message": str(e)}
