"""Windows Desktop UI Agent combining UFO-style UIA control with Freefall-style Observe-Act streaming."""

import json
import logging
import re
import time
from typing import Any, Dict, List, Optional

from sitara.core.safety_guard import SafetyGuard
from sitara.llm.gemma_client import GemmaClient
from sitara.llm.prompt_router import PromptRouter
from sitara.core.task_questions import ASK_INSTRUCTION, requested_detail
from sitara.tools.tool_manager import ToolManager

logger = logging.getLogger("UiAgent")


def navigation_command(text: str) -> Optional[tuple[str, dict]]:
    """Only complete, single navigation commands qualify for local execution."""
    text = text.strip().rstrip(".!").strip()
    match = re.fullmatch(r"(?:please )?(?:press )?page (up|down)", text, re.I)
    if match:
        return "key_press", {"key": "page" + match[1].lower()}
    if re.fullmatch(r"(?:please )?inspect (?:the )?(?:active|current|foreground) window", text, re.I):
        return "ui_inspect", {"window": None, "max_elements": 60}
    match = re.fullmatch(
        r"(?:please )?(?:switch to|focus) (?:the )?([\w -]{1,64}?)(?: window)?", text, re.I
    )
    if match and not re.search(r"\b(and|then|after|before|if|or|unless|while)\b", match[1], re.I):
        return "windows_focus", {"target": match[1]}
    return None


_DESKTOP_ALLOWED_TOOLS = frozenset({
    "windows_list",
    "windows_focus",
    "ui_inspect",
    "ui_click",
    "ui_type",
    "key_press",
    "click_mouse",
    "move_mouse",
    "type_text",
    "open_app",
    "capture_window",
    "ocr_search",
})


def _format_uia_snapshot(snapshot: Dict[str, Any], limit: int = 45) -> str:
    if not isinstance(snapshot, dict) or snapshot.get("status") != "success":
        return str(snapshot.get("message", "Window inspection unavailable.")) if isinstance(snapshot, dict) else ""
    win = snapshot.get("window", {})
    title = win.get("title") or snapshot.get("active_window") or "Unknown"
    proc = win.get("process_name") or snapshot.get("process_name") or ""
    lines = [f"Window: '{title}' ({proc}) | Elements: {snapshot.get('element_count', 0)}"]
    for el in snapshot.get("elements", [])[:limit]:
        aid = f" id={el['automation_id']}" if el.get("automation_id") else ""
        val = f" val={el['value']!r}" if el.get("value") else ""
        pats = ",".join(el.get("patterns") or [])
        pat_str = f" [{pats}]" if pats else ""
        state = "" if el.get("enabled", True) else " (disabled)"
        lines.append(
            f"#{el.get('index')} [{el.get('control_type')}] {el.get('name', '')!r}{aid}{val}{pat_str}{state}"
        )
    return "\n".join(lines)


def _compute_os_diff(before: Optional[Dict[str, Any]], after: Optional[Dict[str, Any]]) -> str:
    if not isinstance(before, dict) or not isinstance(after, dict):
        return ""
    if after.get("status") != "success":
        return ""
    b_win = (before.get("window") or {}).get("title", "")
    a_win = (after.get("window") or {}).get("title", "")
    b_cnt = int(before.get("element_count", 0) or 0)
    a_cnt = int(after.get("element_count", 0) or 0)
    diffs: List[str] = []
    if b_win != a_win:
        diffs.append(f"active_window changed '{b_win}' -> '{a_win}'")
    if b_cnt != a_cnt:
        diffs.append(f"elements {b_cnt} -> {a_cnt}")
    before_vals = {
        (e.get("index"), e.get("automation_id"), e.get("name")): e.get("value")
        for e in before.get("elements", [])
        if "value" in e
    }
    for e in after.get("elements", []):
        k = (e.get("index"), e.get("automation_id"), e.get("name"))
        if k in before_vals and before_vals[k] != e.get("value"):
            diffs.append(f"value changed on '{e.get('name') or e.get('automation_id')}'")
            break
    return "; ".join(diffs) if diffs else "no structural UI change detected"


class UiAgent:
    def __init__(self, gemma_client: GemmaClient, tool_manager: ToolManager):
        self.gemma_client = gemma_client
        self.tool_manager = tool_manager
        self.layout_state = "{}"
        self.stop_requested = False

    def _broadcast(self, event_type: str, payload: Dict[str, Any]) -> None:
        try:
            from sitara.core.ws_bus import WebSocketBus
            WebSocketBus.get_instance().broadcast(event_type, payload)
        except Exception:
            pass

    def coordinate_ui_task(self, task_desc: str, working_mem: str) -> Dict[str, Any]:
        """Runs the UI layout agent workflow to structure pages or generate configurations."""
        logger.info(f"UI Agent coordinate task: {task_desc}")

        messages = PromptRouter.get_ui_prompt(task_desc, working_mem, self.layout_state)
        result = self.gemma_client.generate_structured(messages, max_tokens=1024)

        logger.info(f"UI Agent layout generation: {result}")
        if not result or (not result.get("thought") and not result.get("layout_config")):
            return {
                "status": "failed",
                "message": "UI Agent failed to generate a valid layout response from LLM.",
            }

        thought = result.get("thought", "")
        layout_config = result.get("layout_config", {})
        layout_json = json.dumps(layout_config, indent=2)
        self.layout_state = layout_json

        self.tool_manager.execute_tool("write_file", {
            "path": "ui_layout_config.json",
            "content": layout_json,
        })

        return {
            "status": "success",
            "message": f"UI Agent updated layout structure: {thought}",
            "layout_config": layout_config,
        }

    def execute_desktop_task(
        self,
        task_desc: str,
        working_mem: str = "",
        last_error: str = "",
        target_window: Optional[str] = None,
        max_steps: int = 6,
        bound_window=None,
    ) -> Dict[str, Any]:
        """Runs a streaming Observe -> Act -> Verify loop over native Windows UIA controls."""
        logger.info(f"[UiAgent] Starting desktop UI task: {task_desc}")
        self.stop_requested = False
        guard = SafetyGuard.get_instance()
        guard.begin_session()

        step = 0
        parse_retries = 0
        error_context = last_error
        actions_taken: List[str] = []
        os_diff = ""
        last_snapshot: Optional[Dict[str, Any]] = None
        last_result_msg = ""
        started = time.perf_counter()
        navigation = navigation_command(task_desc) if not target_window else None
        if bound_window:
            from sitara.core.voice_task import Window
            target_window = str(bound_window.hwnd)
            focus_error = {"status": "stopped", "message": "Focus changed. Say 'use this window' to switch tasks."}
            shortcut = {
                "undo": "ctrl+z", "undo that": "ctrl+z", "redo": "ctrl+y",
                "select all": "ctrl+a", "zoom in": "ctrl+=", "zoom out": "ctrl+-",
                "go back": "alt+left", "go forward": "alt+right",
                "next tab": "ctrl+tab", "previous tab": "ctrl+shift+tab",
            }.get(task_desc.casefold().rstrip("?.! "))
            if shortcut:
                navigation = ("key_press", {"key": shortcut})

        try:
            while step < max_steps:
                if self.stop_requested:
                    return {"status": "stopped", "message": "Desktop UI task cancelled by user stop request."}
                unsafe = guard.check_safe_to_act()
                if unsafe:
                    return unsafe

                step += 1
                if bound_window and Window.current() != bound_window:
                    return focus_error
                if navigation:
                    tool_name, tool_args = navigation
                    result = self.tool_manager.execute_tool(tool_name, tool_args)
                    self._broadcast("desktop_action", {
                        "step": step, "tool": tool_name, "status": result.get("status"),
                        "elapsed_ms": round((time.perf_counter() - started) * 1000),
                    })
                    if result.get("status") != "success":
                        return {**result, "retryable": False}
                    if tool_name == "ui_inspect":
                        # Keep field values out of the chat history and spoken reply.
                        window = result.get("window") or {}
                        names = [el["name"] for el in result.get("elements", [])
                                 if el.get("name") and el.get("patterns")]
                        title = window.get("title") or "Active window"
                        summary = f"{title} · {result.get('element_count', 0)} controls"
                        if names:
                            summary += "\n" + ", ".join(names[:15])
                        return {"status": "success", "message": summary}
                    return result

                # 1. Observe (UIA tree first; lightweight and ~10-50ms)
                observed_at = time.perf_counter()
                snapshot = self.tool_manager.execute_tool(
                    "ui_inspect", {"window": target_window, "max_elements": 60}
                )
                os_diff = _compute_os_diff(last_snapshot, snapshot)
                last_snapshot = None
                if not isinstance(snapshot, dict) or snapshot.get("status") != "success":
                    if bound_window:
                        return {"status": "failed", "message": "I couldn't inspect the active app."}
                    win_list = self.tool_manager.execute_tool("windows_list", {})
                    snapshot_text = (
                        f"UIA inspect status: {snapshot.get('message') if isinstance(snapshot, dict) else 'unavailable'}\n"
                        f"Visible Windows: {json.dumps(win_list.get('windows', [])[:12], default=str)}"
                    )
                else:
                    snapshot_text = _format_uia_snapshot(snapshot)
                    # Fallback to scoped window capture only if UIA tree exposes zero controls (e.g. canvas/custom app)
                    if snapshot.get("element_count", 0) == 0 and step == 1:
                        cap = self.tool_manager.execute_tool("capture_window", {"window": target_window})
                        if isinstance(cap, dict) and cap.get("path"):
                            snapshot_text += f"\nScoped Window Screenshot: {cap['path']}"

                self._broadcast("desktop_step", {
                    "step": step,
                    "max_steps": max_steps,
                    "task": task_desc,
                    "window": (snapshot.get("window") or {}).get("title", "") if isinstance(snapshot, dict) else "",
                    "elements": snapshot.get("element_count", 0) if isinstance(snapshot, dict) else 0,
                    "observe_ms": round((time.perf_counter() - observed_at) * 1000),
                })

                # 2. Decide next single action
                if self.stop_requested:
                    return {"status": "stopped", "message": "Desktop UI task cancelled."}
                unsafe = guard.check_safe_to_act()
                if unsafe:
                    return unsafe
                messages = PromptRouter.get_desktop_ui_prompt(
                    task_desc=task_desc,
                    ui_snapshot=snapshot_text,
                    working_mem=(
                        f"{working_mem[-1200:]}\nCompleted actions: {actions_taken}"
                        + (f"\nLast result: {last_result_msg[:600]}" if last_result_msg else "")
                    ),
                    last_error=error_context,
                    os_diff=os_diff,
                )
                deciding_at = time.perf_counter()
                messages[0]["content"] += ASK_INSTRUCTION
                decision = self.gemma_client.generate_structured(messages, max_tokens=512)
                decision_ms = round((time.perf_counter() - deciding_at) * 1000)
                if self.stop_requested:
                    return {"status": "stopped", "message": "Desktop UI task cancelled."}
                unsafe = guard.check_safe_to_act()
                if unsafe:
                    return unsafe

                if not isinstance(decision, dict):
                    decision = {}
                question = requested_detail(decision)
                if question:
                    if bound_window or not getattr(self, "ask_user", None):
                        return {"status": "waiting_for_input", "message": question}
                    answer = self.ask_user(question, task_desc[:140])
                    if not answer:
                        return {"status": "stopped", "message": "Task cancelled."}
                    working_mem += f"\nQuestion: {question}\nUser answer: {answer}"
                    max_steps += 1
                    continue

                if decision.get("finished") is True and actions_taken and not error_context:
                    final = decision.get("final_answer") or last_result_msg or "Desktop UI task completed."
                    return {"status": "success", "message": f"[UiAgent] {final}"}

                tool_call = decision.get("tool_call")
                if not isinstance(tool_call, dict) or not tool_call.get("name"):
                    if parse_retries < 2:
                        parse_retries += 1
                        error_context = "Output valid JSON with a tool_call object or set finished=true after actions."
                        continue
                    return {
                        "status": "failed",
                        "message": f"[UiAgent] Failed '{task_desc}': {error_context or 'No valid action generated.'}",
                    }

                tool_name = str(tool_call.get("name"))
                tool_args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
                if tool_name not in _DESKTOP_ALLOWED_TOOLS:
                    error_context = f"Tool '{tool_name}' is not allowed in Desktop UI mode."
                    continue

                if bound_window:
                    if Window.current() != bound_window:
                        return focus_error
                    if tool_name in {"ui_click", "ui_type", "ui_inspect", "capture_window"}:
                        tool_args["window"] = target_window
                    elif tool_name not in {"key_press", "type_text"}:
                        return {"status": "failed", "message": "That needs a separate command outside this window."}

                # A dialog may have taken focus during inference without physical user input.
                win = (snapshot.get("window") or {}) if isinstance(snapshot, dict) else {}
                if win.get("is_active") and win.get("hwnd") and tool_name in {
                    "ui_click", "ui_type", "click_mouse", "key_press", "move_mouse", "type_text",
                }:
                    from sitara.tools.windows_uia import WindowsUIA
                    if not WindowsUIA.is_foreground(win["hwnd"]):
                        error_context = "Focus changed. Re-evaluate the new window before acting."
                        continue

                # 3. Act immediately
                exec_res = self.tool_manager.execute_tool(tool_name, tool_args)
                self._broadcast("desktop_action", {
                    "step": step,
                    "tool": tool_name,
                    "status": exec_res.get("status"),
                    "decision_ms": decision_ms,
                    "elapsed_ms": round((time.perf_counter() - started) * 1000),
                })

                if exec_res.get("status") == "stopped":
                    return exec_res
                if exec_res.get("status") not in {"success", "mock"}:
                    error_context = str(exec_res.get("message", f"{tool_name} failed"))[:600]
                    continue

                actions_taken.append(f"{tool_name}({tool_args})")
                error_context = ""
                last_result_msg = str(exec_res.get("message") or json.dumps(exec_res, default=str))[:800]

                # The next observation doubles as verification. Never reuse a tree across actions.
                if tool_name in {"ui_click", "ui_type", "windows_focus", "key_press", "click_mouse", "type_text"}:
                    last_snapshot = snapshot
                    if decision.get("finished") is True or step == max_steps:
                        after = self.tool_manager.execute_tool(
                            "ui_inspect", {"window": target_window, "max_elements": 60}
                        )
                        self._broadcast("desktop_verified", {
                            "step": step, "diff": _compute_os_diff(last_snapshot, after),
                        })

                if decision.get("finished") is True:
                    final = decision.get("final_answer") or last_result_msg
                    return {"status": "success", "message": f"[UiAgent] {final}"}

            if actions_taken and not error_context:
                return {"status": "success", "message": f"[UiAgent] {last_result_msg or 'Completed desktop UI actions.'}"}
            return {
                "status": "failed",
                "message": f"[UiAgent] Step limit ({max_steps}) reached for '{task_desc}'. {error_context}".strip(),
            }
        finally:
            guard.end_session()
