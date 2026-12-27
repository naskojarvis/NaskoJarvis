"""Text shortcuts: type ;mail anywhere and it becomes your full address.

Runs only while there are shortcuts. It looks at the last few typed letters in memory, never stores or sends them, and does nothing in password boxes.
"""
from __future__ import annotations

import logging
import threading
import time

from . import config, guard
from .store import JsonList

log = logging.getLogger("nasko.snippets")
SNIPPETS = JsonList("snippets.json", keep=200)
_state: dict = {"listener": None, "typed": "", "busy": False}


def fill(text: str) -> str:
    return text.replace("{date}", time.strftime("%d.%m.%Y")).replace("{time}", time.strftime("%H:%M"))


def match(typed: str) -> dict | None:
    return next((s for s in SNIPPETS.all() if typed.lower().endswith(s["key"].lower())), None)


def _expand(s: dict) -> None:
    from pynput.keyboard import Controller, Key

    from .tools.teach_tools import in_password_box

    try:
        if in_password_box() or guard.is_own_window(guard.active_window()["title"]):
            return
        kb = Controller()
        time.sleep(0.05)
        for _ in s["key"]:
            kb.press(Key.backspace)
            kb.release(Key.backspace)
            time.sleep(0.008)
        for line_no, line in enumerate(fill(s["text"]).split("\n")):
            if line_no:                         # Shift+Enter makes a new line without sending a chat message
                with kb.pressed(Key.shift):
                    kb.press(Key.enter)
                    kb.release(Key.enter)
            kb.type(line)
    except Exception as exc:
        log.warning("shortcut: %s", exc)
    finally:
        _state.update(typed="", busy=False)


def on_press(key) -> None:
    if _state["busy"]:
        return
    ch = getattr(key, "char", None)
    name = getattr(key, "name", "")
    if ch and ord(ch) >= 32:
        _state["typed"] = (_state["typed"] + ch)[-24:]
        hit = match(_state["typed"])
        if hit:
            _state["busy"] = True
            threading.Thread(target=_expand, args=(hit,), daemon=True).start()
    elif name == "backspace":
        _state["typed"] = _state["typed"][:-1]
    elif name not in ("shift", "shift_l", "shift_r"):
        _state["typed"] = ""


def start() -> bool:
    if _state["listener"] or not SNIPPETS.all() or not (config.IS_WINDOWS or config.IS_LINUX):
        return False
    try:
        from pynput import keyboard

        _state["listener"] = keyboard.Listener(on_press=on_press)
        _state["listener"].start()
        return True
    except Exception as exc:
        log.warning("Text shortcuts are off: %s", exc)
        return False


def stop() -> None:
    if _state["listener"]:
        _state["listener"].stop()
        _state["listener"] = None
