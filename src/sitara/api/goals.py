import json
from typing import Dict
from fastapi import APIRouter, HTTPException, Request, Response
from sitara.core import browser_captures
from fastapi.responses import StreamingResponse

from sitara.core.approval import ApprovalManager
from sitara.core.runtime import SiTaraRuntime
from sitara.core.orchestrator_agent import NO_ANSWER

router = APIRouter(tags=["goals"])


@router.get("/browser-capture/{key}")
def get_browser_capture(key: str, request: Request):
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=403, detail="Local dashboard only")
    png = browser_captures.read(key)
    if png is None:
        raise HTTPException(status_code=404, detail="Capture expired")
    return Response(png, media_type="image/png", headers={
        "Cache-Control": "private, no-store", "Cross-Origin-Resource-Policy": "same-origin"
    })


@router.post("/stop")
@router.post("/goal/stop")
def stop_goal():
    """Stops all active execution, clears goal, and silences TTS audio."""
    return SiTaraRuntime.get_instance().stop_all_execution()


@router.post("/stream")
def stream_goal(payload: Dict[str, str]):
    """Streams chat responses token-by-token directly to the UI using Server-Sent Events (SSE)."""
    rt = SiTaraRuntime.get_instance()
    goal = payload.get("goal", "").strip()
    if not goal:
        raise HTTPException(status_code=400, detail="Goal cannot be empty")

    if rt.is_stop_phrase(goal):
        rt.stop_all_execution()

        def stop_gen():
            yield f"data: {json.dumps({'type': 'token', 'content': 'Stopped.'})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'content': ''})}\n\n"

        return StreamingResponse(stop_gen(), media_type="text/event-stream")

    reply = rt.answer_question(goal)
    if reply:
        def answer_gen():
            yield f"data: {json.dumps({'type': 'token', 'content': reply})}\n\n"
            yield 'data: {"type":"done","content":""}\n\n'
        return StreamingResponse(answer_gen(), media_type="text/event-stream")

    direct_tool_res = rt.orchestrator._check_direct_tools(goal)
    if direct_tool_res:
        if direct_tool_res.get("status") == "waiting_for_input":
            busy = rt.try_start_background_goal(goal)
            if busy:
                direct_tool_res = {"status": "busy", "message": f"Currently executing goal: {busy}"}
        msg = direct_tool_res.get("message", "Action completed.")
        rt.orchestrator.short_term.add_message("user", goal)
        rt.orchestrator.short_term.add_message("assistant", msg)
        rt.orchestrator.log(f"Direct tool execution: '{goal}' -> {msg}")
        rt.orchestrator._reset_agent_states()
        rt.maybe_speak(msg)

        def direct_gen():
            yield f"data: {json.dumps({'type': 'token', 'content': msg, 'status': direct_tool_res.get('status')})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'content': ''})}\n\n"

        return StreamingResponse(direct_gen(), media_type="text/event-stream")

    is_conv, static_reply = rt.orchestrator._is_conversational(goal)
    if is_conv:
        if static_reply:
            def static_gen():
                rt.orchestrator.short_term.add_message("user", goal)
                rt.orchestrator.short_term.add_message("assistant", static_reply)
                rt.orchestrator.log(f"Conversational message: '{goal}' -> Replied directly.")
                rt.orchestrator._reset_agent_states()
                rt.maybe_speak(static_reply)
                yield f"data: {json.dumps({'type': 'token', 'content': static_reply})}\n\n"
                yield f"data: {json.dumps({'type': 'done', 'content': ''})}\n\n"

            return StreamingResponse(static_gen(), media_type="text/event-stream")

        def stream_tokens_gen():
            rt.orchestrator.short_term.add_message("user", goal)
            full_reply = []
            for token in rt.orchestrator.stream_conversational(goal):
                full_reply.append(token)
                yield f"data: {json.dumps({'type': 'token', 'content': token})}\n\n"

            complete_text = "".join(full_reply).strip()
            if not complete_text:
                message = "The selected model returned no answer. Check its connection in Settings."
                yield f"data: {json.dumps({'type': 'token', 'content': message, 'status': 'error'})}\n\n"
            if complete_text:
                rt.orchestrator.short_term.add_message("assistant", complete_text)
                rt.orchestrator.log(f"Conversational stream: '{goal}' -> Completed.")
                rt.maybe_speak(complete_text)

            yield f"data: {json.dumps({'type': 'done', 'content': ''})}\n\n"

        return StreamingResponse(stream_tokens_gen(), media_type="text/event-stream")

    busy_goal = rt.try_start_background_goal(goal)
    if busy_goal:
        def busy_gen():
            yield f"data: {json.dumps({'type': 'busy', 'content': f'Currently executing goal: {busy_goal}'})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'content': ''})}\n\n"

        return StreamingResponse(busy_gen(), media_type="text/event-stream")

    def agent_gen():
        start_msg = f"On it. Starting autonomous task: {goal}"
        yield f"data: {json.dumps({'type': 'token', 'content': start_msg})}\n\n"
        yield f"data: {json.dumps({'type': 'done', 'content': ''})}\n\n"

    return StreamingResponse(agent_gen(), media_type="text/event-stream")


@router.post("/goal/question/{request_id}")
def answer_question(request_id: str, payload: Dict[str, str]):
    picker = SiTaraRuntime.get_instance().questions
    if payload.get("action") == "cancel":
        answer = None
    elif payload.get("action") == "continue" and payload.get("answer"):
        answer = payload["answer"]
    else:
        raise HTTPException(400, "Answer the question or cancel.")
    if not picker.resolve(request_id, answer):
        raise HTTPException(409, "Request closed or invalid answer.")
    return {"status": "resuming" if answer else "cancelled"}


@router.post("/goal")
def start_goal(payload: Dict[str, str]):
    """Submits a new high-level goal to the orchestrator agent loop."""
    rt = SiTaraRuntime.get_instance()
    goal = payload.get("goal", "").strip()
    if not goal:
        raise HTTPException(status_code=400, detail="Goal cannot be empty")

    if rt.is_stop_phrase(goal):
        return rt.stop_all_execution()

    reply = rt.answer_question(goal)
    if reply:
        return {"status": "success", "message": reply}

    direct_tool_res = rt.orchestrator._check_direct_tools(goal)
    if direct_tool_res:
        if direct_tool_res.get("status") == "waiting_for_input":
            busy = rt.try_start_background_goal(goal)
            return {"status": "busy", "message": busy} if busy else direct_tool_res
        msg = direct_tool_res.get("message", "Action completed.")
        rt.orchestrator.short_term.add_message("user", goal)
        rt.orchestrator.short_term.add_message("assistant", msg)
        rt.orchestrator.log(f"Direct tool execution: '{goal}' -> {msg}")
        rt.orchestrator._reset_agent_states()
        rt.maybe_speak(msg)
        return {"status": direct_tool_res.get("status", "error"), "message": msg}

    is_conv, direct_reply = rt.orchestrator._handle_conversational(goal)
    if is_conv:
        rt.orchestrator.short_term.add_message("user", goal)
        rt.orchestrator.short_term.add_message("assistant", direct_reply)
        rt.orchestrator.log(f"Conversational message: '{goal}' -> Replied directly.")
        rt.orchestrator._reset_agent_states()
        rt.maybe_speak(direct_reply)
        return {"status": "error" if not direct_reply or direct_reply == NO_ANSWER else "success",
                "message": direct_reply}

    busy_goal = rt.try_start_background_goal(goal)
    if busy_goal:
        return {"status": "busy", "message": f"Currently executing goal: {busy_goal}"}

    return {"status": "started", "message": f"Started task execution for: {goal}"}


@router.get("/status")
def get_status():
    """Returns telemetry details for the Flutter / Web Dashboard."""
    rt = SiTaraRuntime.get_instance()
    return {
        "active_goal": rt.active_goal,
        "browser_capture": browser_captures.latest(),
        "pending_question": rt.questions.snapshot(),
        "agent_states": rt.working.agent_states,
        "current_task_id": rt.working.active_task_id,
        "task_graph": rt.orchestrator.task_graph.to_dict(),
        "memory": {
            "short_term": rt.short_term.get_messages(),
            "working": rt.working.variables,
            "long_term": {
                "skills_count": len(rt.long_term.skills),
                "failures_count": len(rt.long_term.failures),
                "vector_stats": rt.long_term.vector_store.get_stats(),
            },
        },
        "voice": rt.voice_manager.get_status(),
        "llm": {
            "provider": rt.gemma_client.provider,
            "model": rt.gemma_client.model,
            "base_url": rt.gemma_client.base_url,
        },
        "logs": rt.orchestrator.logs,
        "tool_logs": rt.tool_manager.get_logs()[-20:],
        "pending_approvals": ApprovalManager.get_instance().list_pending(),
    }
