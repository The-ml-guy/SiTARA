import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sitara.agents.developer_agent import DeveloperAgent
from sitara.agents.tester_agent import TesterAgent
from sitara.agents.ui_agent import UiAgent
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.core.paths import VISION_MODELS_DIR
from sitara.core.reflection_engine import ReflectionEngine
from sitara.core.safety_guard import SafetyGuard, exclude_window_from_capture
from sitara.core.task_executor import TaskExecutor
from sitara.core.task_planner import TaskPlanner
from sitara.llm.gemma_client import GemmaClient
from sitara.memory.long_term_memory import LongTermMemory
from sitara.memory.short_term_memory import ShortTermMemory
from sitara.memory.working_memory import WorkingMemory
from sitara.tools.input_control import InputControl
from sitara.tools.tool_manager import ToolManager
from sitara.tools.windows_uia import WindowsUIA
from sitara.vision.face_engine import FaceEngine
from sitara.vision.screen_capture import ScreenCapture


def test_safety_guard_double_esc_triggers_abort():
    guard = SafetyGuard()
    aborts = []
    guard.begin_session(on_abort=lambda: aborts.append("stopped"))
    try:
        # Single tap should NOT abort
        assert guard.process_escape_sample(True, now=10.0) is False
        assert guard.process_escape_sample(False, now=10.05) is False
        assert guard.abort_requested is False
        assert aborts == []

        # Second tap inside window MUST abort and fire callback once
        assert guard.process_escape_sample(True, now=10.30) is True
        assert guard.abort_requested is True
        assert "double-Escape" in guard.abort_reason
        assert aborts == ["stopped"]

        # Further taps must not re-fire callback
        assert guard.process_escape_sample(False, now=10.35) is False
        assert guard.process_escape_sample(True, now=10.40) is False
        assert aborts == ["stopped"]
    finally:
        guard.end_session()


def test_safety_guard_takeover_detection():
    guard = SafetyGuard()
    aborts = []
    with patch.object(SafetyGuard, "_get_tick_and_last_input_ms", return_value=(1000, 1000)), \
         patch.object(SafetyGuard, "_get_cursor_pos", side_effect=[(100, 100), (250, 250)]):
        guard.begin_session(on_abort=lambda: aborts.append("takeover"))
        res = guard.check_safe_to_act()
        assert res is not None
        assert res["status"] == "stopped"
        assert "takeover" in res["message"].lower()
        assert aborts == ["takeover"]


def test_input_control_zero_delay_and_safety_abort():
    guard = SafetyGuard.get_instance()
    guard.reset_abort()
    guard.end_session()

    fake_pg = MagicMock()
    fake_pg.size.return_value = (1920, 1080)
    with patch("sitara.tools.input_control.pyautogui", fake_pg):
        res = InputControl.move_mouse(120, 240)
        assert res["status"] == "success"
        fake_pg.moveTo.assert_called_once_with(120, 240, duration=0.0)

        guard.trigger_abort("Emergency stop test")
        try:
            stopped = InputControl.click_mouse(120, 240)
            assert stopped["status"] == "stopped"
            fake_pg.click.assert_not_called()
        finally:
            guard.reset_abort()


def test_windows_uia_matching_and_password_masking():
    fake_mod = SimpleNamespace(
        UIA_InvokePatternId=10000,
        UIA_ValuePatternId=10002,
        UIA_TogglePatternId=10015,
        UIA_SelectionItemPatternId=10010,
        UIA_ExpandCollapsePatternId=10005,
        IUIAutomationInvokePattern=object(),
        IUIAutomationValuePattern=object(),
        IUIAutomationTogglePattern=object(),
        IUIAutomationSelectionItemPattern=object(),
        IUIAutomationExpandCollapsePattern=object(),
    )

    class FakeRect:
        left, top, right, bottom = 10, 20, 110, 60

    pw_elem = SimpleNamespace(
        CurrentIsOffscreen=False,
        CurrentControlType=50004,
        CurrentName="Password",
        CurrentAutomationId="txtPass",
        CurrentBoundingRectangle=FakeRect(),
        CurrentIsEnabled=True,
        CurrentIsPassword=True,
    )
    val_pat = SimpleNamespace(CurrentValue="super-secret-password", CurrentIsReadOnly=False)

    with patch.object(
        WindowsUIA,
        "_get_pattern",
        side_effect=lambda el, pid, iface: val_pat if pid == fake_mod.UIA_ValuePatternId else None,
    ):
        info = WindowsUIA._read_element_info(pw_elem, fake_mod)
    assert info is not None
    assert info["control_type"] == "Edit"
    assert info["value"] == "***"
    assert info["rect"]["cx"] == 60
    assert info["rect"]["cy"] == 40

    btn_info = {
        "index": 1,
        "control_type": "Button",
        "name": "Save",
        "automation_id": "btnSave",
        "enabled": True,
        "rect": {"x": 0, "y": 0, "w": 80, "h": 30, "cx": 40, "cy": 15},
        "patterns": ["invoke"],
    }
    lbl_info = {
        "index": 2,
        "control_type": "Text",
        "name": "Save file?",
        "automation_id": "",
        "enabled": True,
        "rect": {"x": 0, "y": 40, "w": 80, "h": 20, "cx": 40, "cy": 50},
        "patterns": [],
    }
    pairs = [(lbl_info, "lbl_node"), (btn_info, "btn_node")]
    matched = WindowsUIA._match_control("Save", pairs, hwnd=1234)
    assert matched == (btn_info, "btn_node")
    matched_idx = WindowsUIA._match_control("#2", pairs, hwnd=1234)
    assert matched_idx == (lbl_info, "lbl_node")


def test_windows_uia_invoke_and_set_text():
    fake_mod = SimpleNamespace(
        UIA_InvokePatternId=10000,
        UIA_ValuePatternId=10002,
        UIA_TogglePatternId=10015,
        UIA_SelectionItemPatternId=10010,
        UIA_ExpandCollapsePatternId=10005,
        IUIAutomationInvokePattern=object(),
        IUIAutomationValuePattern=object(),
        IUIAutomationTogglePattern=object(),
        IUIAutomationSelectionItemPattern=object(),
        IUIAutomationExpandCollapsePattern=object(),
    )
    inv_pat = MagicMock()
    val_pat = MagicMock()
    val_pat.CurrentIsReadOnly = False

    btn_info = {
        "index": 1,
        "control_type": "Button",
        "name": "Save",
        "automation_id": "btnSave",
        "enabled": True,
        "rect": {"x": 0, "y": 0, "w": 80, "h": 30, "cx": 40, "cy": 15},
        "patterns": ["invoke"],
    }
    edit_info = {
        "index": 2,
        "control_type": "Edit",
        "name": "Filename",
        "automation_id": "txtFile",
        "enabled": True,
        "rect": {"x": 0, "y": 40, "w": 200, "h": 30, "cx": 100, "cy": 55},
        "patterns": ["value"],
    }
    pairs = [(btn_info, "btn_node"), (edit_info, "edit_node")]
    win = {"hwnd": 777, "title": "Notepad", "process_name": "notepad.exe", "rect": {"x": 0, "y": 0, "w": 800, "h": 600}}

    SafetyGuard.get_instance().reset_abort()
    SafetyGuard.get_instance().end_session()
    with patch.object(WindowsUIA, "is_supported", return_value=True), \
         patch.object(WindowsUIA, "_resolve_window", return_value=win), \
         patch.object(WindowsUIA, "_ensure_com_and_uia", return_value=(MagicMock(), fake_mod)), \
         patch.object(WindowsUIA, "_walk_controls", return_value=([btn_info, edit_info], pairs)), \
         patch.object(WindowsUIA, "_get_pattern", side_effect=lambda n, pid, _i: inv_pat if pid == 10000 else val_pat):
        click_res = WindowsUIA.invoke_control("#1")
        assert click_res["status"] == "success"
        assert click_res["method"] == "uia_invoke"
        inv_pat.Invoke.assert_called_once()

        type_res = WindowsUIA.set_control_text("txtFile", "notes.txt")
        assert type_res["status"] == "success"
        assert type_res["method"] == "uia_value"
        val_pat.SetValue.assert_called_once_with("notes.txt")


def test_scoped_window_capture_and_hud_exclusion(tmp_path):
    if os.name == "nt":
        import tkinter as tk
        import ctypes

        root = tk.Tk()
        root.title("SiTARA Scoped Capture Probe")
        root.geometry("220x120+40+40")
        root.update()
        try:
            hwnd = int(ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id())
            excluded = exclude_window_from_capture(hwnd)
            assert isinstance(excluded, bool)
        finally:
            root.destroy()

    fake_win = {"hwnd": 999, "title": "Calc", "rect": {"x": 10, "y": 10, "w": 200, "h": 150}}
    out_file = tmp_path / "win.png"
    with patch("sitara.tools.windows_uia.WindowsUIA._resolve_window", return_value=fake_win), \
         patch("sitara.vision.screen_capture.ImageGrab") as mock_grab:
        from PIL import Image
        mock_grab.grab.return_value = Image.new("RGB", (200, 150), color=(30, 30, 40))
        res = ScreenCapture.capture_window("Calc", save_path=str(out_file))
    assert res["status"] == "success"
    assert res["width"] == 200 and res["height"] == 150
    assert res["window"] == "Calc"
    assert out_file.is_file()


def test_ui_agent_streaming_observe_act_loop():
    mock_llm = MagicMock(spec=GemmaClient)
    mock_llm.generate_structured.side_effect = [
        {
            "thought": "Click the Save button via UIA",
            "tool_call": {"name": "ui_click", "args": {"target": "#1"}},
            "finished": False,
        },
        {
            "thought": "Dialog closed after Save",
            "tool_call": None,
            "finished": True,
            "final_answer": "Clicked Save in Notepad.",
        },
    ]

    snap_before = {
        "status": "success",
        "window": {"hwnd": 1, "title": "Notepad", "process_name": "notepad.exe"},
        "element_count": 2,
        "elements": [
            {"index": 1, "control_type": "Button", "name": "Save", "automation_id": "btnSave", "enabled": True, "patterns": ["invoke"]},
            {"index": 2, "control_type": "Edit", "name": "Editor", "automation_id": "txt", "enabled": True, "patterns": ["value"], "value": "hello"},
        ],
    }
    snap_after = {
        "status": "success",
        "window": {"hwnd": 1, "title": "Notepad", "process_name": "notepad.exe"},
        "element_count": 1,
        "elements": [
            {"index": 1, "control_type": "Edit", "name": "Editor", "automation_id": "txt", "enabled": True, "patterns": ["value"], "value": "hello"},
        ],
    }

    tools = MagicMock(spec=ToolManager)
    tools.execute_tool.side_effect = [
        snap_before,
        {"status": "success", "message": "Invoked Button 'Save' via uia_invoke."},
        snap_after,
        snap_after,
    ]

    ui = UiAgent(mock_llm, tools)
    res = ui.execute_desktop_task("Click Save in Notepad")
    assert res["status"] == "success"
    assert "Clicked Save in Notepad." in res["message"]
    assert not SafetyGuard.get_instance().session_active


def test_orchestrator_skips_planner_for_desktop_ui_and_direct_shortcuts(tmp_path):
    mock_llm = MagicMock(spec=GemmaClient)
    mock_llm.generate_structured.side_effect = [
        {"thought": "Click Save", "tool_call": {"name": "ui_click", "args": {"target": "#1"}}, "finished": True, "final_answer": "Saved."},
    ]

    stm = ShortTermMemory(str(tmp_path / "stm.json"))
    wm = WorkingMemory(str(tmp_path / "wm.json"))
    ltm = LongTermMemory(str(tmp_path / "ltm.json"))
    tools = MagicMock(spec=ToolManager)
    tools.execute_tool.side_effect = [
        {"status": "success", "window": {"hwnd": 1, "title": "Notepad", "process_name": "notepad.exe"}, "element_count": 1, "elements": [{"index": 1, "control_type": "Button", "name": "Save", "automation_id": "", "enabled": True, "patterns": ["invoke"]}]},
        {"status": "success", "message": "Clicked Save"},
        {"status": "success", "window": {"hwnd": 1, "title": "Notepad", "process_name": "notepad.exe"}, "element_count": 1, "elements": []},
    ]

    planner = MagicMock(spec=TaskPlanner)
    dev = DeveloperAgent(mock_llm, tools)
    tester = TesterAgent(mock_llm, tools)
    ui = UiAgent(mock_llm, tools)
    executor = TaskExecutor(dev, tester, ui)
    reflection = ReflectionEngine(mock_llm, ltm)
    orch = OrchestratorAgent(mock_llm, stm, wm, ltm, planner, executor, reflection)

    # 1. Zero-LLM direct shortcut for listing windows
    with patch("sitara.tools.windows_uia.WindowsUIA.list_windows", return_value={
        "status": "success",
        "count": 1,
        "windows": [{"title": "Notepad", "process_name": "notepad.exe", "is_active": True}],
    }):
        win_res = orch.run_goal("list open windows")
    assert win_res["status"] == "success"
    assert "Notepad" in win_res["message"]
    planner.plan_goal.assert_not_called()

    # 2. Interactive Desktop UI task bypasses TaskPlanner completely
    ui_res = orch.run_goal("click Save in Notepad")
    assert ui_res["status"] == "success"
    assert "Saved." in ui_res["message"]
    planner.plan_goal.assert_not_called()


def test_face_engine_uses_vision_models_dir(tmp_path):
    with patch("sitara.vision.face_engine.FaceEngine._initialize_models"):
        engine = FaceEngine()
    assert os.path.normpath(engine.models_dir) == os.path.normpath(str(VISION_MODELS_DIR))
    assert os.path.normpath(os.path.dirname(engine.yunet_path)) == os.path.normpath(str(VISION_MODELS_DIR))
    assert os.path.normpath(os.path.dirname(engine.sface_path)) == os.path.normpath(str(VISION_MODELS_DIR))
