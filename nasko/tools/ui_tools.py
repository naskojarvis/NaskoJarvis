"""Jarvis's own apps and popups, and undo."""
from __future__ import annotations

from .. import desktop, popups, undo
from ..events import bus
from .registry import tool

APPS = {"calendar": "Calendar", "todo": "To-Do", "notes": "Notes", "automations": "Automations", "files": "Files",
        "mail": "Mail", "clipboard": "Clipboard", "system": "System", "launcher": "Launcher", "calculator": "Calculator",
        "weather": "Weather", "contacts": "Contacts", "recorder": "Recorder", "studio": "Video Studio", "school": "School", "chess": "Chess", "player": "Music", "arcade": "Games", "room": "Room"}
_ALIASES = {"to-do": "todo", "todos": "todo", "tasks": "todo", "to do": "todo", "reminders": "automations",
            "schedule": "automations", "timers": "automations", "watchers": "automations", "email": "mail",
            "gmail": "mail", "explorer": "files", "apps": "launcher", "processes": "system", "meetings": "recorder", "video": "studio", "video studio": "studio", "videos": "studio", "music": "player", "music player": "player", "media player": "player", "games": "arcade", "play": "arcade", "nasko's room": "room", "your room": "room", "settings": "room", "my room": "room"}


@tool(category="app")
def open_jarvis_app(app: str, separate_window: bool = False) -> str:
    """Open one of Nasko's own apps on screen: calendar, todo, notes, automations, files, mail, clipboard, system,
    launcher, calculator, weather, contacts, recorder, school, chess, studio (videos), player (music) arcade (games with Nasko) or room (his own room: watch him play, what he learned, health, settings).

    Args:
        app: Which app.
        separate_window: True to open it as its own desktop window.
    """
    key = app.lower().strip()
    key = _ALIASES.get(key, key)
    if key not in APPS:
        return f"I have these apps: {', '.join(APPS)}."
    if separate_window or not popups.SESSIONS or key == "player":
        desktop.open_app(key)
    else:
        bus.emit("open_app_window", app=key)
    return f"Opened my {APPS[key]} app."


@tool(category="app")
def floating_window() -> str:
    """Pop out Nasko's small always-on-top overlay so the user can see and talk to him while using another app."""
    desktop.open_mini()
    return "Opened my floating window. Drag it wherever you like."


@tool(category="app")
def show_popup(title: str, message: str) -> str:
    """Show a popup window on screen with information worth reading (a list, a result, a note).

    Args:
        title: Short heading.
        message: The text.
    """
    popups.show(title, message)
    return "It's on screen."


@tool(confirm=lambda a: (f"Undo: {undo.describe(undo.last())}?" if undo.last() else None), category="files")
def undo_file_action() -> str:
    """Reverse the last file change Nasko made (move, rename, copy, new or edited file). Deleted files are in the recycle bin."""
    return undo.undo_last()
