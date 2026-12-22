"""
SiTARA Floating Desktop Orb
Always-on-top circular Windows popup widget to trigger voice listening with a single click.
"""

import math
import os
import ctypes
import time
import textwrap
import sqlite3
from contextlib import closing
from tkinter.scrolledtext import ScrolledText
import json
from pathlib import Path
import threading
import tkinter as tk
import webbrowser
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageTk, ImageFont

import httpx

BASE_URL = os.environ.get("SITARA_URL", "http://127.0.0.1:8000").rstrip("/")
CHROMA_KEY = "#010101"
DESIGN_SIZE = 94
SIZE = round(DESIGN_SIZE * 1.3)
DESIGN_CENTER = DESIGN_SIZE // 2
POSITION = Path(__file__).resolve().parents[1] / "data" / "orb-position.json"
CENTER = SIZE // 2
HISTORY_DB = POSITION.parent / "db" / "history.db"


def read_history(limit):
    if not HISTORY_DB.is_file():
        return []
    with closing(sqlite3.connect(HISTORY_DB.as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
        return db.execute(
            "SELECT created_at, role, content FROM messages WHERE role IN ('user','assistant') "
            "ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()[::-1]

# Each state uses two light sources on opposite sides of the glass.
STATE_STYLES = {
    "idle": ("#50edff", "#bb69ff", "SiTARA"),
    "wake_detected": ("#64ffbf", "#448dff", "READY"),
    "listening": ("#57ffed", "#288aff", "LISTEN"),
    "transcribing": ("#88cdff", "#827bff", "HEARD"),
    "thinking": ("#ffcd6a", "#ff588e", "THINK"),
    "speaking": ("#adff84", "#10dfce", "SPEAK"),
    "waiting_reply": ("#5fffe6", "#2eafcf", "REPLY"),
    "live": ("#ff87c2", "#9354ff", "LIVE"),
    "offline": ("#9bacc7", "#555c7a", "OFFLINE"),
}

FRAMES = 48
SCALE = 2


@lru_cache(maxsize=2)
def _lens(hover):
    radius = 44 if hover else 41
    axis = (np.arange(DESIGN_SIZE * SCALE, dtype=np.float32) + .5) / SCALE - DESIGN_CENTER
    x, y = np.meshgrid(axis / radius, axis / radius)
    r = np.hypot(x, y)
    angle = np.arctan2(y, x)
    mask = Image.new("1", (SIZE, SIZE))
    radius = round(radius * SIZE / DESIGN_SIZE)
    ImageDraw.Draw(mask).ellipse((CENTER-radius, CENTER-radius,
                                  CENTER+radius-1, CENTER+radius-1), fill=1)
    return r, angle, mask


@lru_cache(maxsize=1)
def _orb_font():
    try:
        return ImageFont.truetype("seguisb.ttf", 10 * SCALE)
    except OSError:
        return ImageFont.load_default(size=10 * SCALE)


def _spark(draw, x, y, radius, fill):
    points = []
    for i in range(64):
        a = math.tau * i / 64
        points.append(((x + radius * math.cos(a)**3) * SCALE,
                       (y + radius * math.sin(a)**3) * SCALE))
    draw.polygon(points, fill=fill)


def orb_surface(state, hover, frame):
    """Render a seamless loop of refracted light around the voice indicator."""
    first, second, label = STATE_STYLES.get(state, STATE_STYLES["idle"])
    phase = math.tau * frame / FRAMES
    r, a, mask = _lens(hover)
    twist = a + .32 * math.sin(phase) + .42 * np.sin(3*a - phase)
    blend = .5 + .5 * np.cos(twist + 2.45)
    band = .755 + .085 * np.sin(3*a - phase) + .06 * np.sin(2*a + phase)
    back = .79 + .105 * np.sin(2*a - phase + 1.8)
    def glow(distance, width):
        return np.exp(-np.square(distance / width))
    light = (.07 + .26 * glow(r - band, .16) + .57 * glow(r - band, .033)
             + .55 * glow(r - back, .08) + .67 * glow(r - .976, .022))
    sheen = (.76 * glow(r - .952, .04) * (.5 + .5 * np.sin(3*a - phase))**5
             + .32 * glow(r - band, .012) + .13 * glow(r - .48, .24) * glow(a + 2, .6))
    c1, c2 = bytes.fromhex(first[1:]), bytes.fromhex(second[1:])
    # Keep light from crossing the white lettering as the bands rotate.
    rows, cols = np.ogrid[:r.shape[0], :r.shape[1]]
    contrast = 1 - .85 * glow((rows / SCALE - DESIGN_CENTER - 13), 7) * np.exp(
        -((cols / SCALE - DESIGN_CENTER) / 22)**8)
    channels = [base + (light * (b + (u-b)*blend) + 230 * sheen) * contrast
                for base, u, b in zip((5, 3, 22), c1, c2)]
    image = Image.fromarray(np.clip(np.stack(channels, axis=-1), 0, 255).astype("uint8"))
    draw = ImageDraw.Draw(image)
    x, y = DESIGN_CENTER, DESIGN_CENTER - 7
    if state in {"listening", "waiting_reply", "speaking", "live", "wake_detected"}:
        for i in range(-3, 4):
            h = 2 + (11 - 2.7*abs(i)) * (.64 + .36*math.cos(3*phase + i*1.45))
            px = (x + i*4.5)*SCALE
            draw.rounded_rectangle((px-3, (y-h)*SCALE, px+3, (y+h)*SCALE),
                                   radius=3, fill=first if abs(i)>1 else "white")
    elif state in {"thinking", "transcribing"}:
        for i in range(9):
            t = phase + i * math.tau / 9
            px, py = (x+10*math.cos(t))*SCALE, (y+10*math.sin(t))*SCALE
            d = 1.4 + i*.56
            draw.ellipse((px-d, py-d, px+d, py+d), fill=first if i<7 else "white")
    else:
        _spark(draw, x-2, y, 12 + 1.6*math.sin(phase), "#f6faff")
        _spark(draw, x+9, y-8, 4.8 - math.sin(phase), first)
        _spark(draw, x+7, y+6, 2.8, "#d5c2ff")
    if hover and state == "idle":
        label = "TAP"
    draw.text((x*SCALE, (DESIGN_CENTER+13)*SCALE), label, font=_orb_font(), anchor="mm", fill="#ffffff")
    image = image.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    return Image.composite(image, Image.new("RGB", image.size, CHROMA_KEY), mask)


class SitaraOrbApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("SiTARA Orb")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=CHROMA_KEY)
        self.root.wm_attributes("-transparentcolor", CHROMA_KEY)

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = sw - SIZE - 36
        y = sh - SIZE - 72
        try:
            px, py = json.loads(POSITION.read_text())
            x, y = max(0,min(int(px),sw-SIZE)), max(0,min(int(py),sh-SIZE))
        except (OSError, ValueError, TypeError):
            pass
        self.root.geometry(f"{SIZE}x{SIZE}+{x}+{y}")
        self._exclude_from_capture()
        # Clicking the orb must not take keyboard focus away from the user's app.
        if os.name == "nt":
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x08000000)
        self._caption_at = time.time()
        self.history_window = None
        self._recent = []
        self._history_limit = 100
        self._incoming_caption = None
        self._pages = []
        self._caption_until = 0
        self._paused_at = None
        self.subtitle = tk.Toplevel(self.root)
        self.subtitle.withdraw()
        self.subtitle.overrideredirect(True)
        if os.name == "nt":
            self.subtitle.update_idletasks()
            hwnd = user32.GetParent(self.subtitle.winfo_id()) or self.subtitle.winfo_id()
            user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x08000000)
        self.subtitle.attributes("-topmost", True)
        self.subtitle.configure(bg="#a78bfa")
        self.label = tk.Label(
            self.subtitle, bg="#111827", fg="#f8fafc", font=("Segoe UI", 13),
            wraplength=min(460, sw - 60), justify="center", padx=16, pady=10,
            cursor="hand2",
        )
        self.label.pack(padx=1, pady=1)
        self.label.bind("<Button-1>", lambda _: self._hide_caption())
        self.label.bind("<Button-3>", lambda _: self._show_history())
        self.label.bind("<Enter>", lambda _: setattr(self, "_paused_at", time.monotonic()))
        self.label.bind("<Leave>", self._resume_caption)

        self.canvas = tk.Canvas(
            self.root,
            width=SIZE,
            height=SIZE,
            bg=CHROMA_KEY,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack()

        self.voice_state = "idle"
        self.hover = False
        self._skins = {}
        self._last_frame = None
        self._pending = False
        self._last_tap = 0.0
        self.canvas.configure(cursor="hand2")
        self.canvas.bind("<Enter>",lambda _: setattr(self,"hover",True))
        self.canvas.bind("<Leave>",lambda _: setattr(self,"hover",False))
        self._orb_item = self.canvas.create_image(CENTER, CENTER)
        self._drag_start_x = 0
        self._drag_start_y = 0
        self._win_start_x = x
        self._win_start_y = y
        self._moved = False
        self._stop_flag = False
        self._client = httpx.Client(timeout=3.0, trust_env=False)

        # Right-click context menu
        self.menu = tk.Menu(self.root, tearoff=0, bg="#0f172a", fg="#e2e8f0", activebackground="#0d9488")
        self.menu.add_command(label="Listen Now", command=self._trigger_listen)
        self.menu.add_command(label="Reply history", command=self._show_history)
        self.menu.add_command(label="Stop Audio / Task", command=self._trigger_stop)
        self.menu.add_separator()
        self.menu.add_command(label="Open Dashboard", command=lambda: webbrowser.open(BASE_URL))
        self.menu.add_command(label="Close Orb", command=self._quit)

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", self._on_right_click)

        self._draw_orb()
        threading.Thread(target=self._poll_status_loop, daemon=True).start()
        self._animate()

    def _exclude_from_capture(self, window=None) -> None:
        """Excludes the floating orb HUD from desktop screenshots on Windows."""
        if os.name != "nt":
            return
        try:
            window = window or self.root
            window.update_idletasks()
            hwnd = int(window.winfo_id())
            parent = ctypes.windll.user32.GetParent(hwnd)
            target = parent or hwnd
            ctypes.windll.user32.SetWindowDisplayAffinity(ctypes.c_void_p(target), 0x00000011)
        except Exception:
            pass

    def _on_press(self, event) -> None:
        self._drag_start_x = event.x_root
        self._drag_start_y = event.y_root
        self._win_start_x = self.root.winfo_x()
        self._win_start_y = self.root.winfo_y()
        self._moved = False

    def _on_drag(self, event) -> None:
        dx = event.x_root - self._drag_start_x
        dy = event.y_root - self._drag_start_y
        if abs(dx) > 5 or abs(dy) > 5:
            self._moved = True
        if self._moved:
            x = max(0,min(self.root.winfo_screenwidth()-SIZE,self._win_start_x+dx))
            y = max(0,min(self.root.winfo_screenheight()-SIZE,self._win_start_y+dy))
            self.root.geometry(f"+{x}+{y}")
            if self._caption_until:
                self._position_caption(x, y)

    def _on_release(self, _event) -> None:
        if self._moved:
            try:
                POSITION.parent.mkdir(exist_ok=True)
                POSITION.write_text(json.dumps([self.root.winfo_x(), self.root.winfo_y()]))
            except OSError:
                pass
            return
        self._trigger_listen()

    def _on_right_click(self, event) -> None:
        self.menu.tk_popup(event.x_root, event.y_root)

    def _show_history(self):
        if self.history_window is None:
            win = self.history_window = tk.Toplevel(self.root)
            win.title("SiTARA · Reply history")
            win.geometry(f"{min(540, self.root.winfo_screenwidth()-40)}x{min(600, self.root.winfo_screenheight()-100)}")
            win.configure(bg="#111827")
            win.protocol("WM_DELETE_WINDOW", win.withdraw)
            win.bind("<Escape>", lambda _: win.withdraw())
            bar = tk.Frame(win, bg="#111827")
            bar.pack(fill="x", padx=16, pady=12)
            tk.Label(bar, text="Reply history", bg="#111827", fg="white",
                     font=("Segoe UI", 14, "bold")).pack(side="left")
            for label, action in [("Latest", self._refresh_history), ("Show older", self._older)]:
                tk.Button(bar, text=label, command=action, bg="#263248", fg="white",
                          relief="flat", padx=10, cursor="hand2").pack(side="right", padx=3)
            box = self.history_text = ScrolledText(win, wrap="word", font=("Segoe UI", 11),
                bg="#111827", fg="#f1f5f9", padx=18, pady=10, relief="flat", selectbackground="#475569")
            box.pack(fill="both", expand=True)
            for role, color in [("user", "#67e8f9"), ("assistant", "#c4b5fd")]:
                box.tag_configure(role, foreground=color, font=("Segoe UI", 10, "bold"), spacing3=4)
        self.history_window.deiconify()
        self._refresh_history()
        self._exclude_from_capture(self.history_window)
        self.history_window.lift()

    def _older(self):
        self._history_limit += 100
        self._refresh_history(latest=False)

    def _refresh_history(self, latest=True):
        box = self.history_text
        box.configure(state="normal")
        box.delete("1.0", "end")
        try:
            rows = read_history(self._history_limit)
        except sqlite3.Error:
            rows = []
            box.insert("end", "Archive unavailable. Click Latest to retry.\n\n")
        # Some direct commands return a reply without writing to conversation memory.
        for stamp, message in self._recent:
            if not any(role == "assistant" and text == message and abs(t-stamp) < 5
                       for t, role, text in rows):
                rows.append((stamp, "assistant", message))
        if not rows:
            box.insert("end", "No replies yet.")
        for stamp, role, text in sorted(rows, key=lambda row: row[0]):
            name = "You" if role == "user" else "SiTARA"
            when = time.strftime("%d %b %Y  %H:%M", time.localtime(stamp))
            box.insert("end", f"{name}   ·   {when}\n", role)
            box.insert("end", text.strip() + "\n\n")
        box.configure(state="disabled")
        box.yview_moveto(1 if latest else 0)

    def _trigger_listen(self) -> None:
        now = time.monotonic()
        if self._pending or now - self._last_tap < .65:
            return
        if self.voice_state in {"listening", "waiting_reply", "wake_detected", "transcribing", "thinking"}:
            return
        self._last_tap = now
        self._pending = True
        self.voice_state = "wake_detected"
        self._draw_orb()

        def _call():
            try:
                result = self._client.post(f"{BASE_URL}/voice/trigger").raise_for_status().json()
                self.voice_state = result.get("state") or "wake_detected"
            except (httpx.HTTPError, ValueError):
                self.voice_state = "offline"
            finally:
                self._pending = False

        threading.Thread(target=_call, daemon=True).start()

    def _trigger_stop(self) -> None:
        self._hide_caption()
        def _call():
            try:
                self._client.post(f"{BASE_URL}/stop")
            except Exception:
                pass

        threading.Thread(target=_call, daemon=True).start()

    def _poll_status_loop(self) -> None:
        import time

        while not self._stop_flag:
            try:
                resp = self._client.get(f"{BASE_URL}/voice/status")
                if self._pending:
                    time.sleep(.1)
                    continue
                if resp.status_code == 200:
                    data = resp.json()
                    self.voice_state = data.get("state", "idle")
                    if data.get("caption"):
                        self._incoming_caption = (data["caption_at"], data["caption"])
                else:
                    self.voice_state = "offline"
            except Exception:
                self.voice_state = "offline"
            time.sleep(.18 if self.voice_state != "idle" else .6)

    def _position_caption(self, x, y):
        width = self.subtitle.winfo_reqwidth()
        height = self.subtitle.winfo_reqheight()
        left = max(0, min(x + CENTER - width // 2, self.root.winfo_screenwidth() - width))
        top = y - height - 6 if y >= height + 6 else y + SIZE + 6
        self.subtitle.geometry(f"+{left}+{top}")

    def _resume_caption(self, _event):
        if self._paused_at is not None:
            self._caption_until += time.monotonic() - self._paused_at
            self._paused_at = None

    def _hide_caption(self):
        self._pages.clear()
        self._paused_at = None
        self._caption_until = 0
        self.subtitle.withdraw()

    def _update_caption(self):
        # Only the Tk thread touches the popup. Repeated polls must not restart it.
        incoming = self._incoming_caption
        now = time.monotonic()
        if incoming and incoming[0] > self._caption_at:
            self._caption_at, text = incoming
            self._recent.append(incoming)
            self._recent = self._recent[-100:]
            if self.history_window and self.history_window.winfo_viewable() and self.history_text.yview()[1] >= .99:
                self._refresh_history()
            self._pages = textwrap.wrap(" ".join(text.split()), width=110)
            if self._paused_at is not None:
                self._paused_at = now
        elif not self._caption_until or self._paused_at is not None or now < self._caption_until:
            return
        if not self._pages:
            self._hide_caption()
            return
        page = self._pages.pop(0)
        self.label.configure(text=page)
        self.subtitle.update_idletasks()
        self._position_caption(self.root.winfo_x(), self.root.winfo_y())
        self.subtitle.deiconify()
        self._exclude_from_capture(self.subtitle)
        self._caption_until = now + max(8, len(page) / 12)

    def _draw_orb(self) -> None:
        state = self.voice_state
        period = 5.0 if state == "idle" else 2.0
        frame = 0 if state == "offline" else int(time.monotonic() * FRAMES / period) % FRAMES
        key = state, self.hover, frame
        if key == self._last_frame:
            return
        self._last_frame = key
        if key not in self._skins:
            if len(self._skins) >= 3 * FRAMES:
                self._skins.pop(next(iter(self._skins)))
            self._skins[key] = ImageTk.PhotoImage(orb_surface(*key))
        self.canvas.itemconfigure(self._orb_item, image=self._skins[key])

    def _animate(self) -> None:
        if not self._stop_flag:
            self._update_caption()
            self._draw_orb()
            delay = 90 if self.voice_state in {"idle", "offline"} and not self.hover else 38
            self.root.after(delay, self._animate)

    def _quit(self) -> None:
        self._stop_flag = True
        try:
            self._client.close()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel.CreateMutexW(None, False, "Local\\SiTARA.FloatingOrb")
        if handle and ctypes.get_last_error() == 183:
            return
    app = SitaraOrbApp()
    app.run()


if __name__ == "__main__":
    main()
