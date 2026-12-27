"""Open Jarvis pages as their own desktop windows (Chrome/Edge app mode), and system notifications."""
from __future__ import annotations

import os
import shutil
import subprocess
import webbrowser

from . import config


def app_window_cmd(url: str, size: tuple[int, int] = (1360, 860), main: bool = False) -> list[str] | None:
    """Find Chrome/Edge so a page opens as a standalone window (no tabs, no address bar)."""
    candidates: list[str] = []
    if config.IS_WINDOWS:
        for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")):
            candidates += [os.path.join(base, r"Google\Chrome\Application\chrome.exe"),
                           os.path.join(base, r"Microsoft\Edge\Application\msedge.exe")]
    elif config.IS_MAC:
        candidates += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                       "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    else:
        candidates += [shutil.which(n) or "" for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")]
    for path in candidates:
        if path and os.path.exists(path):
            cmd = [path, f"--app={url}", f"--window-size={size[0]},{size[1]}", f"--user-data-dir={config.DATA_DIR / 'browser-profile'}"]
            if main:
                cmd += ["--autoplay-policy=no-user-gesture-required",  # so the desktop buddy can wake him
                        "--disable-background-timer-throttling", "--disable-renderer-backgrounding",   # keep talking when covered
                        "--disable-backgrounding-occluded-windows", "--disable-features=Translate,CalculateNativeWinOcclusion"]
            return cmd
    return None


PAGES = {"studio": (1280, 860), "player": (1120, 760), "arcade": (1000, 760), "room": (1160, 800)}          # apps with a page of their own


def open_app(name: str) -> None:
    if name in PAGES:
        open_window(f"/{name}", PAGES[name])
    else:
        open_window(f"/apps?app={name if name.isalpha() else 'calendar'}")


def open_window(path: str, size: tuple[int, int] = (900, 640)) -> None:
    url = f"http://localhost:{config.PORT}{path}"
    cmd = app_window_cmd(url, size, main=path.startswith("/player"))         # music may start without a click in the window
    if cmd:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def open_main(wake: bool = False) -> None:
    """The main window. wake=True starts listening right away (the user clicked the buddy)."""
    url = f"http://localhost:{config.PORT}/" + ("?wake=1" if wake else "")
    cmd = app_window_cmd(url, main=True) if config.OPEN_AS_APP else None
    if cmd:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def pin_topmost(title_substr: str, seconds: int = 14) -> None:
    """Keep a window (matched by title) above the others. Windows only; best-effort."""
    if not config.IS_WINDOWS:
        return
    import ctypes
    import threading
    import time
    from ctypes import wintypes

    def worker() -> None:
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        HWND_TOPMOST, FLAGS = -1, 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
        proto = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        end = time.time() + seconds

        def cb(hwnd, _):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            if title_substr.lower() in buf.value.lower():
                user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, FLAGS)
            return True

        callback = proto(cb)
        while time.time() < end:          # Chrome creates the window a moment after launch, so keep re-pinning
            user32.EnumWindows(callback, 0)
            time.sleep(1)

    threading.Thread(target=worker, daemon=True).start()


def open_mini() -> None:
    """Open the small always-on-top overlay in the top-right corner."""
    url = f"http://localhost:{config.PORT}/mini"
    cmd = app_window_cmd(url, size=(340, 470), main=True)   # main=True: no mic prompt, it needs the mic
    if cmd:
        cmd.append("--window-position=1560,72")            # top-right; Chrome clamps it onto the screen
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pin_topmost("Nasko mini")
    else:
        webbrowser.open(url)
