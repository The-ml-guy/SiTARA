"""Short-lived voice context. No background screen monitoring or keyboard hooks."""
import re
import subprocess
import time
from dataclasses import dataclass

from sitara.core.safety_guard import SafetyGuard
from sitara.tools.windows_uia import WindowsUIA


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    process: str
    calculator: bool

    @classmethod
    def current(cls):
        win = WindowsUIA._resolve_window()
        if not win or not win["pid"] or win["title"].startswith("SiTARA"):
            return None
        proc = win["process_name"].lower()
        calc = proc in {"calculatorapp.exe", "calculator.exe"} or (
            proc == "applicationframehost.exe" and win["title"].lower() == "calculator")
        return cls(win["hwnd"], win["pid"], proc, calc)


@dataclass(frozen=True)
class VoiceTask:
    window: Window
    request: str
    updated: float

    def valid(self):
        return time.monotonic() - self.updated < 600 and self.window == Window.current()


def opening(text):
    return bool(re.match(r"^(open|launch|start|visit|go to|navigate to|switch to|focus|pull up|bring up)\s", text, re.I))


def remember_window(request, before=None, wait=False):
    """Only bind a launch to a new foreground app or an identifiable existing target."""
    deadline = time.monotonic() + (2.5 if wait else 0)
    expected = {
        "notepad": ("notepad.exe",), "paint": ("mspaint.exe",),
        "task manager": ("taskmgr.exe",), "explorer": ("explorer.exe",),
        "cmd": ("cmd.exe", "windowsterminal.exe"),
        "powershell": ("powershell.exe", "windowsterminal.exe"),
        "terminal": ("powershell.exe", "windowsterminal.exe"),
    }
    target = re.sub(r"^(?:open|start|launch) ", "", request.casefold()).replace("note pad", "notepad")
    while True:
        win = Window.current()
        if win:
            name = win.process.removesuffix(".exe")
            matches = win != before or (name and name in request.lower()) or (win.calculator and "calc" in request.lower())
            if wait:
                matches = win.process in expected.get(target, ("chrome.exe", "msedge.exe", "chromium.exe"))
            if matches:
                return VoiceTask(win, request, time.monotonic())
        if time.monotonic() >= deadline:
            return None
        time.sleep(.08)


_FOLLOW = re.compile(
    r"^(?:add|subtract|multiply|divide|clear|type|write|append|insert|select|click|tap|"
    r"press|scroll|zoom|undo|redo|copy|paste|format|highlight|replace|sort|filter|"
    r"pause|resume|fast forward|rewind|skip|expand|collapse|bold|italicize|underline|"
    r"search|find|look up|go back|go forward|refresh|next|previous|save|rename|"
    r"make (?:it|that|this)|change (?:it|that|this)|do (?:it|that) again|"
    r"open (?:it|that|the (?:first|second|third|next|previous) one))\b", re.I)


def follow_up(text):
    if re.search(r"\b(?:in|on|using|via) (?:the )?(?:amazon|google|youtube|github|gmail|"
                 r"notepad|calculator|browser|chrome|edge|excel|word|paint|web)\b", text, re.I):
        return False
    return bool(_FOLLOW.match(text))


_WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
_OPS = {"+": "plusButton", "-": "minusButton", "*": "multiplyButton", "/": "divideButton"}
_NUMBER = r"\d{1,16}(?:\.\d{1,12})?"
_LAUNCH = re.compile(r"^(?:open|launch|start) (?:the )?(?:windows )?calc(?:ulator)?(?: app)?\b", re.I)


def calculation(text):
    """Parse a single binary operation or a continuation. Never evaluate arbitrary text."""
    text = text.casefold().strip().rstrip("?.! ")
    launch = _LAUNCH.match(text)
    if launch:
        text = text[launch.end():].lstrip(" ,")
        text = re.sub(r"^(?:and )?(?:then )?(?:do |calculate |compute |enter )?", "", text)
        if not text:
            return True, ""
    if text in {"clear", "clear it", "clear calculator", "reset calculator"}:
        return bool(launch), "clear"
    text = re.sub(r"^(?:calculate|compute|do) ", "", text)
    text = re.sub(r"^add (.+?) (?:to|and) (.+)$", r"\1 plus \2", text)
    text = re.sub(r"\b(?:" + "|".join(_WORDS) + r")\b", lambda m: str(_WORDS.index(m[0])), text)
    text = re.sub(r"(?<=\d) point (?=\d)", ".", text)
    text = re.sub(r"^(?:add|plus)\s*(?:\+|plus\b)?", "+", text)
    text = re.sub(r"^(?:subtract|minus)\s*-?", "-", text)
    text = re.sub(r"\b(?:times|multipl(?:y|ied)(?: (?:it|that))?(?: by)?|x)\b|×", "*", text)
    text = re.sub(r"\bdivide[d]?(?: (?:it|that))?(?: by)?\b|÷", "/", text)
    text = re.sub(r"\bplus\b", "+", text)
    text = re.sub(r"\bminus\b|−", "-", text)
    text = re.sub(r"\s*([+*/-])\s*", r"\1", text)
    if re.fullmatch(rf"(?:{_NUMBER})?[+*/-]{_NUMBER}", text):
        return bool(launch), text
    return None


def calculate(launch, expression, task, cancelled):
    """Use the Calculator display as the accumulator, including manual edits."""
    if launch:
        previous = {w["hwnd"] for w in WindowsUIA.list_windows()["windows"]}
        subprocess.Popen(["calc.exe"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not cancelled():
            win = Window.current()
            if win and win.calculator and win.hwnd not in previous:
                break
            time.sleep(.08)
        else:
            return None, "I couldn't confirm a new Calculator window. Bring it forward and say 'use this window'."
    else:
        if not task or not task.valid() or not task.window.calculator:
            return None, "Bring Calculator to the front and say 'use this window' first."
        win = task.window
    guard = SafetyGuard.get_instance()
    guard.begin_session()
    try:
        _, mod = WindowsUIA._ensure_com_and_uia()
        deadline = time.monotonic() + 3
        while True:
            if cancelled() or win != Window.current():
                return None, "Calculator lost focus or the task stopped."
            _, pairs = WindowsUIA._walk_controls(win.hwnd, 150, 16)
            controls = {info["automation_id"]: node for info, node in pairs}
            if "CalculatorResults" in controls and "equalButton" in controls:
                break
            if time.monotonic() >= deadline:
                return None, "Switch Calculator to Standard mode and try again."
            time.sleep(.1)
        buttons = []
        if expression == "clear" or (expression and expression[0].isdigit()):
            buttons.append("clearButton")
        if expression and expression != "clear":
            for char in expression:
                buttons.append(_OPS.get(char, "decimalSeparatorButton" if char == "." else f"num{char}Button"))
            buttons.append("equalButton")
        for button in buttons:
            pattern = WindowsUIA._get_pattern(controls[button], mod.UIA_InvokePatternId,
                                              mod.IUIAutomationInvokePattern)
            if not pattern or cancelled() or guard.check_safe_to_act() or win != Window.current():
                return None, "Calculation interrupted. Check the Calculator display."
            pattern.Invoke()
            time.sleep(.045)
        time.sleep(.08)
        display = controls["CalculatorResults"].CurrentName.strip()
        return win, "Calculator: " + re.sub(r"^display is\s*", "", display, flags=re.I)
    finally:
        guard.end_session()
