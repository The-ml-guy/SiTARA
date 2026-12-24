"""Short-lived voice context. No background screen monitoring or keyboard hooks."""
import re
import subprocess
import time
from dataclasses import dataclass
from decimal import Decimal, DecimalException, localcontext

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
        return cls.from_info(WindowsUIA._resolve_window())

    @classmethod
    def from_info(cls, win):
        if not win or not win.get("pid") or win["title"].startswith("SiTARA"):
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
_TARGET = re.compile(r" (?:in|on|using) (?:the )?(?:windows )?calc(?:ulator)?(?: app)?$", re.I)
_READ_DISPLAY = re.compile(
    r"(?:(?:it|(?:the )?calculator)(?:['’]s| is) )?(?:already )?(?:visible|open|in front)|"
    r"(?:read|check|show me) (?:the )?(?:result|display|answer)|"
    r"what(?:['’]s| is) (?:the )?(?:result|answer)|what does it (?:show|say|display|read)|"
    r"(?:is (?:it|the calculation) (?:done|complete)|did you (?:do|calculate|enter|finish) it)", re.I)
_CALC_DISPLAY = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?(?:"
    r"what does (?:the )?calculator (?:show|say|display|read)|"
    r"what(?:['’]s| is) (?:on (?:the )?calculator(?: display)?|(?:the )?calculator showing)|"
    r"(?:read|check|show me) (?:the )?calculator(?: display| result)?)", re.I)
_MATH_START = re.compile(
    r"^(?:go[, ]+)?(?:plus|minus|negative|times|multiply|divide|calculate|compute)\b|"
    r"^(?:add|subtract)\b\s*(?:$|[+\d-]|(?:" + "|".join(_WORDS) + r")\b)|^[+*/-]", re.I)


def unrelated_calculator_action(text):
    """An instruction with its own destination should never be sent to Calculator."""
    return bool(re.match(r"^(?:add|subtract)\b", text, re.I) and (
        not _MATH_START.match(text)
        or re.search(r"\b(?:to|from|into)\s+(?:my |the |a )?[a-z]", text, re.I)
    ))


def calculator_request(text, bound):
    """Distinguish a readback, a calculation, and unrelated conversation."""
    text = text.strip().rstrip("?.! ")
    if _CALC_DISPLAY.fullmatch(text) or (bound and _READ_DISPLAY.fullmatch(text)):
        return False, ""
    request = calculation(text)
    if request:
        return request
    if unrelated_calculator_action(text):
        return None
    launch = _LAUNCH.match(text)
    if ((launch and re.match(r"[, ]+(?:and )?(?:then )?(?:do|compute|calculate|enter)\b",
                             text[launch.end():], re.I))
            or (_TARGET.search(text) and re.match(r"^(?:calculate|compute|do|calculation)\b", text, re.I))
            or (bound and _MATH_START.match(text))):
        raise ValueError("Incomplete Calculator command")
    return None


def calculation(text):
    """Parse a bounded sequence of Calculator keys, never arbitrary code."""
    text = " ".join(text.casefold().split()).rstrip("?.! ")
    text = re.sub(r"^(?:(?:can|could|would|will) you )?(?:please |kindly )?", "", text)
    text = re.sub(r"[, ]+(?:please|for me)$", "", text)
    launch = _LAUNCH.match(text)
    target = _TARGET.search(text)
    fresh = bool(launch or target or re.match(r"^(?:do|calculate|compute|calculation) ", text))
    if target:
        text = text[:target.start()]
    if launch:
        text = text[launch.end():].lstrip(" ,")
        text = re.sub(r"^(?:and )?(?:then )?(?:do |calculate |compute |enter )?", "", text)
        if not text:
            return True, ""
    if text in {"clear", "clear it", "clear calculator", "reset calculator"}:
        return bool(launch or target), "clear"
    text = re.sub(r"^(?:go[, ]+|calculate |compute |do |calculation )", "", text)
    # A signed first operand starts a new expression. "Subtract two" and
    # a standalone "minus two" follow-up still use the displayed value.
    relative = text.startswith("subtract")
    if text.startswith("negative "):
        fresh = True
        text = "-" + text.removeprefix("negative ")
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
    if text.startswith("-") and not relative and (fresh or re.search(r"[+*/-]", text[1:])):
        # Leading zero also tells the button driver to clear any previous result.
        text = "0" + text
    if len(text) <= 120 and re.fullmatch(rf"(?:{_NUMBER})?(?:[+*/-]{_NUMBER}){{1,24}}", text, re.ASCII):
        return bool(launch or target), text
    return None


def _open_calculator(cancelled):
    """Use a confirmed foreground Calculator or focus the window created by this launch."""
    before = WindowsUIA.list_windows()["windows"]
    previous = {w["hwnd"] for w in before}
    known = {Window.from_info(w) for w in before}
    current = Window.current()
    if current and current.calculator and current in known:
        return current
    if cancelled():
        return None
    subprocess.Popen(["calc.exe"])
    deadline = time.monotonic() + 5
    attempted = set()
    while time.monotonic() < deadline and not cancelled():
        current = Window.current()
        if current and current.calculator and (current.hwnd not in previous or current in known):
            return current
        # Windows can open Calculator behind the orb, or expose its frame before the controls.
        for info in WindowsUIA.list_windows()["windows"]:
            if info["hwnd"] in previous or info["hwnd"] in attempted:
                continue
            candidate = Window.from_info(info)
            if candidate and candidate.calculator and not cancelled():
                attempted.add(candidate.hwnd)
                WindowsUIA.focus_window(candidate.hwnd)
                if Window.current() == candidate:
                    return candidate
        time.sleep(.08)
    return None


def _display(controls):
    return re.sub(r"^display is\s*", "", controls["CalculatorResults"].CurrentName.strip(), flags=re.I)


def _number(display):
    value = display.replace("−", "-").replace(",", "")
    if re.fullmatch(r"[+-]?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?", value):
        return Decimal(value)
    return None


def _expected(expression, initial):
    """Standard Calculator applies each operator immediately, from left to right."""
    if expression == "clear":
        return Decimal(0)
    parts = re.split(r"([+*/-])", expression)
    value = Decimal(parts[0]) if parts[0] else _number(initial)
    if value is None:
        return None
    with localcontext() as context:
        context.prec = 40
        ops = {"+": context.add, "-": context.subtract, "*": context.multiply, "/": context.divide}
        for op, operand in zip(parts[1::2], parts[2::2]):
            value = ops[op](value, Decimal(operand))
    return value


def calculate(launch, expression, task, cancelled):
    """Use the Calculator display as the accumulator, including manual edits."""
    if launch:
        win = _open_calculator(cancelled)
        if not win:
            return None, "I couldn't confirm a new Calculator window or focus an existing one. Bring it forward and say 'use this window'."
    else:
        if not task or not task.valid() or not task.window.calculator:
            return None, "Bring Calculator to the front and say 'use this window' first."
        win = task.window
    guard = SafetyGuard.get_instance()

    def interruption():
        if cancelled():
            return "Calculation stopped. Check the Calculator display."
        blocked = guard.check_safe_to_act()
        if blocked:
            return blocked["message"]
        if win != Window.current():
            return "Calculator lost focus. Check its display before retrying."
        return None

    guard.begin_session()
    try:
        _, mod = WindowsUIA._ensure_com_and_uia()
        deadline = time.monotonic() + 3
        while True:
            if reason := interruption():
                return None, reason
            _, pairs = WindowsUIA._walk_controls(win.hwnd, 150, 16)
            controls = {info["automation_id"]: node for info, node in pairs}
            if "CalculatorResults" in controls and "equalButton" in controls:
                break
            if time.monotonic() >= deadline:
                return None, "Switch Calculator to Standard mode and try again."
            time.sleep(.1)
        initial = _display(controls)
        if not expression:
            if not initial or cancelled() or win != Window.current():
                return None, "I couldn't verify the Calculator display."
            return win, "Calculator: " + initial
        try:
            expected = _expected(expression, initial)
        except DecimalException:
            return None, "I can't calculate that expression. Check the numbers and divisor."
        if expected is None:
            return None, "I couldn't read a starting number from Calculator."
        buttons = []
        if expression == "clear" or expression[0].isdigit():
            buttons.append("clearButton")
        if expression != "clear":
            for char in expression:
                buttons.append(_OPS.get(char, "decimalSeparatorButton" if char == "." else f"num{char}Button"))
            buttons.append("equalButton")
        if not all(button in controls for button in buttons):
            return None, "Switch Calculator to Standard mode and try again."
        for button in buttons:
            pattern = WindowsUIA._get_pattern(controls[button], mod.UIA_InvokePatternId,
                                              mod.IUIAutomationInvokePattern)
            if not pattern:
                return None, "I couldn't press a Calculator button. Check the display."
            if reason := interruption():
                return None, reason
            pattern.Invoke()
            time.sleep(.045)
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            if reason := interruption():
                return None, reason
            display = _display(controls)
            actual = _number(display)
            if actual is not None and abs(actual - expected) <= abs(expected) * Decimal("1e-16"):
                return win, "Calculator: " + display
            time.sleep(.05)
        return None, "I couldn't verify the result on the Calculator display."
    finally:
        guard.end_session()
