"""Learning by watching: the user does something once, Nasko writes down the clicks and keys, and can do it again.

Clicks are remembered relative to the window they were in, so it still works when the window has moved. Anything typed into a password box is
never written down: when repeating, Nasko waits there for the user to type it.
"""
from __future__ import annotations

import json
import queue
import re
import threading
import time
from datetime import datetime

from .. import config, guard, proactive
from ..events import bus
from ..store import JsonList
from .registry import tool

LEARNED = JsonList("learned.json", keep=100)
MAX_STEPS, MAX_SECONDS = 400, 600
_LOGIN = re.compile(r"password|парол|sign ?in|log ?in|вход|keepass|1password|bitwarden|\bbank|банк", re.I)
_MODS = {"ctrl", "alt", "shift", "win"}
_now: dict = {"rec": None}


def window_at(x: int | None = None, y: int | None = None) -> dict:
    """{app, title, rect} of the window under a point, or of the focused one."""
    if not config.IS_WINDOWS:
        w = guard.active_window()
        return {"app": w["app"], "title": w["title"], "rect": [0, 0, 0, 0]}
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    hwnd = user32.GetForegroundWindow() if x is None else user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(int(x), int(y or 0))), 2)
    app, _, title = guard._win_window_info(hwnd)
    r = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return {"app": app, "title": title, "rect": [r.left, r.top, r.right, r.bottom]}


def in_password_box() -> bool:
    """Does the focused text box hide what you type? (Windows)"""
    if not config.IS_WINDOWS:
        return False
    try:
        import comtypes
        from comtypes.client import CreateObject, GetModule

        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import CUIAutomation, IUIAutomation

        return bool(CreateObject(CUIAutomation, interface=IUIAutomation).GetFocusedElement().CurrentIsPassword)
    except Exception:
        return bool(_LOGIN.search(guard.active_window()["title"]))      # can't tell, so go by the window


class Recorder:
    """Turns raw mouse and keyboard events into steps. The listeners only queue events; a worker thread looks things up."""

    def __init__(self, name: str) -> None:
        self.name, self.steps, self.started, self.last = name, [], time.time(), time.time()
        self.events: queue.Queue = queue.Queue()
        self.held: set[str] = set()
        self.text, self.secret, self.down = "", False, None
        self.skipping = False
        self.listeners: list = []
        self.done = threading.Event()

    # raw events, called from the listener threads
    def click(self, x, y, button, pressed) -> None:
        self.events.put(("click", int(x), int(y), str(getattr(button, "name", button)), bool(pressed), time.time()))

    def scroll(self, x, y, dx, dy) -> None:
        self.events.put(("scroll", int(x), int(y), int(dy), time.time()))

    def press(self, key) -> None:
        self.events.put(("press", self._name(key), time.time()))

    def release(self, key) -> None:
        self.events.put(("release", self._name(key), time.time()))

    @staticmethod
    def _name(key) -> str:
        """'a', 'enter', 'ctrl'..."""
        name = getattr(key, "name", None)
        if name:
            name = re.sub(r"_(l|r|gr)$", "", name)
            return {"cmd": "win", "alt_gr": "alt", "page_up": "pageup", "page_down": "pagedown", "caps_lock": "capslock", "print_screen": "printscreen"}.get(name, name)
        ch, vk = getattr(key, "char", None), getattr(key, "vk", None)
        if ch and ord(ch) >= 32:
            return ch
        if vk and (48 <= vk <= 57 or 65 <= vk <= 90):       # with Ctrl held Windows reports control characters
            return chr(vk).lower()
        return ""

    # worker side
    def run(self) -> None:
        while not self.done.is_set() or not self.events.empty():
            try:
                self.take(self.events.get(timeout=0.2))
            except queue.Empty:
                continue
            except Exception:
                pass
            if len(self.steps) >= MAX_STEPS or time.time() - self.started > MAX_SECONDS:
                break
        self.flush()

    def add(self, step: dict, at: float) -> None:
        step["wait"] = round(max(0.0, min(2.5, at - self.last)), 2)
        self.last = at
        self.steps.append(step)

    def flush(self) -> None:
        if self.text:
            self.add({"do": "secret"} if self.secret else {"do": "type", "text": self.text}, time.time())
        self.text, self.secret = "", False

    def take(self, e: tuple) -> None:
        kind = e[0]
        if kind == "click":
            _, x, y, button, pressed, at = e
            if pressed:
                self.flush()
                win = window_at(x, y)
                self.down = None if guard.is_own_window(win["title"]) else (x, y, win)
                return
            if not self.down:
                return
            x0, y0, win = self.down
            self.down = None
            l, t, r, b = win["rect"]
            step = {"do": "click", "button": button, "x": x0 - l, "y": y0 - t, "app": win["app"], "title": win["title"][:120], "size": [r - l, b - t]}
            if abs(x - x0) + abs(y - y0) > 14:
                step.update(do="drag", x2=x - l, y2=y - t)
            prev = self.steps[-1] if self.steps else {}
            if step["do"] == "click" and prev.get("do") == "click" and at - self.last < 0.45 and abs(prev["x"] - step["x"]) + abs(prev["y"] - step["y"]) < 6 and prev["button"] == button:
                prev["times"], self.last = prev.get("times", 1) + 1, at
                return
            self.add(step, at)
        elif kind == "scroll":
            _, x, y, dy, at = e
            self.flush()
            if self.steps and self.steps[-1]["do"] == "scroll" and at - self.last < 0.8:
                self.steps[-1]["amount"] += dy
                self.last = at
            else:
                self.add({"do": "scroll", "amount": dy}, at)
        elif kind == "release":
            self.held.discard(e[1])
        elif kind == "press":
            _, name, at = e
            if not name or guard.is_own_window(guard.active_window()["title"]):
                return
            if name in _MODS:
                self.held.add(name)
                return
            combo = self.held - {"shift"}
            if combo:
                self.flush()
                self.add({"do": "keys", "keys": "+".join([m for m in ("ctrl", "alt", "shift", "win") if m in self.held] + [name])}, at)
            elif len(name) == 1 or name == "space":
                if not self.text:
                    self.secret = in_password_box()
                self.text += " " if name == "space" else name
            elif name == "backspace" and self.text:
                self.text = self.text[:-1]
            else:
                self.flush()
                self.add({"do": "keys", "keys": ("shift+" if "shift" in self.held else "") + name}, at)


def describe(steps: list[dict], swaps: dict | None = None) -> list[str]:
    out = []
    for s in steps:
        if s["do"] in ("click", "drag"):
            how = {"right": "Right-click", "middle": "Middle-click"}.get(s["button"], "Double-click" if s.get("times", 1) > 1 else "Click")
            out.append(f"{'Drag' if s['do'] == 'drag' else how} in {s['title'][:50] or s['app']}")
        elif s["do"] == "type":
            out.append(f"Type: {_swap(s['text'], swaps)[:120]}")
        elif s["do"] == "keys":
            out.append(f"Press {s['keys']}")
        elif s["do"] == "scroll":
            out.append("Scroll")
        else:
            out.append("Wait for you to type a password")
    return out


def _swap(text: str, swaps: dict | None) -> str:
    for old, new in (swaps or {}).items():
        text = re.sub(re.escape(str(old)), lambda _: str(new), text, flags=re.I)
    return text


def _swaps(raw: str) -> dict:
    try:
        d = json.loads(raw or "{}")
    except ValueError:
        raise ValueError("replace_json must be like {\"old text\": \"new text\"}.")
    if not isinstance(d, dict):
        raise ValueError("replace_json must be a JSON object.")
    return {str(k): str(v) for k, v in d.items() if str(k)}


def _find(name: str) -> dict | None:
    q = name.lower().strip()
    items = LEARNED.all()
    hits = [i for i in items if i["name"].lower() == q] or [i for i in items if q and (q in i["name"].lower() or i["name"].lower() in q)]
    return hits[-1] if hits else None


@tool(confirm=lambda a: ("Write down your clicks and keys until you say stop?\nI don't write down passwords, but don't show me secret things on purpose. It stays on this PC."
                         if a.get("action", "").lower() == "start" else None), category="learning")
def learn_task(action: str, name: str = "") -> dict:
    """Learn a task by watching the user do it once ('watch how I do this', 'learn this'). Start, let them do it, then stop when they say they're done.

    Args:
        action: start, stop (and keep) or cancel.
        name: start: what to call it, e.g. 'export the weekly report'.
    """
    rec: Recorder | None = _now["rec"]
    action = action.lower().strip()
    if action == "start":
        if rec:
            return {"error": "I'm already watching. Say stop first."}
        from pynput import keyboard, mouse

        if config.IS_WINDOWS:
            import pyautogui  # noqa: F401    makes this process see real pixels, so recorded and replayed positions match
        rec = Recorder(name.strip() or f"task {datetime.now():%d %b %H:%M}")
        rec.listeners = [mouse.Listener(on_click=rec.click, on_scroll=rec.scroll), keyboard.Listener(on_press=rec.press, on_release=rec.release)]
        for ln in rec.listeners:
            ln.start()
        threading.Thread(target=rec.run, daemon=True).start()
        _now["rec"] = rec
        bus.emit("recording", on=True)
        return {"result": f"Watching. Do '{rec.name}' now, at a normal pace, and tell me when you're done."}
    if not rec:
        return {"error": "I'm not watching anything."}
    for ln in rec.listeners:
        ln.stop()
    rec.done.set()
    for _ in range(30):
        if rec.events.empty():
            break
        time.sleep(0.1)
    time.sleep(0.3)
    _now["rec"] = None
    bus.emit("recording", on=False)
    if action == "cancel":
        return {"result": "Forgotten."}
    if not rec.steps:
        return {"error": "I didn't see any clicks or keys."}
    old = next((i for i in LEARNED.all() if i["name"].lower() == rec.name.lower()), None)
    if old:
        LEARNED.remove(old["id"])
    LEARNED.add({"name": rec.name, "steps": rec.steps, "ts": time.time()})
    return {"result": f"Learned '{rec.name}' in {len(rec.steps)} steps. Say its name when you want me to do it.", "steps": describe(rec.steps)[:25]}


@tool(category="learning")
def learned_tasks(action: str = "list", name: str = "") -> dict:
    """The tasks Nasko learned by watching: list them, show the steps of one, or forget one.

    Args:
        action: list, show or forget.
        name: Which one (show, forget).
    """
    if action == "list":
        return {"learned": [f"{i['name']} ({len(i['steps'])} steps)" for i in LEARNED.all()]}
    item = _find(name)
    if not item:
        return {"error": "I haven't learned anything with that name."}
    if action == "show":
        return {"name": item["name"], "steps": describe(item["steps"])}
    if action == "forget":
        LEARNED.remove(item["id"])
        return {"result": f"Forgot '{item['name']}'."}
    return {"error": "I can list, show or forget."}


def _repeat_question(a: dict) -> str:
    item = _find(a.get("name", ""))
    if not item:
        raise ValueError("I haven't learned anything with that name.")
    lines = describe(item["steps"], _swaps(a.get("replace_json", "")))
    return f"Do '{item['name']}' now? Hands off the mouse. Move it to stop me.\n\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(lines, 1))


class Stopped(Exception):
    pass


def _bring(app: str, title: str) -> list[int]:
    """Focus the window a step belongs to, opening the program if it isn't running. Returns its rectangle."""
    import pygetwindow as gw

    words = set(re.findall(r"\w{3,}", title.lower()))
    for attempt in range(24):
        here = window_at()
        if here["app"] == app and (here["title"] == title or not words or words & set(re.findall(r"\w{3,}", here["title"].lower()))):
            return here["rect"]
        best, score = None, 0
        for w in gw.getAllWindows():
            if w.title.strip() and not guard.is_own_window(w.title):
                same = guard._win_window_info(w._hWnd)[0] == app
                n = 3 * same + len(words & set(re.findall(r"\w{3,}", w.title.lower())))
                if n > score and (same or n >= max(1, len(words) // 2)):
                    best, score = w, n
        if best:
            from .input_tools import focus_window

            focus_window(best.title)
        elif attempt == 0 and app:
            from .registry import REGISTRY

            REGISTRY["open_app"].func(re.sub(r"\.exe$", "", app))
        time.sleep(0.5)
    raise Stopped(f"I couldn't find the window '{title[:60] or app}'.")


@tool(confirm=_repeat_question, category="learning", timeout=900)
def repeat_task(name: str, replace_json: str = "", times: int = 1) -> str:
    """Do a task again that Nasko learned by watching.

    Args:
        name: The learned task.
        replace_json: Optional other text to type instead, as {"old text": "new text"}.
        times: How many times in a row, up to 20.
    """
    import pyautogui

    from .input_tools import _blocked, _pg, type_text

    if not config.IS_WINDOWS:
        return "Repeating learned tasks works on Windows only."
    item, swaps, pg = _find(name), _swaps(replace_json), _pg()
    assert item
    place = pyautogui.position()

    def check() -> None:
        p = pyautogui.position()
        if abs(p.x - place.x) + abs(p.y - place.y) > 30:
            raise Stopped("You moved the mouse, so I stopped.")
        if _blocked():
            raise Stopped("A Nasko window is in the way.")

    n = 0
    try:
        for _ in range(max(1, min(20, times))):
            for n, s in enumerate(item["steps"], 1):
                time.sleep(max(0.12, min(1.5, s.get("wait", 0.3))))
                check()
                if s["do"] in ("click", "drag"):
                    l, t, r, b = _bring(s["app"], s["title"])
                    sx, sy = [(new / old if old and abs(new - old) > 30 else 1) for new, old in zip((r - l, b - t), s["size"])]
                    x, y = round(l + s["x"] * sx), round(t + s["y"] * sy)
                    if guard.is_own_window(guard.title_at(x, y)):
                        raise Stopped("My own window is in the way.")
                    pg.moveTo(x, y, duration=0.2)
                    if s["do"] == "drag":
                        pg.dragTo(round(l + s["x2"] * sx), round(t + s["y2"] * sy), duration=0.4, button=s["button"])
                    else:
                        pg.click(clicks=min(3, s.get("times", 1)), interval=0.08, button=s["button"])
                    place = pyautogui.position()
                elif s["do"] == "type":
                    type_text(_swap(s["text"], swaps))
                elif s["do"] == "keys":
                    pg.hotkey(*s["keys"].split("+")) if s["keys"] != "+" else pg.press("+")
                elif s["do"] == "scroll":
                    pg.scroll(s["amount"] * 120)
                else:
                    proactive.say("Your turn: type your password. I'll go on when you stop typing for a few seconds.")
                    began = time.time()
                    while time.time() - began < 120 and not (time.time() - began > 6 and 4 < proactive.idle_seconds() < time.time() - began):
                        time.sleep(0.5)
                    place = pyautogui.position()
    except Stopped as exc:
        return f"{exc} I got to step {n} of {len(item['steps'])}."
    except pyautogui.FailSafeException:
        return f"You pushed the mouse into the corner, so I stopped at step {n}."
    return f"Done: {item['name']}."
