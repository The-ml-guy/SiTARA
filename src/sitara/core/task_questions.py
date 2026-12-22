"""Pause a task in its worker, keeping its current step and browser session alive."""
import re
import threading
from uuid import uuid4

from sitara.core.ws_bus import WebSocketBus

ASK_INSTRUCTION = (
    '\nIf an essential user detail is missing, return only {"question":"One short question?"}. '
    'Never request passwords, codes, payment details or permissions this way. '
    'After receiving the answer continue from the current state without repeating completed actions.'
)


class TaskQuestions:
    def __init__(self):
        self._condition = threading.Condition()
        self._pending = None
        self._answer = None

    def snapshot(self):
        with self._condition:
            return self._pending

    def ask(self, question, context, choices, stopped):
        request = {"id": uuid4().hex, "question": question, "context": context,
                   "choices": choices}
        bus = WebSocketBus.get_instance()
        with self._condition:
            if stopped():
                return None
            self._answer = None
            self._pending = request
            try:
                bus.broadcast("task_question", request)
                self._condition.wait_for(lambda: self._pending is None)
                return self._answer
            finally:
                self._pending = None
                bus.broadcast("question_resolved", {"id": request["id"]})

    def resolve(self, request_id, answer):
        with self._condition:
            if not self._pending or self._pending["id"] != request_id:
                return False
            if answer is not None:
                answer = answer.strip()
                choices = self._pending["choices"]
                if not answer or len(answer) > 500 or (choices and answer not in choices):
                    return False
            self._answer = answer
            self._pending = None
            self._condition.notify_all()
            return True

    def cancel(self):
        with self._condition:
            if self._pending:
                self.resolve(self._pending["id"], None)

    def reply(self, text):
        pending = self.snapshot()
        if not pending:
            return None
        answer = text.strip()
        if pending["choices"]:
            candidate = re.sub(r"^size\s+", "", answer, flags=re.I).rstrip(".!").casefold()
            answer = next((c for c in pending["choices"] if c.casefold() == candidate), None)
            if not answer:
                return "Please choose one of the available options."
        if self.resolve(pending["id"], answer):
            return "Thanks, I’ll continue where I paused."
        return "That question has closed."


def requested_detail(decision):
    """Only structured questions can pause execution. Page text alone cannot."""
    question = decision.get("question")
    if not question and decision.get("finished") is True:
        final = decision.get("final_answer")
        if isinstance(final, str) and final.strip().endswith("?"):
            question = final
    if isinstance(question, str) and question.strip():
        return question.strip()[:300]
    return None
