"""Key presses and mouse moves the way games expect them (scan codes and relative movement), and the rule about where Nasko may play.

In online games he never touches the controls: their anti-cheat systems can ban an account for that.
"""
from __future__ import annotations

import ctypes
import re
import threading
import time

from . import config, guard

ONLINE = re.compile(r"roblox|fortnite|valorant|riotclient|vanguard|\bcs2|csgo|counter-?strike|league of legends|leagueclient|r5apex|apex legends|overwatch|rainbow ?six|r6-?siege|tslgame|pubg|"
                    r"escape ?from ?tarkov|rocket ?league|destiny ?2|call of duty|\bcod(?:hq|mw)?\b|warzone|genshin|gta ?5|gtav|gta ?vi|grand theft auto|fivem|rust(?:client)?\.exe|deadbydaylight|dota ?2|"
                    r"the ?finals|marvel ?rivals|brawlhalla|world of (?:warcraft|tanks)|\bwow\.exe|warthunder|war thunder|among us|fall guys|geforce ?now", re.I)
MINECRAFT = re.compile(r"minecraft", re.I)
KEYS = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "shift": 0xA0, "ctrl": 0xA2, "control": 0xA2, "alt": 0xA4, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
        "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "capslock": 0x14, "-": 0xBD, "=": 0xBB, ",": 0xBC, ".": 0xBE, ";": 0xBA, "'": 0xDE,
        **{f"f{i}": 0x6F + i for i in range(1, 13)}, **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
_EXTENDED = {0x26, 0x28, 0x25, 0x27, 0x2E, 0x24, 0x23, 0x21, 0x22}
NEVER = {"alt", "win", "delete", "capslock", *[f"f{i}" for i in range(1, 13)]}         # these leave the game or change settings
_held: set[str] = set()
_lock = threading.RLock()


def online_game(w: dict | None = None) -> str:
    """Why he may not touch the controls in this window, or ''."""
    w = w or guard.active_window()
    name = f"{w['title']} {w['app']}"
    if w["app"].lower() == "robloxstudiobeta.exe":          # the user's own game while they are making it
        return ""
    if ONLINE.search(name):
        return "This is an online game. If a program presses the keys there, your account can be banned, so I don't. I can coach you, warn you and point at things instead."
    if MINECRAFT.search(name) and re.search(r"multiplayer|realms|3rd-party", name, re.I) and not re.search(r"\(LAN\)", name):
        return "You're on a Minecraft server. Servers ban players for programs that press keys, so I only do that in your own world."
    return ""


# ------------------------------------------------------------------ sending

def _windows_key(vk: int, down: bool) -> None:
    class Key(ctypes.Structure):
        _fields_ = [("vk", ctypes.c_ushort), ("scan", ctypes.c_ushort), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("extra", ctypes.c_size_t)]

    scan = ctypes.windll.user32.MapVirtualKeyW(vk, 0)  # type: ignore[attr-defined]
    _send(1, Key(0, scan, 0x0008 | (0 if down else 0x0002) | (0x0001 if vk in _EXTENDED else 0), 0, 0))


def _windows_mouse(dx: int, dy: int, flags: int, data: int = 0) -> None:
    class Mouse(ctypes.Structure):
        _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("data", ctypes.c_ulong), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("extra", ctypes.c_size_t)]

    _send(0, Mouse(dx, dy, data & 0xFFFFFFFF, flags, 0, 0))


def _send(kind: int, what) -> None:
    class Any_(ctypes.Union):
        _fields_ = [("it", type(what)), ("room", ctypes.c_byte * 32)]           # INPUT is always as big as its biggest member

    class Input(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("u", Any_)]

    i = Input(kind, Any_(it=what))
    ctypes.windll.user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(Input))  # type: ignore[attr-defined]


def _other(name: str, down: bool) -> None:
    from pynput.keyboard import Controller, Key

    key = getattr(Key, {"escape": "esc", "control": "ctrl", "pageup": "page_up", "pagedown": "page_down", "capslock": "caps_lock"}.get(name, name), None) if len(name) > 1 else name
    kb = Controller()
    (kb.press if down else kb.release)(key)


def key(name: str, down: bool) -> None:
    name = name.lower().strip()
    if name not in KEYS:
        raise ValueError(f"I don't know the key '{name}'.")
    with _lock:
        (_held.add if down else _held.discard)(name)
        _windows_key(KEYS[name], down) if config.IS_WINDOWS else _other(name, down)


def button(name: str, down: bool) -> None:
    name = name if name in ("left", "right", "middle") else "left"
    with _lock:
        (_held.add if down else _held.discard)("mouse " + name)
        if config.IS_WINDOWS:
            _windows_mouse(0, 0, {"left": (4, 2), "right": (16, 8), "middle": (64, 32)}[name][down])
        else:
            from pynput.mouse import Button, Controller

            m = Controller()
            (m.press if down else m.release)(getattr(Button, name))


def look(dx: int, dy: int, seconds: float = 0.15) -> None:
    """Turn the view: a smooth relative mouse movement."""
    n = max(1, round(seconds / 0.012))
    done_x = done_y = 0
    for i in range(1, n + 1):
        x, y = round(dx * i / n), round(dy * i / n)
        if config.IS_WINDOWS:
            _windows_mouse(x - done_x, y - done_y, 1)
        else:
            from pynput.mouse import Controller

            Controller().move(x - done_x, y - done_y)
        done_x, done_y = x, y
        time.sleep(0.012)


def wheel(clicks: int) -> None:
    if config.IS_WINDOWS:
        _windows_mouse(0, 0, 0x0800, clicks * 120)
    else:
        from pynput.mouse import Controller

        Controller().scroll(0, clicks)


def release_all() -> None:
    """Whatever happens, no key stays stuck."""
    with _lock:
        for n in list(_held):
            try:
                button(n[6:], False) if n.startswith("mouse ") else key(n, False)
            except Exception:
                _held.discard(n)


class Hands:
    """Notices the user's own keys and mouse buttons, so Nasko can let go at once. Keys that Nasko sends himself don't count (Windows marks them)."""

    def __init__(self, stop_key: str = "f10") -> None:
        self.last, self.stop, self.stop_key, self._l = 0.0, threading.Event(), stop_key, []

    def __enter__(self) -> "Hands":
        from pynput import keyboard, mouse

        def mine(msg, data, flag=0x10):
            return not data.flags & flag

        kw = {"win32_event_filter": lambda m, d: mine(m, d)} if config.IS_WINDOWS else {}
        mw = {"win32_event_filter": lambda m, d: mine(m, d, 1)} if config.IS_WINDOWS else {}
        self._l = [keyboard.Listener(on_press=self._key, **kw), mouse.Listener(on_click=self._click, **mw)]
        for x in self._l:
            x.start()
        return self

    def _key(self, k) -> None:
        if getattr(k, "name", "") == self.stop_key:
            self.stop.set()
        elif config.IS_WINDOWS:
            self.last = time.time()

    def _click(self, *_a) -> None:
        if config.IS_WINDOWS:
            self.last = time.time()

    def busy(self, seconds: float = 1.5) -> bool:
        return time.time() - self.last < seconds

    def __exit__(self, *_a) -> None:
        for x in self._l:
            x.stop()
        release_all()
