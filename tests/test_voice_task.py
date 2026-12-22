import threading
import time
from unittest.mock import Mock, patch

import pytest

from sitara.agents.ui_agent import UiAgent
from sitara.core.runtime import SiTaraRuntime
from sitara.core.voice_task import VoiceTask, Window, calculation


CALC = Window(101, 27, "calculatorapp.exe", True)
EDITOR = Window(102, 28, "notepad.exe", False)


@pytest.fixture
def rt():
    runtime = object.__new__(SiTaraRuntime)
    runtime.active_goal = runtime.voice_task = None
    runtime._goal_lock = threading.Lock()
    runtime.orchestrator = Mock(stop_requested=False)
    runtime.short_term = Mock()
    runtime.ui_agent = Mock()
    with patch("sitara.core.safety_guard.SafetyGuard.get_instance") as guard:
        guard.return_value.check_safe_to_act.return_value = None
        yield runtime


@pytest.mark.parametrize("words,expected", [
    ("Open Calculator and do two plus two.", (True, "2+2")),
    ("Open Calculator and do 2 + 2?", (True, "2+2")),
    ("add +2", (False, "+2")), ("plus two", (False, "+2")),
    ("multiply it by five", (False, "*5")), ("divide by 2.5", (False, "/2.5")),
    ("subtract 10", (False, "-10")), ("clear it", (False, "clear")),
    ("don't add two", None), ("open calculator and launch mail", None),
    ("add 2 to the list", None), ("add 2 and close it", None),
])
def test_math_grammar(words, expected):
    assert calculation(words) == expected


def test_memory_across_voice_turns(rt):
    with patch("sitara.core.runtime.calculate", side_effect=[
        (CALC, "Calculator: 4"), (CALC, "Calculator: 6")
    ]) as calc:
        assert rt.handle_voice_command("Open Calculator and do 2+2") == "Calculator: 4"
        task = rt.voice_task
        assert task.window == CALC
        assert rt.handle_voice_command("Now can you add 2?") == "Calculator: 6"
        assert calc.call_args.args[:3] == (False, "+2", task)
        assert rt.active_goal is None
        rt.handle_voice_command("Forget this task.")
        assert rt.voice_task is None
        assert "Which app" in rt.handle_voice_command("add 2")
        assert calc.call_count == 2


def test_switch_and_expiry(rt):
    rt.voice_task = VoiceTask(CALC, "add 2", time.monotonic())
    with patch.object(Window, "current", return_value=EDITOR):
        assert "Bring Calculator" in rt.handle_voice_command("add 2")
        rt.handle_voice_command("use this window")
        assert rt.voice_task.window == EDITOR
        rt.ui_agent.execute_desktop_task.return_value = {"status": "success", "message": "ok"}
        rt.handle_voice_command("Type Hello")
        rt.handle_voice_command("Now make it bold")
        kwargs = rt.ui_agent.execute_desktop_task.call_args.kwargs
        assert kwargs["bound_window"] == EDITOR
        assert "Type Hello" in kwargs["working_mem"]
        rt.voice_task = VoiceTask(EDITOR, "Type Hello", time.monotonic()-601)
        assert "expired" in rt.handle_voice_command("undo")
        assert rt.ui_agent.execute_desktop_task.call_count == 2


def test_bound_agent_cannot_redirect_input(rt):
    llm, tools = Mock(), Mock()
    tools.execute_tool.return_value = {"status": "success", "elements": [], "element_count": 1}
    llm.generate_structured.return_value = {
        "tool_call": {"name": "ui_type", "args": {"window": "Other", "text": "hello"}},
        "finished": True,
    }
    agent = UiAgent(llm, tools)
    with patch.object(Window, "current", side_effect=[EDITOR, CALC]):
        result = agent.execute_desktop_task("type hello", bound_window=EDITOR)
        assert result["status"] == "stopped"
        assert tools.execute_tool.call_count == 1
    tools.reset_mock()
    with patch.object(Window, "current", return_value=EDITOR):
        agent.execute_desktop_task("type hello", bound_window=EDITOR)
        assert tools.execute_tool.call_args_list[1].args == ("ui_type", {"window": "102", "text": "hello"})


def test_no_reuse_of_existing_calculator(rt):
    with patch("sitara.core.voice_task.subprocess.Popen"), patch.object(Window, "current", return_value=CALC), \
            patch("sitara.core.voice_task.WindowsUIA") as windows, \
            patch("sitara.core.voice_task.time.monotonic", side_effect=[0, 1, 8]):
        windows.list_windows.return_value = {"windows": [{"hwnd": CALC.hwnd}]}
        assert "new Calculator" in rt.handle_voice_command("Open Calculator and do 2+2")
        windows._walk_controls.assert_not_called()
