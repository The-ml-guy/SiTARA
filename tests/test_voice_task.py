import threading
import time
from unittest.mock import Mock, patch

import pytest

from sitara.agents.ui_agent import UiAgent
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.core.runtime import SiTaraRuntime
from sitara.core.voice_task import VoiceTask, Window, _expected, _open_calculator, calculation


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
    ("Open Calculator and calculate 2+2+4+7+9", (True, "2+2+4+7+9")),
    ("Calculate two plus two plus four plus seven plus nine in Calculator.", (True, "2+2+4+7+9")),
    ("Go plus two.", (False, "+2")), ("Go, plus two plus four", (False, "+2+4")),
    ("Go to Calculator", None), ("two plus two plus", None),
    ("2+2+4+7+9 and send mail", None), ("2+2*__import__('os')", None),
    ("2" + "+2" * 25, None),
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


def test_no_reuse_of_unidentified_calculator(rt):
    with patch("sitara.core.voice_task.subprocess.Popen"), patch.object(Window, "current", return_value=CALC), \
            patch("sitara.core.voice_task.WindowsUIA") as windows, \
            patch("sitara.core.voice_task.time.monotonic", side_effect=[0, 1, 8]):
        windows.list_windows.return_value = {"windows": [{"hwnd": CALC.hwnd}]}
        assert "new Calculator" in rt.handle_voice_command("Open Calculator and do 2+2")
        windows._walk_controls.assert_not_called()


def test_open_uses_confirmed_foreground_calculator():
    info = dict(hwnd=CALC.hwnd, pid=CALC.pid, process_name=CALC.process, title="Calculator")
    with patch("sitara.core.voice_task.subprocess.Popen") as launch, \
            patch.object(Window, "current", return_value=CALC), \
            patch("sitara.core.voice_task.WindowsUIA") as windows:
        windows.list_windows.return_value = {"windows": [info]}
        assert _open_calculator(lambda: False) == CALC
        launch.assert_not_called()


def test_new_calculator_opens_in_background():
    info = dict(hwnd=101, pid=27, process_name="ApplicationFrameHost.exe", title="Calculator")
    frame = Window.from_info(info)
    with patch("sitara.core.voice_task.subprocess.Popen"), \
            patch.object(Window, "current", side_effect=[EDITOR, EDITOR, frame]), \
            patch("sitara.core.voice_task.WindowsUIA") as windows:
        windows.list_windows.side_effect = [{"windows": []}, {"windows": [info]}]
        assert _open_calculator(lambda: False) == frame
        windows.focus_window.assert_called_once_with(frame.hwnd)


def test_voice_calculator_follow_up_and_confirmation(rt):
    with patch("sitara.core.runtime.calculate", side_effect=[
        (CALC, "Calculator: 6"), (CALC, "Calculator: 8"), (CALC, "Calculator: 8"),
        (CALC, "Calculator: 24"),
    ]) as calc, patch.object(Window, "current", return_value=CALC):
        assert rt.handle_voice_command("Open calculator and do two plus four.") == "Calculator: 6"
        rt.handle_voice_command("Use this window.")
        assert rt.handle_voice_command("Go plus two") == "Calculator: 8"
        assert rt.handle_voice_command("It's already visible.") == "Calculator: 8"
        assert rt.handle_voice_command("2+2+4+7+9") == "Calculator: 24"
        assert [c.args[:2] for c in calc.call_args_list] == [
            (True, "2+4"), (False, "+2"), (False, ""), (False, "2+2+4+7+9"),
        ]
        assert "repeat" in rt.handle_voice_command("Go plus two plus")
        rt.orchestrator._handle_conversational.assert_not_called()


def test_stale_display_cannot_report_success(rt):
    rt.voice_task = VoiceTask(CALC, "use this window", time.monotonic())
    with patch.object(Window, "current", return_value=CALC), \
            patch("sitara.core.voice_task.WindowsUIA") as windows, \
            patch("sitara.core.voice_task.time.sleep"):
        windows._ensure_com_and_uia.return_value = (Mock(), Mock())
        controls = ["CalculatorResults", "equalButton", "plusButton", "num2Button"]
        windows._walk_controls.return_value = ([], [
            ({"automation_id": key}, Mock(CurrentName="Display is 6")) for key in controls
        ])
        with patch("sitara.core.voice_task.time.monotonic", side_effect=[time.monotonic(), 1, 2, 2.1, 4]):
            assert "couldn't verify" in rt.handle_voice_command("Go plus two")
        assert windows._get_pattern.return_value.Invoke.call_count == 3


@pytest.mark.parametrize("claim", [
    "I have entered 6 into the calculator.",
    "The calculation is complete. The answer is 6.",
    "**Done**, I put 6 in Calculator.",
    "The calculator is showing 6.",
    "I have successfully entered 6.",
])
def test_voice_chat_cannot_claim_a_calculator_action(rt, claim):
    rt.orchestrator._check_direct_tools.return_value = None
    rt.orchestrator._handle_conversational.return_value = (True, claim)
    reply = rt.handle_voice_command("It's already visible.")
    assert "didn't perform" in reply
    rt.orchestrator.short_term.add_message.assert_called_with("assistant", reply)


@pytest.mark.parametrize("phrase,keys,expected", [
    ("Open Calculator and do minus two plus four", "0-2+4", 2),
    ("-2+4", "0-2+4", 2),
    ("Calculate negative two times four in Calculator", "0-2*4", -8),
    ("negative two", "0-2", -2),
    ("minus two", "-2", 22),
    ("subtract two", "-2", 22),
    ("add two to three", "2+3", 5),
])
def test_negative_start_vs_continuation(phrase, keys, expected):
    assert calculation(phrase)[1] == keys
    assert _expected(keys, "24") == expected


@pytest.mark.parametrize("phrase", [
    "Can you please calculate 2+2+4+7+9 in Calculator?",
    "Please calculate two plus two plus four plus seven plus nine in Calculator.",
    "Could you compute 2+2+4+7+9 using the Windows Calculator for me?",
])
def test_polite_calculator_does_not_reach_chat(rt, phrase):
    with patch("sitara.core.runtime.calculate", return_value=(CALC, "Calculator: 24")) as execute:
        assert rt.handle_voice_command(phrase) == "Calculator: 24"
        assert execute.call_args.args[:2] == (True, "2+2+4+7+9")
        rt.orchestrator._handle_conversational.assert_not_called()


def test_readback_requires_a_real_window_and_retry_never_repeats_arithmetic(rt):
    with patch("sitara.core.runtime.calculate", return_value=(CALC, "Calculator: 24")) as execute:
        assert "use this window" in rt.handle_voice_command("What does Calculator show?")
        execute.assert_not_called()
        rt.voice_task = VoiceTask(CALC, "plus two", time.monotonic())
        assert rt.handle_voice_command("What does Calculator show?") == "Calculator: 24"
        assert execute.call_args.args[:2] == (False, "")
        assert rt.handle_voice_command("Did you enter it?") == "Calculator: 24"
        assert execute.call_args.args[:2] == (False, "")
        assert "repeat" in rt.handle_voice_command("Try again")
        assert execute.call_count == 2
        rt.orchestrator._handle_conversational.assert_not_called()


@pytest.mark.parametrize("text", ["Add milk to the shopping list", "Add 2 eggs to my list"])
def test_new_list_action_leaves_calculator(rt, text):
    rt.voice_task = VoiceTask(CALC, "2+2", time.monotonic())
    rt.orchestrator = object.__new__(OrchestratorAgent)
    rt.orchestrator._check_direct_tools = Mock(return_value=None)
    rt.orchestrator._classify_is_task_llm = Mock(side_effect=AssertionError("unexpected chat"))
    rt.try_start_background_goal = Mock(return_value=None)
    with patch("sitara.core.runtime.calculate") as execute:
        assert rt.handle_voice_command(text) == "On it."
        assert rt.voice_task is None
        execute.assert_not_called()
        rt.ui_agent.execute_desktop_task.assert_not_called()
        rt.try_start_background_goal.assert_called_once_with(text, voice=True)
