"""Private Android API. Separate listener, session and routes from the desktop."""
import hashlib
import ipaddress
import logging
import os
import secrets
import threading
import time
from uuid import UUID

import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from sitara.api import files, vision, ws
from sitara.core.approval import ApprovalManager
from sitara.core.paths import DATA_DIR
from sitara.core.runtime import SiTaraRuntime

logger = logging.getLogger("PhoneBridge")
identity = DATA_DIR / "phone"
desktop = APIRouter(prefix="/api/phone")
server = None


class PhoneActivity:
    """Keep response counts in memory without retaining request or response contents."""
    def __init__(self, app, events):
        self.app = app
        self.events = events

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        status, size = 0, 0

        async def observe(message):
            nonlocal status, size
            await send(message)
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                size += len(message.get("body", b""))
                if message.get("more_body", False):
                    return
                route = getattr(scope.get("route"), "path", None)
                if not route or status in (401, 403):
                    return
                name = scope["method"] + " " + route
                self.events[name] = {
                    "count": self.events.get(name, {}).get("count", 0) + 1,
                    "last": int(time.time()), "status": status, "bytes": size,
                }

        await self.app(scope, receive, observe)


activity = {}


@desktop.get("/health")
def phone_health(request: Request):
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(403)
    jobs = SiTaraRuntime.get_instance().phone_results()
    return {"listening": bool(server and server.started), "paired": pairing.path.is_file(),
            "events": activity.copy(), "recent_results": [job["status"] for job in jobs]}


class Pairing:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.code = ""
        self.expires = 0
        self.attempts = 0

    def issue(self, commands=False):
        with self.lock:
            self.commands = commands
            self.code = f"{secrets.randbelow(100000000):08d}"
            self.expires = time.monotonic() + 120
            self.attempts = 5
            return self.code

    def claim(self, code):
        with self.lock:
            if not self.attempts or self.expires <= time.monotonic():
                raise HTTPException(401, "Request a new code on the laptop")
            self.attempts -= 1
            if not secrets.compare_digest(code, self.code):
                raise HTTPException(401, "Incorrect pairing code")
            # Bind the access level to the token digest so it cannot be upgraded by the client.
            token = ("agent." if self.commands else "files.") + secrets.token_urlsafe(32)
            temp = self.path.with_suffix(".tmp")
            temp.write_bytes(hashlib.sha256(token.encode()).digest())
            temp.replace(self.path)
            self.attempts = 0
            self.code = ""
            return token

    def valid(self, header):
        if not header.startswith("Bearer "):
            return False
        try:
            digest = self.path.read_bytes()
        except OSError:
            return False
        return secrets.compare_digest(hashlib.sha256(header[7:].encode()).digest(), digest)

    def revoke(self):
        with self.lock:
            self.path.unlink(missing_ok=True)
            self.attempts = 0
            self.code = ""


pairing = Pairing(identity / "session.sha256")


@desktop.post("/{action}")
def manage_phone(action: str, request: Request, commands: bool = False):
    if (not request.client or request.client.host != "127.0.0.1"
            or request.url.hostname not in {"localhost", "127.0.0.1"}
            or request.headers.get("origin") != str(request.base_url).rstrip("/")
            or request.headers.get("x-sitara-desktop") != "1"):
        raise HTTPException(403, "Use the laptop dashboard")
    if action == "revoke":
        pairing.revoke()
        return {"message": "Phone disconnected"}
    if action != "pair":
        raise HTTPException(404)
    if not server or not server.started:
        raise HTTPException(503, "Connect the laptop to Tailscale and restart SiTARA")
    return JSONResponse({"code": pairing.issue(commands)}, headers={"Cache-Control": "no-store"})


class PairRequest(BaseModel):
    code: str = Field(pattern=r"^[0-9]{8}$")


class PhoneTask(BaseModel):
    id: UUID
    goal: str = Field(min_length=1, max_length=4096)


def create_bridge(peer: str, sessions: Pairing = pairing, events=None):
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        if (not request.client or request.client.host != peer or request.url.scheme != "https"
                or "origin" in request.headers):
            return JSONResponse({"detail": "Private phone connection required"}, 403)
        if request.url.path != "/pair":
            header = request.headers.get("authorization", "")
            if not sessions.valid(header):
                return JSONResponse({"detail": "Pair your phone on the laptop"}, 401)
            if not header.startswith("Bearer agent.") and not (
                request.method == "GET" and request.url.path in {
                    "/api/files/downloads", "/api/files/downloads/download"
                }
            ):
                return JSONResponse({"detail": "Downloads only"}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.post("/pair")
    def pair(payload: PairRequest):
        return {"token": sessions.claim(payload.code)}

    @app.get("/status")
    def status():
        rt = SiTaraRuntime.get_instance()
        return {
            "active_goal": rt.active_goal if rt.active_phone_id else None,
            "agent_states": dict(rt.working.agent_states),
            "pending_approvals": ApprovalManager.get_instance().list_pending() if rt.active_phone_id else [],
            "llm": {"provider": rt.gemma_client.provider, "model": rt.gemma_client.model},
        }

    @app.post("/tasks")
    def submit(task: PhoneTask):
        goal = task.goal.strip()
        if not goal:
            raise HTTPException(422, "Empty command")
        rt = SiTaraRuntime.get_instance()
        if rt.is_stop_phrase(goal):
            return rt.stop_all_execution(phone_only=True)
        try:
            busy = rt.try_start_background_goal(goal, phone_id=str(task.id))
        except ValueError:
            raise HTTPException(409, "Task ID already used")
        if busy:
            raise HTTPException(409, "Laptop busy. Wait for the running task.")
        return {"id": str(task.id), "status": "accepted"}

    @app.get("/tasks")
    def tasks():
        return {"tasks": SiTaraRuntime.get_instance().phone_results()}

    @app.get("/tasks/{task_id}")
    def read_task(task_id: UUID):
        for job in SiTaraRuntime.get_instance().phone_results():
            if job["id"] == str(task_id):
                return job
        raise HTTPException(404, "Result expired or laptop restarted")

    @app.post("/stop")
    def stop():
        return SiTaraRuntime.get_instance().stop_all_execution(phone_only=True)

    @app.post("/api/approvals/{req_id}/{answer}")
    def resolve(req_id: str, answer: str):
        if not SiTaraRuntime.get_instance().active_phone_id or answer not in {"approve", "deny"}:
            raise HTTPException(404)
        return ws.approve_action(req_id) if answer == "approve" else ws.deny_action(req_id)

    app.include_router(files.router)
    app.add_api_route("/screenshot", vision.get_screenshot, methods=["GET"])
    app.add_middleware(PhoneActivity, events=events if events is not None else {})
    return app


def start_bridge():
    global server
    host, peer = os.getenv("SITARA_TAILSCALE_IP"), os.getenv("SITARA_PHONE_IP")
    if not host or not peer:
        return
    network = ipaddress.ip_network("100.64.0.0/10")
    if host == peer or any(ipaddress.ip_address(ip) not in network for ip in (host, peer)):
        raise ValueError("Expected separate Tailscale IPv4 addresses")
    config = uvicorn.Config(
        create_bridge(peer, events=activity), host=host, port=8443, proxy_headers=False, ws="none",
        lifespan="off", access_log=False, log_config=None, server_header=False,
        ssl_certfile=str(identity / "cert.pem"), ssl_keyfile=str(identity / "key.pem"),
    )
    config.load()
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, name="PhoneHTTPS", daemon=True).start()


def stop_bridge():
    if server:
        server.should_exit = True
