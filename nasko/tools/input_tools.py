"""Keyboard, mouse, windows and media keys (via pyautogui)."""
from __future__ import annotations

import time

from .. import config, guard, popups
from .registry import tool

_BLOCKED = "I don't press keys or click while a confirmation is open or on my own windows. That part is yours."


def _blocked(point: tuple[int, int] | None = None) -> bool:
    title = guard.title_at(*point) if point else guard.active_window()["title"]
    return popups.confirmation_open() or guard.is_own_window(title)


def _type_question(a: dict) -> str | None:
    enter = a.get("press_enter") in (True, "true", "True", 1) or any(c in str(a.get("text", "")) for c in "\r\n")
    if enter and guard.keys_could_run_commands():
        return f"Type this and press Enter? It may run as a command.\n\n{str(a.get('text', ''))[:600]}"
    return None


def _key_question(a: dict) -> str | None:
    keys = str(a.get("key") or a.get("keys") or "").lower().replace(" ", "").split("+")
    runs = {"enter", "return", "\n", "\r"} & set(keys)
    pastes = ({"ctrl", "v"} <= set(keys)) or ({"command", "v"} <= set(keys)) or ({"shift", "insert"} <= set(keys))
    if (runs or pastes) and guard.keys_could_run_commands():
        return f"Press {'+'.join(keys)}? In this window it may run a command."
    return None


def _pg():
    import pyautogui

    pyautogui.FAILSAFE = True   # slam the mouse into a screen corner to abort
    pyautogui.PAUSE = 0.05
    return pyautogui


@tool(confirm=_type_question, category="input")
def type_text(text: str, press_enter: bool = False) -> str:
    """Type text with the keyboard into whatever window is focused.

    Args:
        text: The text to type.
        press_enter: Press Enter afterwards.
    """
    if _blocked():
        return _BLOCKED
    pg = _pg()
    if text.isascii():
        pg.write(text, interval=0.015)
    else:  # pyautogui can't type unicode, so paste it instead
        import pyperclip

        old = pyperclip.paste()
        pyperclip.copy(text)
        pg.hotkey("command" if config.IS_MAC else "ctrl", "v")
        time.sleep(0.15)
        pyperclip.copy(old)
    if press_enter:
        pg.press("enter")
    return f"Typed {len(text)} characters."


@tool(confirm=_key_question, category="input")
def press_key(key: str, times: int = 1) -> str:
    """Press a single key, e.g. enter, esc, tab, space, up, down, f5, playpause, volumeup.

    Args:
        key: Key name.
        times: How many times to press it.
    """
    if _blocked():
        return _BLOCKED
    _pg().press(key.lower().strip(), presses=max(1, min(50, times)), interval=0.05)
    return f"Pressed {key}."


@tool(confirm=_key_question, category="input")
def hotkey(keys: str) -> str:
    """Press a keyboard shortcut. Join keys with +, e.g. ctrl+c, alt+tab, win+d, ctrl+shift+esc.

    Args:
        keys: The shortcut, like ctrl+shift+t.
    """
    parts = [k.strip().lower() for k in keys.replace(" ", "").split("+") if k.strip()]
    parts = ["win" if p in ("windows", "super", "meta") else p for p in parts]
    if _blocked():
        return _BLOCKED
    _pg().hotkey(*parts)
    return f"Pressed {'+'.join(parts)}."


@tool(category="input")
def click(x: int, y: int, button: str = "left", double: bool = False) -> str:
    """Click at exact screen coordinates in pixels.

    Args:
        x: Horizontal pixel position.
        y: Vertical pixel position.
        button: left, right or middle.
        double: Double-click.
    """
    if _blocked((x, y)):
        return _BLOCKED
    pg = _pg()
    pg.click(x, y, clicks=2 if double else 1, button=button if button in ("left", "right", "middle") else "left")
    return f"Clicked at ({x}, {y})."


@tool(category="input")
def move_mouse(x: int, y: int) -> str:
    """Move the mouse pointer to screen coordinates.

    Args:
        x: Horizontal pixel position.
        y: Vertical pixel position.
    """
    _pg().moveTo(x, y, duration=0.25)
    return f"Moved the mouse to ({x}, {y})."


@tool(category="input")
def scroll(amount: int) -> str:
    """Scroll the mouse wheel in the focused window.

    Args:
        amount: Positive scrolls up, negative scrolls down (about 100 per notch).
    """
    _pg().scroll(amount)
    return "Scrolled."


@tool(category="input")
def screen_info() -> dict:
    """Get the screen size and where the mouse pointer currently is."""
    pg = _pg()
    w, h = pg.size()
    pos = pg.position()
    return {"width": w, "height": h, "mouse_x": pos.x, "mouse_y": pos.y}


@tool(category="input")
async def media_control(action: str) -> str:
    """Pause, resume or skip whatever plays: Nasko's own player, or other programs through the media keys.

    Args:
        action: One of play_pause, next, previous, stop.
    """
    keys = {"play_pause": "playpause", "play": "playpause", "pause": "playpause", "next": "nexttrack",
            "previous": "prevtrack", "prev": "prevtrack", "stop": "stop"}
    key = keys.get(action.lower().strip())
    if not key:
        return "Unknown action. Use play_pause, next, previous or stop."
    from ..player import player

    if player.active():
        return await player.command(action)
    _pg().press(key)
    return f"Media: {action}."


@tool(category="input")
def list_windows() -> dict:
    """List the titles of the open windows (Windows only)."""
    try:
        import pygetwindow as gw
    except ImportError:
        return {"error": "Window listing is only available on Windows."}
    titles = [t for t in gw.getAllTitles() if t.strip()]
    return {"windows": titles[:25]}


@tool(category="input")
def focus_window(title: str) -> str:
    """Bring a window to the front by part of its title (Windows only).

    Args:
        title: Part of the window title, e.g. 'Chrome' or 'Untitled - Notepad'.
    """
    try:
        import pygetwindow as gw
    except ImportError:
        return "Window focusing is only available on Windows."
    matches = [w for w in gw.getAllWindows() if title.lower() in w.title.lower() and w.title.strip()]
    if not matches:
        return f"No window matches '{title}'."
    win = matches[0]
    try:
        if win.isMinimized:
            win.restore()
        win.activate()
    except Exception:  # Windows sometimes refuses; the alt-key nudge fixes it
        _pg().press("alt")
        win.activate()
    return f"Focused '{win.title}'."


@tool(category="input")
def show_desktop() -> str:
    """Minimise everything and show the desktop."""
    _pg().hotkey("command" if config.IS_MAC else "win", "d")
    return "Showing the desktop."
