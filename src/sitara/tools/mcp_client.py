import json
import logging
import subprocess
import threading
from typing import Any, Dict, List, Optional

from sitara.core.paths import CONFIG_DIR

logger = logging.getLogger("McpClient")


class McpServerConnection:
    """Thread-safe stdio JSON-RPC 2.0 client for a single MCP server subprocess."""

    def __init__(self, name: str, command: str, args: List[str], cwd: Optional[str] = None, env: Optional[Dict[str, str]] = None):
        self.name = name
        self.command = command
        self.args = args
        self.cwd = cwd
        self.env = env
        self._lock = threading.RLock()
        self._proc: Optional[subprocess.Popen] = None
        self._req_id = 0
        self._initialized = False

    def _ensure_started(self) -> None:
        if self._proc is not None and self._proc.poll() is None and self._initialized:
            return

        self.close()
        import os
        merged_env = os.environ.copy()
        if self.env:
            merged_env.update(self.env)

        logger.info(f"[MCP:{self.name}] Starting server: {self.command} {' '.join(self.args)}")
        self._proc = subprocess.Popen(
            [self.command, *self.args],
            cwd=self.cwd or None,
            env=merged_env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._req_id = 0
        init_resp = self._send_request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "SiTARA-MCP-Client", "version": "0.2.0"},
            },
        )
        if "error" in init_resp:
            raise RuntimeError(f"MCP initialize failed for '{self.name}': {init_resp['error']}")

        self._send_notification("notifications/initialized")
        self._initialized = True
        logger.info(f"[MCP:{self.name}] Initialized successfully.")

    def _send_notification(self, method: str, params: Optional[Dict[str, Any]] = None) -> None:
        if not self._proc or not self._proc.stdin:
            return
        payload: Dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()

    def _send_request(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self._proc or not self._proc.stdin or not self._proc.stdout:
            raise RuntimeError(f"MCP server '{self.name}' process is not running.")

        self._req_id += 1
        req_id = self._req_id
        payload: Dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params

        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()

        while True:
            line = self._proc.stdout.readline()
            if not line:
                stderr_out = ""
                if self._proc.stderr:
                    try:
                        stderr_out = self._proc.stderr.read()
                    except Exception:
                        pass
                raise RuntimeError(f"MCP server '{self.name}' closed stdout. {stderr_out[:400]}".strip())
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == req_id:
                return msg

    def list_tools(self) -> List[Dict[str, Any]]:
        with self._lock:
            self._ensure_started()
            resp = self._send_request("tools/list", {})
            if "error" in resp:
                raise RuntimeError(str(resp["error"]))
            return resp.get("result", {}).get("tools", [])

    def call_tool(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with self._lock:
            self._ensure_started()
            resp = self._send_request(
                "tools/call",
                {"name": tool_name, "arguments": arguments or {}},
            )
            if "error" in resp:
                return {"status": "error", "message": str(resp["error"])}
            result = resp.get("result", {})
            is_error = bool(result.get("isError", False))
            content_items = result.get("content", [])
            texts = [c.get("text", "") for c in content_items if isinstance(c, dict) and c.get("text")]
            combined = "\n".join(texts) if texts else json.dumps(result)
            return {
                "status": "error" if is_error else "success",
                "tool": tool_name,
                "content": combined,
                "raw": result,
            }

    def close(self) -> None:
        self._initialized = False
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2.0)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None


class McpManager:
    """Singleton manager loading MCP servers from data/config/mcp_config.json."""

    _instance: Optional["McpManager"] = None
    _instance_lock = threading.Lock()

    def __init__(self, config_path: Optional[str] = None):
        self.config_path = config_path or str(CONFIG_DIR / "mcp_config.json")
        self._servers: Dict[str, McpServerConnection] = {}
        self._lock = threading.RLock()
        self.reload()

    @classmethod
    def get_instance(cls) -> "McpManager":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def reload(self) -> None:
        with self._lock:
            for conn in self._servers.values():
                conn.close()
            self._servers.clear()
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for name, cfg in data.get("mcpServers", {}).items():
                    cmd = cfg.get("command")
                    if not cmd:
                        continue
                    self._servers[name] = McpServerConnection(
                        name=name,
                        command=cmd,
                        args=list(cfg.get("args", [])),
                        cwd=cfg.get("cwd"),
                        env=cfg.get("env"),
                    )
            except FileNotFoundError:
                logger.warning(f"MCP config not found at {self.config_path}")
            except Exception as e:
                logger.error(f"Failed to load MCP config: {e}")

    def list_tools(self, server_name: str = "rea", query: str = "") -> Dict[str, Any]:
        conn = self._servers.get(server_name)
        if not conn:
            return {"status": "error", "message": f"MCP server '{server_name}' is not configured."}
        try:
            tools = conn.list_tools()
            q = query.strip().lower()
            if q:
                tools = [
                    t for t in tools
                    if q in t.get("name", "").lower() or q in t.get("description", "").lower()
                ]
            compact = [
                {"name": t.get("name"), "description": (t.get("description") or "")[:200]}
                for t in tools
            ]
            return {"status": "success", "server": server_name, "count": len(compact), "tools": compact}
        except Exception as e:
            return {"status": "error", "server": server_name, "message": str(e)}

    def call_tool(self, server_name: str, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        conn = self._servers.get(server_name)
        if not conn:
            return {"status": "error", "message": f"MCP server '{server_name}' is not configured."}
        try:
            return conn.call_tool(tool_name, arguments or {})
        except Exception as e:
            return {"status": "error", "server": server_name, "message": str(e)}
