"""Global hold-to-talk hotkey. Works even when the Nasko window is hidden."""
from __future__ import annotations

import logging

from . import config
from .events import bus

log = logging.getLogger("nasko.hotkey")
_listener = None

_ALIASES = {"control": "ctrl", "windows": "win", "cmd": "win", "super": "win", "option": "alt", "return": "enter", "esc": "esc"}


def _norm_name(name: str) -> str:
    for suffix in ("_l", "_r", "_gr"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return _ALIASES.get(name, name)


def start() -> bool:
    global _listener
    combo = {_ALIASES.get(p.strip(), p.strip()) for p in config.HOTKEY.split("+") if p.strip()}
    if not combo:
        return False
    try:
        from pynput import keyboard
    except Exception as exc:  # no display / missing permission
        log.warning("Hotkey disabled: %s", str(exc).splitlines()[0][:120])
        return False

    held: set[str] = set()
    state = {"active": False}

    def name_of(key) -> str:
        if isinstance(key, keyboard.Key):
            return _norm_name(key.name)
        return (getattr(key, "char", None) or "").lower()

    def on_press(key):
        held.add(name_of(key))
        if not state["active"] and combo <= held:
            state["active"] = True
            bus.emit("ptt", state="down")

    def on_release(key):
        held.discard(name_of(key))
        if state["active"] and not combo <= held:
            state["active"] = False
            bus.emit("ptt", state="up")

    try:
        _listener = keyboard.Listener(on_press=on_press, on_release=on_release, daemon=True)
        _listener.start()
        return True
    except Exception as exc:
        log.warning("Hotkey disabled: %s", exc)
        return False


def stop() -> None:
    if _listener:
        _listener.stop()
