"""Little Nasko: the character that lives on your desktop, outside the main window. How he looks is in buddy_art, how he moves in buddy_moves.

Runs as its own process (python -m nasko.buddy), started by the server. Click him to talk, double-click to type, right-click for
the menu, drag him around. He shows what Nasko is doing and says, and hides while a full-screen game or film is running.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import queue
import random
import threading
import time
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageTk

from . import buddy_art as art
from . import config, guard, proactive
from .buddy_moves import ACTS, Mover, Win

KEY = "#010203"                 # this colour becomes see-through on Windows
CARD, EDGE, TEXT, SOFT = "#17181d", "#343744", "#eceef3", "#9aa1b0"
SCALES = {"small": 2, "medium": 3, "large": 4}
FPS = 24
SAVE = config.DATA_DIR / "buddy.json"
TITLE = "NaskoJarvis buddy"     # contains "NaskoJarvis", so Nasko's own mouse tools refuse to click here


class Link(threading.Thread):
    """The connection to the server. Messages arrive in `inbox`; closes the app if the server is gone for good."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.inbox: queue.Queue = queue.Queue()
        self.ws = None

    def run(self) -> None:
        from websockets.sync.client import connect

        lost, url = time.time(), f"ws://127.0.0.1:{config.PORT}/buddy?key={os.getenv('NASKO_BUDDY_KEY', '')}"
        while time.time() - lost < 15:
            try:
                try:
                    ws = connect(url, open_timeout=5, proxy=None)
                except TypeError:       # older websockets without proxy support
                    ws = connect(url, open_timeout=5)
                with ws:
                    self.ws = ws
                    for raw in ws:
                        self.inbox.put(json.loads(raw))
            except Exception:
                pass
            if self.ws:
                self.ws, lost = None, time.time()
            time.sleep(1)
        self.inbox.put({"type": "quit"})

    def send(self, **msg) -> None:
        ws = self.ws
        if ws:
            try:
                ws.send(json.dumps(msg))
            except Exception:
                pass


class Bubble:
    """A speech bubble above his head, with Allow / Deny buttons when he needs an answer."""

    def __init__(self, app: "Buddy") -> None:
        self.app = app
        self.win = tk.Toplevel(app.root, bg=KEY)
        app.dress(self.win)
        self.canvas = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack()
        size = max(10, round(10.5 * app.dpi))
        self.font = tkfont.Font(family="Segoe UI", size=-round(size * 1.33))
        self.bold = tkfont.Font(family="Segoe UI Semibold", size=-round(size * 1.33))
        self.text, self.until, self.confirm, self.accent = "", 0.0, "", art.MOODS["idle"]
        self.canvas.tag_bind("yes", "<Button-1>", lambda e: self._reply(True))
        self.canvas.tag_bind("no", "<Button-1>", lambda e: self._reply(False))
        self.canvas.tag_bind("card", "<Button-1>", lambda e: None if self.confirm else self.hide())
        self.win.withdraw()

    @property
    def shown(self) -> bool:
        return bool(self.text)

    def show(self, text: str, mood: str = "idle", seconds: float = 0, confirm: str = "") -> None:
        if self.confirm and not confirm:
            return                      # a question stays until it's answered
        self.text, self.confirm = " ".join(text.split()) if not confirm else text.strip(), confirm
        self.accent = art.MOODS.get(mood, art.MOODS["idle"])
        self.until = time.time() + (seconds or min(18, 4 + len(self.text) / 16)) if not confirm else math.inf
        self._draw()

    def hide(self) -> None:
        self.text = self.confirm = ""
        self.app.put_away(self.win)

    def _reply(self, ok: bool) -> None:
        self.app.link.send(type="confirm_reply", id=self.confirm, ok=ok)
        self.confirm = self.app.mood = ""
        self.hide()

    def _draw(self) -> None:
        c, d = self.canvas, self.app.dpi
        c.delete("all")
        pad, wrap, tail = round(13 * d), round(270 * d), round(9 * d)
        text = self.text if len(self.text) < 520 else self.text[:517] + "..."
        item = c.create_text(pad + 2, pad, text=text, font=self.font, fill=TEXT, width=wrap, anchor="nw", tags="card")
        x0, y0, x1, y1 = c.bbox(item)
        w, h = max(x1 + pad, round(90 * d)), y1 + pad
        if self.confirm:
            bh = round(32 * d)
            w = max(w, round(230 * d))
            half = (w - 3 * pad) // 2
            for tag, label, x, fill, ink in (("no", "Deny", pad, "#2a2c36", TEXT), ("yes", "Allow", 2 * pad + half, self.accent, "#101116")):
                self._round(x, h, x + half, h + bh, 8 * d, fill, fill, tag)
                c.create_text(x + half / 2, h + bh / 2, text=label, font=self.bold, fill=ink, tags=tag)
            h += bh + pad
        self._round(1, 1, w - 1, h - 1, 12 * d, CARD, self.accent, "card", max(1, round(1.5 * d)))
        m = w / 2
        c.create_polygon(m - tail, h - 2, m + tail, h - 2, m, h + tail, fill=CARD, outline="", tags=("card", "tail"))
        c.create_line(m - tail, h - 1, m, h + tail, m + tail, h - 1, fill=self.accent, width=max(1, round(1.5 * d)), tags=("card", "tail"))
        c.tag_lower("card")
        c.tag_raise(item)
        self.size, self.tail = (round(w), round(h + tail + 2)), True
        c.config(width=self.size[0], height=self.size[1])
        self.place()
        if not self.app.hidden:
            self.win.deiconify()
            self.app.no_focus(self.win)

    def _round(self, x0, y0, x1, y1, r, fill, line, tag, width=1) -> None:
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        self.canvas.create_polygon(pts, smooth=True, fill=fill, outline=line, width=width, tags=tag)

    def place(self) -> None:
        """Above his head, or beside him when he is near the top of the screen."""
        if not self.shown:
            return
        a = self.app
        left, top, right, bottom = a.area
        x, y = a.x + a.w / 2 - self.size[0] / 2, a.y + 6 * a.scale - self.size[1]
        above = y >= top + 2
        if not above:
            room = a.x + a.w + self.size[0] < right - 4
            x, y = (a.x + a.w - 2 * a.scale) if room else (a.x - self.size[0] + 2 * a.scale), max(top + 6, a.y + 12 * a.scale)
        if above != self.tail:
            self.tail = above
            self.canvas.itemconfig("tail", state="normal" if above else "hidden")
        x = min(max(x, left + 4), right - self.size[0] - 4)
        self.win.geometry(f"+{round(x)}+{round(min(y, bottom - self.size[1]))}")


class Strip:
    """One line of text over everything, that the mouse goes straight through: game stats at the top, or captions at the bottom."""

    def __init__(self, app: "Buddy", where: str) -> None:
        self.app, self.where, self.until, self.on = app, where, 0.0, False
        self.win = tk.Toplevel(app.root, bg=CARD)
        self.win.withdraw()
        app.dress(self.win)
        self.win.config(bg=CARD)
        if config.IS_WINDOWS:
            self.win.attributes("-alpha", 0.86)
        big = where == "bottom"
        self.label = tk.Label(self.win, bg=CARD, fg=TEXT, justify="center" if big else "left", padx=round(12 * app.dpi), pady=round((8 if big else 4) * app.dpi),
                              font=tkfont.Font(family="Segoe UI Semibold" if big else "Consolas", size=-round((22 if big else 14) * app.dpi)),
                              wraplength=round(900 * app.dpi) if big else 0)
        self.label.pack()

    def show(self, text: str, seconds: float) -> None:
        self.until = time.time() + seconds
        if self.label.cget("text") != text:
            self.label.config(text=text)
            self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        sw, sh = self.app.root.winfo_screenwidth(), self.app.root.winfo_screenheight()
        x, y = ((sw - w) // 2, sh - h - round(90 * self.app.dpi)) if self.where == "bottom" else (sw - w - 10, 10)
        self.win.geometry(f"+{x}+{y}")
        if not self.on:
            self.on = True
            self.win.deiconify()
        self.app.no_focus(self.win, through=True)

    def tick(self, now: float) -> None:
        if self.on and now > self.until:
            self.on = False
            self.app.put_away(self.win)


class Pointer:
    """An arrow and a ring over the thing the user should click. The mouse goes straight through."""

    def __init__(self, app: "Buddy") -> None:
        self.app, self.until, self.on, self.at, self.photo = app, 0.0, False, (0, 0), None
        self.win = tk.Toplevel(app.root, bg=KEY)
        self.win.withdraw()
        app.dress(self.win)
        self.label = tk.Label(self.win, bg=KEY, bd=0, highlightthickness=0)
        self.label.pack()

    def show(self, fx: float, fy: float, text: str, seconds: float) -> None:
        sw, sh = self.app.root.winfo_screenwidth(), self.app.root.winfo_screenheight()
        x, y, d = round(fx * sw), round(fy * sh), self.app.dpi
        self.photo, dx, dy = art_pointer(text, d, left=x > sw * .6, up=y > sh * .6)
        self.label.config(image=self.photo)
        self.at, self.until, self.on = (x - dx, y - dy), time.time() + seconds, True
        self.win.geometry(f"+{self.at[0]}+{self.at[1]}")
        self.win.deiconify()
        self.app.no_focus(self.win, through=True)

    def hide(self) -> None:
        if self.on:
            self.on = False
            self.app.put_away(self.win)

    def tick(self, now: float) -> None:
        if not self.on:
            return
        if now > self.until:
            self.hide()
            return
        k = round(abs(math.sin(now * 3.2)) * 7 * self.app.dpi)          # it bobs towards the target
        self.win.geometry(f"+{self.at[0]}+{self.at[1] + k}")


class Sheet:
    """Translated words laid over the originals. The mouse goes straight through; any click or key takes them away."""

    def __init__(self, app: "Buddy") -> None:
        self.app, self.until, self.on = app, 0.0, False
        self.win = tk.Toplevel(app.root, bg=KEY)
        self.win.withdraw()
        app.dress(self.win)
        self.canvas = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

    def show(self, box: list, words: list, seconds: float) -> None:
        x, y, w, h = box
        c, d = self.canvas, self.app.dpi
        c.delete("all")
        c.config(width=w, height=h)
        for l, t, r, b, text in words:
            big = max(11 * d, min(30 * d, (b - t) * 0.72))
            wide = max(r - l, 70 * d)
            while True:                     # smaller letters until it fits
                f = tkfont.Font(family="Segoe UI Semibold", size=-round(big))
                lines = max(1, math.ceil(f.measure(text) / max(1, wide - 8)))
                if lines * f.metrics("linespace") <= max(b - t, 18 * d) * 1.35 or big <= 11 * d:
                    break
                big *= 0.88
            item = c.create_text(l + 5, t + 2, text=text, font=f, fill="#ffffff", width=wide, anchor="nw")
            x0, y0, x1, y1 = c.bbox(item)
            c.tag_lower(c.create_rectangle(min(l, x0 - 4), min(t, y0 - 2), max(r, x1 + 4), max(b, y1 + 2), fill="#15161b", outline="#3a3e4c"), item)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.until, self.on = time.time() + seconds, True
        self.win.deiconify()
        self.app.no_focus(self.win, through=True)

    def hide(self) -> None:
        if self.on:
            self.on = False
            self.app.put_away(self.win)

    def tick(self, now: float) -> None:
        if self.on and now > self.until:
            self.hide()


class Magic:
    """The little menu for highlighted text. Clicking it never takes the keyboard away from the program with the text."""

    def __init__(self, app: "Buddy") -> None:
        self.app, self.id, self.until, self.at = app, "", 0.0, (0, 0)
        self.win = tk.Toplevel(app.root, bg=EDGE)
        self.win.withdraw()
        app.dress(self.win)
        self.win.config(bg=EDGE)
        self.box = tk.Frame(self.win, bg=CARD)
        self.box.pack(padx=1, pady=1)
        d = app.dpi
        self.font = tkfont.Font(family="Segoe UI", size=-round(14 * d))
        self.bold = tkfont.Font(family="Segoe UI Semibold", size=-round(14 * d))

    def _clear(self) -> None:
        for w in self.box.winfo_children():
            w.destroy()

    def _button(self, parent, label: str, choice: str, strong: bool = False, side: str = "") -> None:
        d, bg = self.app.dpi, "#e4e9f1" if strong else CARD if not side else "#2a2c36"
        b = tk.Label(parent, text=label, font=self.bold if strong else self.font, bg=bg, fg="#101116" if strong else TEXT, anchor="center" if side else "w", padx=round(13 * d), pady=round(6 * d), cursor="hand2")
        b.pack(side=side, padx=(0, round(7 * d))) if side else b.pack(fill="x")
        b.bind("<Enter>", lambda e: b.config(bg="#ffffff" if strong else "#2d303b"))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        b.bind("<Button-1>", lambda e: self.hide() if choice == "close" else self.app.link.send(type="menu_pick", id=self.id, choice=choice))

    def _head(self, text: str) -> None:
        d = self.app.dpi
        tk.Label(self.box, text=text, font=self.font, bg=CARD, fg=SOFT, anchor="w", justify="left", wraplength=round(330 * d), padx=round(13 * d), pady=round(8 * d)).pack(fill="x")

    def show(self, mid: str, text: str, choices: list) -> None:
        self.id, self.until = mid, time.time() + 20
        self.at = self.app.root.winfo_pointerxy()
        self._clear()
        self._head(text)
        for key, label in choices:
            self._button(self.box, label, key)
        self._place()

    def busy(self) -> None:
        self.until = time.time() + 60
        self._clear()
        self._head("One moment...")
        self._place()

    def done(self, text: str, buttons: list) -> None:
        d = self.app.dpi
        self.until = time.time() + max(20, len(text) / 9)
        self._clear()
        tk.Label(self.box, text=text, font=self.font, bg=CARD, fg=TEXT, anchor="w", justify="left", wraplength=round(420 * d), padx=round(13 * d), pady=round(11 * d)).pack(fill="x")
        row = tk.Frame(self.box, bg=CARD)
        row.pack(fill="x", padx=round(13 * d), pady=(0, round(11 * d)))
        for i, (key, label) in enumerate(buttons):
            self._button(row, label, key, strong=i == 0, side="left")
        self._button(row, "Close", "close", side="left")
        self._place()

    def _place(self) -> None:
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        l, t, r, b = self.app.work_area()
        x, y = min(max(l + 6, self.at[0] + 8), r - w - 6), self.at[1] + 14
        if y + h > b - 6:
            y = max(t + 6, self.at[1] - h - 10)
        self.win.geometry(f"+{x}+{y}")
        self.win.deiconify()
        self.app.no_focus(self.win)

    def hide(self) -> None:
        if self.id:
            self.id = ""
            self.app.put_away(self.win)

    def tick(self, now: float) -> None:
        if self.id and now > self.until:
            self.hide()


def art_pointer(text: str, d: float, left: bool, up: bool):
    """(picture, how far inside it the target is). Hard edges only: half see-through pixels would look black."""
    from PIL import ImageDraw, ImageFont

    try:
        f = ImageFont.truetype("seguisb.ttf", round(17 * d))
    except OSError:
        f = ImageFont.load_default(round(17 * d))
    lines, line = [], ""
    for w in text.split():
        if line and f.getlength(f"{line} {w}") > 300 * d:
            lines, line = [*lines, line], w
        else:
            line = f"{line} {w}".strip()
    lines.append(line)
    r, arm, pad = round(27 * d), round(58 * d), round(11 * d)
    tw, th = round(max(f.getlength(x) for x in lines)) + pad * 2, round(len(lines) * 23 * d) + pad * 2
    W, H = r * 2 + arm + tw, r * 2 + arm + th
    img = Image.new("RGB", (W, H), KEY)
    g = ImageDraw.Draw(img)
    cx, cy = W - r - 2 if left else r + 2, H - r - 2 if up else r + 2
    sx, sy = -1 if left else 1, -1 if up else 1
    for width, color in ((round(8 * d), "#101116"), (round(4 * d), "#ffd640")):
        o = (round(8 * d) - width) // 2
        g.ellipse((cx - r + o, cy - r + o, cx + r - o, cy + r - o), outline=color, width=width)
        a, b = (cx + sx * r * .85, cy + sy * r * .85), (cx + sx * (r * .7 + arm), cy + sy * (r * .7 + arm))
        g.line((*a, *b), fill=color, width=width + round(2 * d))
    bx = round(cx + sx * (r * .7 + arm) - (tw if left else 0))
    by = round(cy + sy * (r * .7 + arm) - (th if up else 0))
    bx, by = max(0, min(W - tw, bx)), max(0, min(H - th, by))
    g.rounded_rectangle((bx, by, bx + tw - 1, by + th - 1), round(10 * d), fill="#17181d", outline="#ffd640", width=max(2, round(2 * d)))
    for i, x in enumerate(lines):
        g.text((bx + pad, by + pad + i * 23 * d), x, font=f, fill="#ffffff")
    return ImageTk.PhotoImage(img), cx, cy


class Buddy:
    def __init__(self) -> None:
        if config.IS_WINDOWS:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
            except Exception:
                pass
        self.root = tk.Tk()
        self.root.title(TITLE)
        self.dpi = max(1.0, self.root.winfo_fpixels("1i") / 96)
        self.dress(self.root)
        self.label = tk.Label(self.root, bg=KEY, bd=0, highlightthickness=0)
        self.label.pack()
        self.link = Link()

        saved = {}
        try:
            saved = json.loads(SAVE.read_text())
        except (OSError, ValueError):
            pass
        self.wander, self.size_name = bool(saved.get("wander", True)), saved.get("size", "")
        self.outfit = saved.get("outfit", "auto")
        self.area = self.work_area()
        self.move_ = Mover(self.area, 3)
        self.set_size(self.size_name if self.size_name in SCALES else config.BUDDY_SIZE)
        self.move_.x = float(min(max(saved.get("x", self.area[2] - self.w - 60), self.area[0]), self.area[2] - self.w))
        self.pin = saved.get("y") if not self.wander else None          # "stay here" can keep him in mid air
        self.move_.y = self.move_.floor if self.pin is None else min(float(self.pin), self.move_.floor)

        self.state, self.focus, self.mood, self.mood_until = "asleep", False, "", 0.0
        self.tick_no, self.next_idea, self.last_seen = 0, time.time() + 12, time.time()
        self.hidden, self.gone, self.live = False, False, False
        self.tool, self.speech, self.drag, self.click_job = "", "", None, None
        self.sign, self.sign_until = "", 0.0
        self.pets: list[float] = []
        self.cache: dict = {}
        self.entry: tk.Toplevel | None = None
        self.clock = time.time()
        self.bubble = Bubble(self)
        self.stats, self.captions, self.pointer = Strip(self, "top"), Strip(self, "bottom"), Pointer(self)
        self.magic, self.sheet = Magic(self), Sheet(self)
        self.move_.do("wave", 2.5)

        for seq, fn in (("<ButtonPress-1>", self.press), ("<B1-Motion>", self.move), ("<ButtonRelease-1>", self.release),
                        ("<Double-Button-1>", self.double), ("<Button-3>", self.menu), ("<Motion>", self.pet)):
            self.label.bind(seq, fn)
        self.no_focus(self.root)

    @property
    def x(self) -> float:
        return self.move_.x

    @property
    def y(self) -> float:
        return self.move_.y

    # ------------------------------------------------------------------ window plumbing

    def dress(self, win) -> None:
        """No border, always on top, see-through background."""
        win.title(TITLE)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.config(bg=KEY)
        if config.IS_WINDOWS:
            win.attributes("-transparentcolor", KEY)

    def no_focus(self, win, through: bool = False) -> None:
        """Never steal the keyboard from the app you're using, and stay out of Alt+Tab."""
        if not config.IS_WINDOWS:
            return
        try:
            from ctypes import wintypes

            win.update_idletasks()
            user32, hwnd = ctypes.windll.user32, wintypes.HWND(int(win.frame(), 16))  # type: ignore[attr-defined]
            get, put = user32.GetWindowLongPtrW, user32.SetWindowLongPtrW
            get.restype = put.restype = ctypes.c_ssize_t
            get.argtypes, put.argtypes = [wintypes.HWND, ctypes.c_int], [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            put(hwnd, -20, get(hwnd, -20) | 0x08000000 | 0x80 | (0x20 if through else 0))
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 4)      # "Show desktop" minimised him: come back without taking focus
            user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, ctypes.c_uint]
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0013)
        except Exception:
            pass

    def put_away(self, win) -> None:
        """Hide a window. One that Windows minimised first would leave a little title strip above the taskbar."""
        if config.IS_WINDOWS:
            try:
                from ctypes import wintypes

                user32, hwnd = ctypes.windll.user32, wintypes.HWND(int(win.frame(), 16))  # type: ignore[attr-defined]
                if user32.IsIconic(hwnd):
                    user32.ShowWindow(hwnd, 4)
                win.withdraw()
                user32.ShowWindow(hwnd, 0)
                return
            except Exception:
                pass
        win.withdraw()

    def work_area(self) -> tuple[int, int, int, int]:
        if config.IS_WINDOWS:
            from ctypes import wintypes

            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0):  # type: ignore[attr-defined]
                return r.left, r.top, r.right, r.bottom
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight() - 40

    def set_size(self, name: str) -> None:
        self.size_name = name if name in SCALES else "medium"
        self.scale = max(1, round(SCALES[self.size_name] * self.dpi))
        self.w, self.h = art.W * self.scale, art.H * self.scale
        self.move_.stop()
        self.move_.scale, self.cache = self.scale, {}
        if self.move_.mode in ("wall", "ceiling"):
            self.move_.let_go()

    def save(self) -> None:
        try:
            SAVE.write_text(json.dumps({"x": round(self.x), "y": self.pin, "wander": self.wander, "size": self.size_name, "outfit": self.outfit}))
        except OSError:
            pass

    # ------------------------------------------------------------------ mouse

    def press(self, e) -> None:
        self.drag = {"dx": e.x_root - self.x, "dy": e.y_root - self.y, "from": (e.x_root, e.y_root), "moved": False, "trail": []}

    def move(self, e) -> None:
        if not self.drag:
            return
        if abs(e.x_root - self.drag["from"][0]) + abs(e.y_root - self.drag["from"][1]) > 6 and not self.drag["moved"]:
            self.drag["moved"] = True
            self.move_.stop()
        if self.drag["moved"]:
            self.move_.mode, self.move_.perch = "air", 0
            self.move_.x, self.move_.y = e.x_root - self.drag["dx"], e.y_root - self.drag["dy"]
            self.drag["trail"] = self.drag["trail"][-5:] + [(time.time(), e.x_root, e.y_root)]

    def release(self, e) -> None:
        drag, self.drag = self.drag, None
        if drag and drag["moved"]:
            if self.wander:                         # let go while moving = throw him
                trail = [t for t in drag["trail"] if time.time() - t[0] < 0.15]
                dt = max(0.02, trail[-1][0] - trail[0][0]) if len(trail) > 1 else 1
                self.move_.throw(*((trail[-1][i] - trail[0][i]) / dt if len(trail) > 1 else 0 for i in (1, 2)))
            else:
                self.pin = round(self.y) if self.y < self.move_.floor - 12 else None
                if self.pin is None:
                    self.move_.mode, self.move_.y = "ground", self.move_.floor
            self.save()
        elif self.click_job is None:
            self.click_job = self.root.after(260, self.single)

    def single(self) -> None:
        self.click_job = None
        self.link.send(type="toggle")

    def double(self, e) -> None:
        if self.click_job:
            self.root.after_cancel(self.click_job)
        self.click_job = self.root.after(300, lambda: setattr(self, "click_job", None))     # swallow the second release
        self.ask()

    def pet(self, e) -> None:
        now = time.time()
        self.last_seen = now
        self.pets = [t for t in self.pets if now - t < 1.6] + [now]
        if len(self.pets) > 45:                 # stroked back and forth
            self.pets = []
            self.feel("happy", 3)

    def menu(self, e) -> None:
        style = {"tearoff": 0, "bg": CARD, "fg": TEXT, "activebackground": "#2d303b", "activeforeground": "#ffffff", "bd": 0}
        m = tk.Menu(self.root, **style)
        m.add_command(label="Stop listening" if self.state != "asleep" else "Talk to Nasko", command=lambda: self.link.send(type="toggle"))
        m.add_command(label="Type to Nasko...", command=self.ask)
        m.add_command(label="Stop watching my screen" if self.live else "Watch my screen", command=lambda: self.link.send(type="tool", name="watch_screen"))
        m.add_command(label="Clip that (last 30 seconds)", command=lambda: self.link.send(type="tool", name="clip_that"))
        m.add_separator()
        m.add_command(label="Open the main window", command=lambda: self.link.send(type="open"))
        for name, label in (("player", "Music"), ("arcade", "Play with Nasko"), ("room", "Nasko's Room"), ("studio", "Video Studio"), ("calendar", "Calendar"), ("todo", "To-do list"), ("notes", "Notes")):
            m.add_command(label=label, command=lambda n=name: self.link.send(type="app", app=n))
        m.add_separator()
        tricks, clothes, sizes = tk.Menu(m, **style), tk.Menu(m, **style), tk.Menu(m, **style)
        for label, fn in (("Climb the wall", lambda: self.trick("climb")), ("Climb a window", lambda: self.trick("window"))):
            tricks.add_command(label=label, command=fn)
        for act, label in (("dance", "Dance"), ("juggle", "Juggle"), ("pushup", "Push-ups"), ("spin", "Spin"), ("stretch", "Stretch"), ("read", "Read a book")):
            tricks.add_command(label=label, command=lambda a=act: self.trick(a))
        for o in ("auto", *art.OUTFITS):
            name = {"auto": "Automatic", "none": "Nothing", "bowtie": "Bow tie", "santa": "Santa hat", "headset": "Gaming headset"}.get(o, o.title())
            clothes.add_command(label=("• " if o == self.outfit else "   ") + name, command=lambda o=o: self.wear(o))
        for s in SCALES:
            sizes.add_command(label=("• " if s == self.size_name else "   ") + s.title(), command=lambda s=s: self.resize(s))
        m.add_cascade(label="Tricks", menu=tricks)
        m.add_cascade(label="Outfit", menu=clothes)
        m.add_cascade(label="Size", menu=sizes)
        m.add_command(label="Stay here" if self.wander else "Walk around", command=self.toggle_wander)
        m.add_separator()
        m.add_command(label="Hide little Nasko", command=self.quit)
        m.add_command(label="Quit Nasko", command=lambda: self.link.send(type="quit_app"))
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def toggle_wander(self) -> None:
        self.wander = not self.wander
        self.pin = None
        self.move_.stop()
        if not self.wander and self.move_.mode in ("wall", "ceiling"):
            self.move_.let_go()
        self.save()

    def wear(self, name: str) -> None:
        if name == "auto" or name in art.OUTFITS:
            self.outfit = name
            self.save()
            self.move_.do("spin")

    def dressed(self) -> str:
        if self.outfit != "auto":
            return self.outfit
        return art.season()

    def trick(self, name: str) -> None:
        self.next_idea = time.time() + 40
        if self.pin is not None:
            self.pin = None
            self.move_.let_go()
        if name in ("climb", "window"):
            self.look_at_windows()
            if not self.move_.aloft:
                self.move_.stop()
                if self.move_.mode in ("wall", "ceiling"):
                    self.move_.let_go()
            if name == "climb" or not self.move_.go_window():
                self.move_.go_edge()
        else:
            self.move_.do(name)

    def resize(self, name: str) -> None:
        feet = self.y + (art.FEET + 1) * self.scale
        self.set_size(name)
        self.move_.y = feet - (art.FEET + 1) * self.scale
        self.save()

    def quit(self) -> None:
        self.save()
        self.gone = True
        self.root.destroy()

    def ask(self) -> None:
        """A small box to type to him."""
        if self.entry:
            self.entry.destroy()
        d, win = self.dpi, tk.Toplevel(self.root, bg=art.SOLE)
        win.title(TITLE)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        box = tk.Entry(win, font=("Segoe UI", 11), bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat", width=34)
        box.pack(padx=2, pady=2, ipady=round(7 * d), ipadx=round(8 * d))
        self.entry = win

        def close(_=None) -> None:
            if self.entry is win:
                self.entry = None
            win.destroy()

        def go(_=None) -> None:
            text = box.get().strip()
            close()
            if text:
                self.link.send(type="text", text=text)
                self.bubble.show("On it...", "thinking", 25)

        box.bind("<Return>", go)
        box.bind("<Escape>", close)
        box.bind("<FocusOut>", lambda e: win.after(150, close))
        win.update_idletasks()
        x = min(max(self.x + self.w / 2 - win.winfo_width() / 2, self.area[0] + 4), self.area[2] - win.winfo_width() - 4)
        win.geometry(f"+{round(x)}+{round(max(self.area[1] + 4, self.y + 6 * self.scale - win.winfo_height()))}")
        win.lift()
        box.focus_force()

    # ------------------------------------------------------------------ messages from Nasko

    def feel(self, mood: str, seconds: float) -> None:
        self.mood, self.mood_until = mood, time.time() + seconds

    def handle(self, m: dict) -> None:
        kind = m["type"]
        if kind == "stats":
            self.stats.show(m["text"], 6)
            return
        if kind == "caption":
            self.captions.show(m["text"], m.get("seconds", 9))
            return
        if kind == "point":
            self.pointer.show(m["x"], m["y"], m.get("text", ""), m.get("seconds", 40))
            return
        if kind == "point_off":
            self.pointer.hide()
            return
        if kind == "sheet":
            self.sheet.show(m["box"], m["words"], m.get("seconds", 30))
            return
        if kind == "sheet_off":
            self.sheet.hide()
            return
        if kind == "menu":
            self.magic.show(m["id"], m["text"], m["choices"])
            return
        if kind in ("menu_busy", "menu_done", "menu_close"):
            if kind == "menu_close":
                self.magic.hide()
            elif m.get("id") == self.magic.id:
                self.magic.busy() if kind == "menu_busy" else self.magic.done(m["text"], m["buttons"])
            return
        self.last_seen = time.time()
        if kind == "quit":
            self.quit()
        elif kind == "hello":
            self.state, self.focus, self.live = m["state"], m["focus"], m.get("live", False)
            self.bubble.show(f"Hi {m['user']}! Click me to talk, double-click to type.", "happy", 7)
        elif kind == "state":
            if m["state"] != self.state and self.state == "speaking":
                self.bubble.until = time.time() + 4
            self.state, self.tool = m["state"], "" if m["state"] != "thinking" else self.tool
        elif kind == "focus":
            self.focus, self.sign_until = m["on"], m.get("until") or 0
        elif kind == "sign":
            self.sign, self.sign_until = m.get("text", ""), m.get("until") or 0
        elif kind == "watching":
            self.live = m["on"]
        elif kind == "speech":
            self.speech = (self.speech + m["text"])[-600:]
            shown = self.speech if len(self.speech) < 240 else "..." + self.speech[-240:].split(" ", 1)[-1]
            self.bubble.show(shown, "speaking", 14)
        elif kind == "turn_end":
            self.speech = ""
        elif kind == "interrupted":
            self.speech = ""
            self.bubble.hide()
        elif kind == "tool":
            self.tool = m["name"]
            self.feel("tool", 6)
            if not self.speech:
                self.bubble.show(self.tool.capitalize() + "...", "thinking", 5)
        elif kind == "bubble":
            self.feel(m.get("mood", "alert"), 6)
            self.bubble.show(m["text"], m.get("mood", "alert"), m.get("seconds", 0))
        elif kind == "level":
            self.feel("happy", 6)
            self.move_.do("dance", 5)
            self.bubble.show(m["text"], "happy", 9)
        elif kind == "confirm":
            self.feel("alert", 60)
            self.bubble.show(m["text"], "alert", confirm=m["id"])
        elif kind == "confirm_close":
            if self.bubble.confirm and self.bubble.confirm == m.get("id"):
                self.bubble.confirm = ""
                self.bubble.hide()
                self.mood = ""
        elif kind == "do":
            a = m["action"]
            if a == "hide":
                self.quit()
            elif a == "size":
                self.resize(m.get("value", "medium"))
            elif a == "outfit":
                self.wear(m.get("value", "auto"))
            elif a in ("wander", "stay"):
                if self.wander != (a == "wander"):
                    self.toggle_wander()
            elif a == "sleep":
                self.last_seen = 0
                self.move_.stop()
            elif a in ("climb", "window") or a in ACTS:
                self.trick(a)

    # ------------------------------------------------------------------ living

    def pose(self, now: float) -> tuple[dict, dict]:
        """What to draw: his body from the Mover, his face and hands from what Nasko is doing."""
        t, mood = self.tick_no, self.mood if now < self.mood_until else ""
        blink = t % 103 in (0, 1, 2) or t % 251 in (8, 9, 10)
        look = self.move_.look(self.busy())
        free = look["body"] in ("stand", "sit")             # his hands are free
        p: dict = {"mood": self.state if self.state in art.MOODS and self.state != "asleep" else "idle", "eyes": "blink" if blink else "open", "tick": t,
                   "body": look["body"], "phase": round(look["phase"] * 12) / 12, "outfit": self.dressed(), "live": self.live}
        if not blink:
            px, py = self.root.winfo_pointerxy()
            dx, dy = px - (self.x + self.w / 2), py - (self.y + self.h * 0.45)
            p["look"] = (max(-2, min(2, round(dx / 160))) * (-1 if look["flip"] else 1), max(-1, min(1, round(dy / 200))))
        if self.drag and self.drag["moved"]:
            return {**p, "body": "hang", "eyes": "wide", "mouth": 3}, {**look, "rot": 0, "flip": False}
        if look["body"] == "fall":
            return {**p, "eyes": "wide", "mouth": 3}, look
        if look["body"] == "jump":
            return {**p, "eyes": "happy", "mouth": 2}, look
        if mood in ("happy", "alert", "error"):
            p.update({"happy": {"mood": "happy", "eyes": "happy", "prop": "hearts", "mouth": 1}, "alert": {"mood": "alert", "eyes": "wide", "prop": "bang"},
                      "error": {"mood": "error", "eyes": "x"}}[mood])
            if free and mood != "error":
                p["arms"] = "up" if mood == "happy" else "wave"
        elif self.state == "speaking" or mood == "speaking":
            p.update(mood="speaking", mouth=(1, 2, 3, 2, 1, 3, 0, 2)[(t // 3) % 8])
            if free:
                p["arms"] = ("", "point", "", "wave")[(t // 45) % 4]
        elif self.state == "listening" or mood == "listening":
            p.update(mood="listening", prop="waves", eyes=p["eyes"] if blink else "wide" if (t // 50) % 5 == 0 else "open")
        elif mood == "tool" or (self.state == "thinking" and self.tool):
            p.update(mood="thinking", look=(0, 1), prop="laptop" if free else "dots", arms="type" if free else "")
        elif self.state in ("thinking", "error", "muted"):
            p.update(mood=self.state, prop="dots" if self.state == "thinking" else "", look=(1, -1) if self.state == "thinking" else p.get("look", (0, 0)))
        elif self.move_.act and not self.busy():
            act = self.move_.act
            p.update({"dance": {"mood": "happy", "eyes": "happy", "mouth": 2}, "wave": {"arms": "wave", "eyes": "happy", "mouth": 2}, "stretch": {"eyes": "closed", "mouth": 1},
                      "juggle": {"look": (round(math.cos(t / 4)), -1)}, "read": {"look": (round(math.sin(t / 25)), 1)}, "pushup": {"eyes": "flat"},
                      "look": {"look": (round(math.sin(t / 14) * 2), 0)}, "hop": {"eyes": "happy"}}.get(act, {}))
        elif look["body"] == "climb":
            p["look"] = (1, -1)
        elif self.asleep(now) and free:
            p.update(body="sleep", mood="asleep", eyes="closed", prop="zzz")
            look = {**look, "sleep": True}
        elif self.focus and free:
            p.update(eyes=p["eyes"] if blink else "flat", prop="laptop", arms="type", look=(0, 1), outfit="music")
        left = self.sign_until - now
        if left > 0 and free and not self.busy() and p.get("prop", "") in ("", "laptop") and (not self.focus or t % 480 < 150) and p["body"] != "sleep":
            p.update(prop="sign", arms="wave", text=f"{int(left // 60)}:{int(left % 60):02d}" if left < 6000 else f"{int(left // 3600)}H")
        return p, look

    def asleep(self, now: float) -> bool:
        return self.state == "asleep" and not self.bubble.shown and now - self.last_seen > 45 and (self.last_seen == 0 or proactive.idle_seconds() > 120)

    def busy(self) -> bool:
        return self.state not in ("asleep", "muted") or self.bubble.shown or bool(self.entry) or time.time() < self.mood_until

    def think(self, now: float) -> None:
        """Small ideas of his own while nothing is going on."""
        m = self.move_
        if self.drag or self.busy() or m.plan or m.act or m.aloft or self.asleep(now) or now < self.next_idea:
            return
        if m.mode in ("wall", "ceiling"):       # his plan was cancelled up there
            m.let_go()
            return
        self.next_idea = now + random.uniform(6, 22) + (40 if self.focus else 0)
        if self.focus or self.pin is not None:
            return
        if self.wander:
            m.idea()
        else:
            m.do(random.choice(["wave", "stretch", "juggle", "read", "look"]))

    def look_at_windows(self) -> None:
        self.move_.windows = [Win(*w) for w in guard.visible_windows()]

    def picture(self, pose: dict, look: dict) -> ImageTk.PhotoImage:
        """Draw, turn, squeeze and enlarge him. The bottom of his boots stays put."""
        t = pose["tick"]
        key = (tuple(sorted((k, v) for k, v in pose.items() if k != "tick")), t % 240, look["flip"], round(look["rot"] / 15), round(look["sx"], 1), round(look["sy"], 2), self.scale)
        photo = self.cache.get(key)
        if photo is None:
            if len(self.cache) > 300:
                self.cache.clear()
            img = art.draw(**pose)
            if look["flip"]:
                text = pose.get("text")
                img = img.transpose(Image.FLIP_LEFT_RIGHT) if not text else img
            if look["rot"]:
                img = img.rotate(-round(look["rot"] / 15) * 15 * (-1 if look["flip"] else 1), Image.NEAREST, center=(24, 32))
            w, h = max(1, round(self.w * look["sx"])), round(self.h * look["sy"])
            big = img.resize((w, h), Image.NEAREST)
            full = Image.new("RGB", (self.w, self.h), KEY)
            full.paste(big, ((self.w - w) // 2, round((art.FEET + 1) * self.scale * (1 - look["sy"]))), big)
            photo = self.cache[key] = ImageTk.PhotoImage(full)
        return photo

    def housekeeping(self) -> None:
        """Every couple of seconds: taskbar moved? full-screen game started? pushed below another window?"""
        self.area = self.move_.area = self.work_area()
        full = guard.fullscreen_app()
        if full != self.hidden:
            self.hidden = full
            if full:
                self.put_away(self.root)
                self.put_away(self.bubble.win)
            else:
                self.root.deiconify()
                if self.bubble.shown:
                    self.bubble.win.deiconify()
        if not full and not self.entry:
            self.no_focus(self.root)
            if self.bubble.shown:
                self.no_focus(self.bubble.win)

    def step(self) -> None:
        began = time.time()
        try:
            while True:
                self.handle(self.link.inbox.get_nowait())
        except queue.Empty:
            pass
        if self.gone:
            return
        dt, self.clock = began - self.clock, began
        self.tick_no += 1
        if self.tick_no % (FPS * 2) == 0:
            self.housekeeping()
        if not self.hidden:
            m = self.move_
            if self.tick_no % (3 if m.perch or m.aloft else FPS) == 0:
                self.look_at_windows()
                if not self.drag:
                    m.track()
            self.think(began)
            before = (round(m.x), round(m.y))
            if not self.drag and self.pin is None:
                m.step(dt, self.busy())
            pose, look = self.pose(began)
            self.label.config(image=self.picture(pose, look))
            drop = (art.FEET - art.SEAT) * self.scale if look.get("sleep") and not m.sitting else 0        # he sleeps sitting flat on the ground
            now_at = (round(m.x), round(m.y) + drop)
            if now_at != before or self.tick_no == 1 or self.drag or self.tick_no % FPS == 0:
                self.root.geometry(f"{self.w}x{self.h}+{now_at[0]}+{now_at[1]}")
                self.bubble.place()
        if self.bubble.shown and began > self.bubble.until:
            self.bubble.hide()
        self.stats.tick(began)
        self.captions.tick(began)
        self.pointer.tick(began)
        self.magic.tick(began)
        self.sheet.tick(began)
        self.root.after(max(4, int(1000 / FPS - (time.time() - began) * 1000)), self.step)

    def run(self) -> None:
        self.link.start()
        self.step()
        self.root.mainloop()


if __name__ == "__main__":
    Buddy().run()
