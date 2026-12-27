"""System tray icon: open the window, toggle autostart, quit."""
from __future__ import annotations

import logging
from typing import Callable

from . import autostart

log = logging.getLogger("nasko.tray")


def _icon_image():
    from PIL import Image

    from . import buddy_art

    head = buddy_art.draw().crop((7, 6, 41, 40))
    return head.resize((68, 68), Image.NEAREST)


def start(open_ui: Callable[[], None], quit_app: Callable[[], None]) -> bool:
    try:
        import pystray
    except Exception as exc:
        log.warning("Tray disabled: %s", exc)
        return False

    def toggle_autostart(icon, item):
        autostart.set_enabled(not autostart.is_enabled())

    menu = pystray.Menu(
        pystray.MenuItem("Open NaskoJarvis", lambda icon, item: open_ui(), default=True),
        pystray.MenuItem("Start with my computer", toggle_autostart, checked=lambda item: autostart.is_enabled()),
        pystray.MenuItem("Quit", lambda icon, item: (icon.stop(), quit_app())),
    )
    try:
        pystray.Icon("NaskoJarvis", _icon_image(), "NaskoJarvis", menu).run_detached()
        return True
    except Exception as exc:
        log.warning("Tray disabled: %s", exc)
        return False
