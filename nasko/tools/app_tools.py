"""Nasko's own settings: theme, sleep, start with the computer."""
from __future__ import annotations

from .. import autostart
from ..events import bus
from .registry import tool

THEMES = ("arc", "stark", "matrix", "violet")


@tool(category="app")
def set_theme(name: str) -> str:
    """Change Nasko's look. Themes: arc (cyan), stark (red and gold), matrix (green), violet.

    Args:
        name: Theme name.
    """
    key = name.lower().strip()
    key = {"iron man": "stark", "red": "stark", "gold": "stark", "green": "matrix", "purple": "violet",
           "blue": "arc", "cyan": "arc", "default": "arc"}.get(key, key)
    if key not in THEMES:
        return f"Unknown theme. Choose from {', '.join(THEMES)}."
    bus.emit("theme", name=key)
    return f"Theme switched to {key}."


@tool(category="app")
def go_to_sleep() -> str:
    """Put Nasko into standby (he stops listening until the wake word or hotkey). Use when the user says goodbye or 'go to sleep'."""
    bus.emit("standby")
    return "Going to standby. Say the wake word when you need me."


@tool(category="app")
def set_autostart(enabled: bool) -> str:
    """Make NaskoJarvis start automatically (in the tray) when the user logs in, or stop that.

    Args:
        enabled: True to start at login, false to stop.
    """
    autostart.set_enabled(enabled)
    return "NaskoJarvis will now start with your computer." if enabled else "Autostart is off."
