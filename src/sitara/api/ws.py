import os
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from sitara.core.approval import ApprovalManager
from sitara.core.settings_manager import SettingsManager
from sitara.core.ws_bus import WebSocketBus

router = APIRouter(tags=["realtime-and-approvals"])


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if os.getenv("SITARA_TAILSCALE_IP") and (
            not websocket.client or websocket.client.host not in {"127.0.0.1", "::1"}):
        await websocket.close(code=1008)
        return
    if origin and (websocket.url.hostname not in {"localhost", "127.0.0.1", "::1"}
                   or origin != f"http://{websocket.url.netloc}"):
        await websocket.close(code=1008)
        return
    token = (
        os.environ.get("SITARA_API_TOKEN")
        or SettingsManager.get_instance().settings.get("api_token", "")
    ).strip()
    if token:
        client_host = websocket.client.host if websocket.client else ""
        if client_host not in {"127.0.0.1", "::1"}:
            qp_token = websocket.query_params.get("token", "")
            auth_hdr = websocket.headers.get("authorization", "")
            if qp_token != token and auth_hdr != f"Bearer {token}":
                await websocket.close(code=1008)
                return

    bus = WebSocketBus.get_instance()
    await bus.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        bus.disconnect(websocket)
    except Exception:
        bus.disconnect(websocket)


@router.get("/api/approvals")
def list_pending_approvals():
    return {"pending": ApprovalManager.get_instance().list_pending()}


@router.post("/api/approvals/{req_id}/approve")
def approve_action(req_id: str):
    if not ApprovalManager.get_instance().resolve(req_id, True):
        raise HTTPException(status_code=404, detail="Approval request not found or expired")
    return {"status": "approved", "id": req_id}


@router.post("/api/approvals/{req_id}/deny")
def deny_action(req_id: str):
    if not ApprovalManager.get_instance().resolve(req_id, False):
        raise HTTPException(status_code=404, detail="Approval request not found or expired")
    return {"status": "denied", "id": req_id}
