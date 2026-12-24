import logging
import re
import time
import threading
from typing import Any, Dict, Optional

from sitara.agents.browser_agent import BrowserAgent
from sitara.agents.developer_agent import DeveloperAgent
from sitara.agents.tester_agent import TesterAgent
from sitara.agents.ui_agent import UiAgent, navigation_command
from sitara.audio.voice_manager import VoiceManager
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.core.command_intent import command_intent
from sitara.core.voice_task import (
    VoiceTask, Window, calculate, calculator_request, follow_up, opening, remember_window,
    unrelated_calculator_action,
)
from sitara.core.paths import ensure_runtime_dirs
from sitara.core.reflection_engine import ReflectionEngine
from sitara.core.settings_manager import SettingsManager
from sitara.core.task_questions import TaskQuestions
from sitara.core.task_executor import TaskExecutor
from sitara.core.task_planner import TaskPlanner
from sitara.llm.gemma_client import GemmaClient
from sitara.memory.long_term_memory import LongTermMemory
from sitara.memory.profile_memory import ProfileMemory
from sitara.memory.short_term_memory import ShortTermMemory
from sitara.memory.working_memory import WorkingMemory
from sitara.scheduler.scheduler import TaskScheduler
from sitara.tools.tool_manager import ToolManager

logger = logging.getLogger("SiTaraRuntime")

STOP_PHRASES = frozenset(
    {"stop", "stop it", "cancel", "abort", "shut up", "be quiet", "halt", "please stop"}
)

# A chat response has no desktop observation or tool result behind it.
_ACTION_CLAIM = re.compile(
    r"^(?:done|all done|task completed|completed successfully)(?:[.!,:—\s]|$)|"
    r"\b(?:calculation|operation|task|request) (?:is |has been |was )?(?:now |successfully )?"
    r"(?:complete[d]?|done|finished|executed)\b|"
    r"\b(?:i|we)(?:['’]ve| have)?\s+(?:(?:already|just|successfully|now)\s+)*"
    r"(?:entered|typed|input|put|clicked|pressed|opened|launched|closed|saved|sent|deleted|"
    r"updated|added|subtracted|multiplied|divided|cleared|completed|executed)\b|"
    r"\b(?:calculator|display|screen)(?:['’]s| is)? (?:now )?(?:shows?|reads?|displays?|showing|reading|displaying)\b|"
    r"\b(?:has been|was) (?:successfully )?(?:entered|typed|clicked|pressed|opened|saved|sent|deleted)\b",
    re.I,
)


class SiTaraRuntime:
    """Central thread-safe runtime container coordinating agents, memory, voice, and scheduling."""

    _instance: Optional["SiTaraRuntime"] = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        ensure_runtime_dirs()

        self.settings_mgr = SettingsManager.get_instance()
        self.gemma_client = GemmaClient()
        self.short_term = ShortTermMemory()
        self.working = WorkingMemory()
        self.long_term = LongTermMemory()
        self.profile_memory = ProfileMemory()
        self.tool_manager = ToolManager()

        self.developer = DeveloperAgent(self.gemma_client, self.tool_manager)
        self.tester = TesterAgent(self.gemma_client, self.tool_manager)
        self.ui_agent = UiAgent(self.gemma_client, self.tool_manager)
        self.browser_agent = BrowserAgent(self.gemma_client, self.tool_manager)
        self.questions = TaskQuestions()
        for agent in (self.browser_agent, self.ui_agent, self.developer):
            agent.ask_user = self.ask_user

        self.planner = TaskPlanner(self.gemma_client)
        self.executor = TaskExecutor(
            self.developer, self.tester, self.ui_agent, self.browser_agent
        )
        self.reflection = ReflectionEngine(self.gemma_client, self.long_term)

        self.orchestrator = OrchestratorAgent(
            gemma_client=self.gemma_client,
            short_term=self.short_term,
            working=self.working,
            long_term=self.long_term,
            planner=self.planner,
            executor=self.executor,
            reflection=self.reflection,
        )

        self.orchestrator.ask_user = self.ask_user
        self._goal_lock = threading.Lock()
        self.voice_task = None
        self.phone_jobs: Dict[str, dict] = {}
        self.active_phone_id = None
        self.active_goal: Optional[str] = None
        self.execution_thread: Optional[threading.Thread] = None

        self._face_engine = None
        self._face_memory = None
        self._vision_lock = threading.Lock()

        self.voice_manager = VoiceManager(on_command_callback=self.handle_voice_command)
        self.task_scheduler = TaskScheduler(on_task_due=self.try_start_background_goal)
        try:
            from sitara.core.safety_guard import SafetyGuard
            SafetyGuard.get_instance().set_abort_callback(self.stop_all_execution)
        except Exception:
            pass

    @classmethod
    def get_instance(cls) -> "SiTaraRuntime":
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def ask_user(self, question, context="", choices=()):
        task_id = self.working.active_task_id
        graph = self.orchestrator.task_graph
        graph.update_task_status(task_id, "waiting_for_input")
        try:
            return self.questions.ask(question, context, list(choices),
                                      lambda: self.orchestrator.stop_requested)
        finally:
            graph.update_task_status(task_id, "running")

    def answer_question(self, text):
        if getattr(self, "questions", None):
            return self.questions.reply(text)

    def get_face_engine(self):
        with self._vision_lock:
            if self._face_engine is None:
                from sitara.vision.face_engine import FaceEngine

                self._face_engine = FaceEngine(face_memory=self.get_face_memory())
            return self._face_engine

    def get_face_memory(self):
        if self._face_memory is None:
            from sitara.memory.face_memory import FaceMemory

            self._face_memory = FaceMemory()
        return self._face_memory

    @staticmethod
    def is_stop_phrase(text: str) -> bool:
        return text.strip().lower().rstrip(".!?,").strip() in STOP_PHRASES

    def maybe_speak(self, text: str) -> None:
        # The voice loop owns playback until follow-up capture ends. Background
        # announcements could otherwise be transcribed as fresh commands.
        if self.voice_manager.is_processing:
            return
        if text and self.settings_mgr.settings.get("tts_engine", "piper") == "piper":
            self.voice_manager.speak(text, blocking=False)

    def stop_all_execution(self, *, phone_only: bool = False) -> Dict[str, Any]:
        """Immediately halts the orchestrator, cancels subtasks, and silences voice/TTS."""
        with self._goal_lock:
            if phone_only and not self.active_phone_id:
                return {"status": "stopped", "message": "No phone task is running."}
            was_active = self.active_goal
            self.voice_task = None
            self.orchestrator.stop()
            if getattr(self, "questions", None):
                self.questions.cancel()
        try:
            from sitara.core.safety_guard import SafetyGuard
            guard = SafetyGuard.get_instance()
            guard.end_session()
            guard.abort_requested = True
            guard.abort_reason = "Stopped by user request."
        except Exception:
            pass
        from sitara.core.approval import ApprovalManager
        approvals = ApprovalManager.get_instance()
        for pending in approvals.list_pending():
            approvals.resolve(pending["id"], False)
        self.voice_manager.stop()
        self.orchestrator.short_term.add_message(
            "assistant", "Stopped current task and audio output."
        )
        self.orchestrator.log("[STOP] All actions and speech cancelled by user request.")
        return {
            "status": "stopped",
            "message": f"Stopped task: {was_active}" if was_active else "System stopped and silenced.",
        }

    def _phone_calculator(self, goal: str) -> Optional[Dict[str, str]]:
        """Run explicit Calculator commands inside the phone job's existing goal slot."""
        if not re.search(r"\bcalc(?:ulator)?\b", goal, re.I):
            return None
        query, mode = command_intent(goal)
        if mode in {"decline", "explain"}:
            return None
        query = re.sub(r"^(?:(?:and|now|then)[, ]+){1,3}", "", query, flags=re.I)
        query, mode = command_intent(query)
        if mode in {"decline", "explain"}:
            return None
        try:
            request = calculator_request(query, bound=False)
        except ValueError:
            return {"status": "error", "message": "Please repeat the full calculation with all numbers and operators."}
        if not request:
            return None
        # A phone job must never borrow the desktop microphone's window context.
        task = None
        if request == (False, ""):
            current = Window.current()
            if not current or not current.calculator:
                return {"status": "error", "message": "Bring Calculator to the front before reading its display."}
            task = VoiceTask(current, query, time.monotonic())
        elif not request[0]:
            return None
        window, message = calculate(*request, task, lambda: self.orchestrator.stop_requested)
        return {"status": "success" if window else "error", "message": message}

    def run_agent_loop(self, goal: str, phone_id: Optional[str] = None) -> Dict[str, Any]:
        from sitara.core.ws_bus import WebSocketBus
        bus = WebSocketBus.get_instance()
        res = {"status": "error", "message": "Laptop execution failed."}
        try:
            from sitara.core.safety_guard import SafetyGuard
            SafetyGuard.get_instance().reset_abort()
        except Exception:
            pass
        try:
            bus.broadcast("task_started", {"goal": goal})
            result = self._phone_calculator(goal) if phone_id else None
            if result is None:
                result = self.orchestrator.run_goal(goal)
            if isinstance(result, dict):
                res = result
            if not phone_id and not self.orchestrator.stop_requested and res.get("status") != "stopped":
                if res.get("status") == "success":
                    self.maybe_speak(f"Task completed: {goal}")
                else:
                    self.maybe_speak(res.get("spoken_failure") or "The task failed. Check the execution summary for details.")
        except Exception as exc:
            logger.exception(f"Error executing agent loop for goal {goal}")
            if not phone_id and not self.orchestrator.stop_requested:
                self.maybe_speak(f"I encountered an error executing: {goal}")
            res = {"status": "error", "message": str(exc)}
        finally:
            with self._goal_lock:
                if phone_id:
                    if self.orchestrator.stop_requested:
                        res = {"status": "stopped", "message": "Task stopped. Check the laptop before retrying."}
                    self.phone_jobs[phone_id].update(
                        status=res.get("status") or "error", message=str(res.get("message") or "")[:32000]
                    )
                    self.active_phone_id = None
                self.active_goal = None
                bus.broadcast("task_complete", {
                    "goal": goal, "status": res.get("status"), "message": res.get("message", ""),
                })
        return res

    def _run_voice_goal(self, goal: str, phone_id=None):
        before = Window.current() if opening(goal) else None
        result = self.run_agent_loop(goal)
        if result.get("status") == "success" and not self.orchestrator.stop_requested:
            if opening(goal) or follow_up(goal) or OrchestratorAgent._desktop_ui_request(goal):
                self.voice_task = remember_window(goal, before)
        if result.get("status") != "stopped" and not self.orchestrator.stop_requested:
            fallback = "Task completed." if result.get("status") == "success" else "Task failed."
            self.voice_manager.publish_caption(result.get("message") or result.get("spoken_failure") or fallback)

    def try_start_background_goal(self, goal: str, phone_id: Optional[str] = None, *, voice=False) -> Optional[str]:
        """Atomically claims active_goal and launches background execution, or returns busy goal."""
        with self._goal_lock:
            if phone_id and phone_id in self.phone_jobs:
                if self.phone_jobs[phone_id]["goal"] != goal:
                    raise ValueError("Task ID already in use")
                return None
            if self.active_goal:
                return self.active_goal
            if phone_id:
                if len(self.phone_jobs) >= 32:
                    self.phone_jobs.pop(next(iter(self.phone_jobs)))
                self.phone_jobs[phone_id] = dict(id=phone_id, goal=goal, status="running", message="")
                self.active_phone_id = phone_id
                # Reset under the lock so a stop after submission cannot be lost.
                self.orchestrator.stop_requested = False
            self.active_goal = goal
            self.execution_thread = threading.Thread(
                target=self._run_voice_goal if voice and not phone_id else self.run_agent_loop,
                args=(goal, phone_id), daemon=True
            )
            try:
                self.execution_thread.start()
            except RuntimeError:
                self.active_goal = self.active_phone_id = None
                self.phone_jobs.pop(phone_id, None)
                raise
            return None

    def phone_results(self):
        with self._goal_lock:
            return [dict(job) for job in reversed(self.phone_jobs.values())]

    def _continue_voice_task(self, original, query, task, math_request):
        from sitara.core.safety_guard import SafetyGuard
        with self._goal_lock:
            if self.active_goal:
                return f"I am currently busy executing: {self.active_goal}"
            self.active_goal = query
            self.orchestrator.stop_requested = False
            SafetyGuard.get_instance().reset_abort()
        try:
            if math_request:
                window, message = calculate(*math_request, task, lambda: self.orchestrator.stop_requested)
            elif not task.valid():
                window, message = None, "The active window changed or the task expired. Say 'use this window' to continue."
            else:
                result = self.ui_agent.execute_desktop_task(
                    query, target_window=str(task.window.hwnd), bound_window=task.window,
                    working_mem=f"Previous voice request for context only, do not repeat: {task.request[:400]}")
                message = result.get("message") or "No result from the desktop."
                window = task.window if result.get("status") == "success" else None
            if window and not self.orchestrator.stop_requested:
                context = query
                if task and task.window == window:
                    context = (task.request + "\n" + query)[-400:]
                self.voice_task = VoiceTask(window, context, time.monotonic())
            self.short_term.add_message("user", original)
            self.short_term.add_message("assistant", message)
            return message
        except Exception:
            logger.exception("Voice follow-up failed")
            return "I couldn't verify that action. Check the app before trying again."
        finally:
            with self._goal_lock:
                self.active_goal = None

    def handle_voice_command(self, query: str) -> str:
        query = query.strip()
        if not query:
            return ""

        if self.is_stop_phrase(query):
            self.stop_all_execution()
            return "Stopped."

        reply = self.answer_question(query)
        if reply:
            return reply

        original = query
        query, mode = command_intent(query)
        task = getattr(self, "voice_task", None)
        if mode not in {"decline", "explain"}:
            clean = query.casefold().rstrip("?.! ")
            if clean in {"forget this task", "forget the active task", "end task context"}:
                self.voice_task = None
                return "Cleared the active task."
            if clean in {"use this window", "use this app", "use the current window"}:
                self.voice_task = remember_window(query)
                return ("Ready for follow-ups in this window." if self.voice_task
                        else "Bring the app to the front first.")
            continuation = re.sub(r"^(?:(?:and|now|then)[, ]+){1,3}", "", query, flags=re.I)
            continuation, continuation_mode = command_intent(continuation)
            if continuation_mode == "decline":
                return "Okay, I won't do that."
            bound_calc = task is not None and task.window.calculator
            try:
                math_request = calculator_request(continuation, bound_calc)
            except ValueError:
                return "I couldn't parse that calculation. Please repeat the numbers and operators."
            if math_request and (math_request[0] or bound_calc):
                return self._continue_voice_task(original, continuation, task, math_request)
            if math_request == (False, ""):
                return "Bring Calculator to the front and say 'use this window' so I can read it."
            if bound_calc and clean in {"try again", "do it again", "repeat that", "retry"}:
                return "Please repeat the calculation so I don't apply an operation twice."
            if not task and math_request and not math_request[0] and math_request[1].startswith(("+", "-", "*", "/")):
                return "Which app should I use? Say 'open Calculator' or 'use this window'."
            if bound_calc and unrelated_calculator_action(continuation):
                # Route the new request normally, without inheriting the window or its contents.
                self.voice_task = task = None
                query = continuation
            if task and follow_up(continuation) and not navigation_command(continuation):
                return self._continue_voice_task(original, continuation, task, None)
            if opening(continuation):
                query = continuation
        launch = opening(query)
        before = Window.current() if launch else None
        if launch:
            self.voice_task = None
        if navigation_command(query):
            # A single native action can answer this turn directly, with no queued
            # acknowledgement competing with playback of the result.
            with self._goal_lock:
                if self.active_goal:
                    return f"I am currently busy executing: {self.active_goal}"
                self.active_goal = query
            result = self.run_agent_loop(query)
            if result.get("status") == "success":
                self.voice_task = remember_window(query)
            return result.get("message") or "No result from the desktop."

        direct_tool_res = self.orchestrator._check_direct_tools(query)
        if direct_tool_res and direct_tool_res.get("status") == "waiting_for_input":
            busy = self.try_start_background_goal(query, voice=True)
            return f"I am currently busy executing: {busy}" if busy else direct_tool_res["message"]
        if direct_tool_res:
            if launch and direct_tool_res.get("status") == "success":
                self.voice_task = remember_window(query, before, wait=True)
            msg = direct_tool_res.get("message", "Action completed.")
            self.orchestrator.short_term.add_message("user", original)
            self.orchestrator.short_term.add_message("assistant", msg)
            self.orchestrator.log(f"Voice direct tool execution: '{query}' -> {msg}")
            self.orchestrator._reset_agent_states()
            return msg

        is_conv, direct_reply = self.orchestrator._handle_conversational(query)
        if is_conv:
            plain_reply = " ".join(re.sub(r"[*_~\x60]", "", direct_reply or "").split())
            if _ACTION_CLAIM.search(plain_reply):
                direct_reply = "I didn't perform a desktop action for that request. Please repeat the command."
            self.orchestrator.short_term.add_message("user", query)
            self.orchestrator.short_term.add_message("assistant", direct_reply)
            self.orchestrator.log(f"Voice conversational message: '{query}' -> Replied directly.")
            self.orchestrator._reset_agent_states()
            return direct_reply

        busy_goal = self.try_start_background_goal(query, voice=True)
        if busy_goal:
            return f"I am currently busy executing: {busy_goal}"

        # The worker records the request and result. Keep the mic free for follow-ups.
        return "On it."
