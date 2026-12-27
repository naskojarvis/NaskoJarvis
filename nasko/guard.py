"""Safety checks shared by the tools: what can run code, and where keystrokes would land."""
from __future__ import annotations

import ctypes
import ipaddress
import shutil
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from . import config

RUNNABLE = {".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".exe", ".msi",
            ".msp", ".scr", ".com", ".pif", ".lnk", ".url", ".py", ".pyw", ".jar", ".reg", ".cpl", ".msc", ".sh",
            ".command", ".app", ".desktop", ".appref-ms", ".settingcontent-ms", ".iso", ".img", ".vhd", ".vhdx",
            ".docm", ".xlsm", ".pptm", ".dll", ".inf", ".scf", ".application", ".gadget", ".website", ".run", ".appimage"}
_AUTORUN_PARTS = ("\\start menu\\programs\\startup", "/start menu/programs/startup", "/.config/autostart",
                  "/library/launchagents", "/library/launchdaemons")
_AUTORUN_NAMES = {".bashrc", ".bash_profile", ".zshrc", ".profile", ".zprofile", "profile.ps1",
                  "microsoft.powershell_profile.ps1", "autorun.inf"}


def is_runnable(path: str | Path) -> bool:
    """Opening this file would run code."""
    p = Path(path)
    # Windows ignores trailing dots and spaces, so "a.bat." still runs as a .bat
    name = p.name.rstrip(". ").lower()
    if Path(name).suffix in RUNNABLE:
        return True
    try:
        return config.IS_LINUX and p.is_file() and bool(p.stat().st_mode & 0o111)
    except OSError:
        return False


def risky_write(path: str | Path) -> bool:
    """Writing here could make something run later without anyone opening it."""
    p = Path(path)
    low = str(p).lower()
    return is_runnable(p) or p.name.lower() in _AUTORUN_NAMES or any(part in low for part in _AUTORUN_PARTS)


def is_own_server(url: str) -> bool:
    from . import remote

    u = urlparse(url)
    try:
        if (u.port or (443 if u.scheme == "https" else 80)) not in (config.PORT, config.REMOTE_PORT):
            return False
        mine = {remote.lan_ip()}
        for *_, addr in socket.getaddrinfo(u.hostname, None):
            ip = ipaddress.ip_address(addr[0])
            if ip.is_loopback or ip.is_unspecified or addr[0] in mine:
                return True
    except (socket.gaierror, ValueError):
        return False
    return False


# ------------------------------------------------------------------ windows on screen

_SHELLS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
           "openconsole.exe", "bash.exe", "wsl.exe", "mintty.exe", "code.exe", "putty.exe", "alacritty.exe"}
_SHELL_WORDS = ("terminal", "konsole", "xterm", "bash", "zsh", "powershell", "command prompt", "iterm", "kitty",
                "alacritty", "visual studio code")


def _win_window_info(hwnd: int) -> tuple[str, str, str]:
    """(process name, window class, title) of a top-level Windows window."""
    import psutil

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(512)
    user32.GetClassNameW(hwnd, cls, 256)
    user32.GetWindowTextW(hwnd, title, 512)
    try:
        name = psutil.Process(pid.value).name().lower()
    except Exception:
        name = ""
    return name, cls.value, title.value


def active_window() -> dict:
    """The window that has the keyboard. Empty values mean we couldn't tell."""
    try:
        if config.IS_WINDOWS:
            name, cls, title = _win_window_info(ctypes.windll.user32.GetForegroundWindow())  # type: ignore[attr-defined]
            return {"title": title, "app": name, "class": cls}
        if config.IS_MAC:
            script = ('tell application "System Events" to set p to first process whose frontmost is true\n'
                      'tell application "System Events" to return (name of p) & "\\n" & (name of front window of p)')
            out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5).stdout.split("\n")
            return {"app": out[0].strip(), "title": out[1].strip() if len(out) > 1 else "", "class": ""}
        if shutil.which("xdotool"):
            title = subprocess.run(["xdotool", "getactivewindow", "getwindowname"], capture_output=True, text=True, timeout=5).stdout.strip()
            return {"title": title, "app": "", "class": ""}
    except Exception:
        pass
    return {"title": "", "app": "", "class": ""}


def keys_could_run_commands() -> bool:
    """True if pressing Enter or pasting right now might execute a command (or we can't tell)."""
    w = active_window()
    if not (w["title"] or w["app"]):
        return True
    if w["app"] in _SHELLS or (w["app"] == "explorer.exe" and w["class"] == "#32770"):   # terminals and the Run box
        return True
    text = f"{w['title']} {w['app']}".lower()
    return any(word in text for word in _SHELL_WORDS)


def fullscreen_app() -> bool:
    """A game, film or slideshow covers the whole screen, so this is no time for bubbles."""
    if not config.IS_WINDOWS:
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        hwnd = user32.GetForegroundWindow()
        if not hwnd or _win_window_info(hwnd)[1] in ("Progman", "WorkerW", "Shell_TrayWnd", "XamlExplorerHostIslandWindow"):
            return False

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

        info, r = Info(ctypes.sizeof(Info)), wintypes.RECT()
        user32.GetMonitorInfoW(wintypes.HMONITOR(user32.MonitorFromWindow(hwnd, 2)), ctypes.byref(info))
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
        s = info.screen
        # a maximised window with borders also reaches past the edges, so it must cover the taskbar area and have no title bar
        captioned = user32.GetWindowLongW(wintypes.HWND(hwnd), -16) & 0x00C00000 == 0x00C00000
        return r.left <= s.left and r.top <= s.top and r.right >= s.right and r.bottom >= s.bottom and not captioned
    except Exception:
        return False


def visible_windows() -> list[tuple[int, int, int, int, int]]:
    """(id, left, top, right, bottom) of the normal windows you can see, front to back, without Nasko's little ones. Windows only."""
    if not config.IS_WINDOWS:
        return []
    from ctypes import wintypes

    user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi  # type: ignore[attr-defined]
    found: list[tuple[int, int, int, int, int]] = []
    cls = ctypes.create_unicode_buffer(64)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[attr-defined]
    def each(hwnd, _):
        if not user32.IsWindowVisible(wintypes.HWND(hwnd)) or user32.IsIconic(wintypes.HWND(hwnd)):
            return True
        if user32.GetWindowLongW(wintypes.HWND(hwnd), -20) & 0x080000A0:      # never takes focus, tool window, or click-through
            return True
        cloaked, r = wintypes.DWORD(), wintypes.RECT()
        dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
        if cloaked.value or not user32.GetWindowTextLengthW(wintypes.HWND(hwnd)):
            return True
        user32.GetClassNameW(wintypes.HWND(hwnd), cls, 64)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return True
        if dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)):
            user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
        if r.right - r.left > 120 and r.bottom - r.top > 60:
            found.append((int(hwnd), r.left, r.top, r.right, r.bottom))
        return True

    user32.EnumWindows(each, 0)
    return found


def window_text(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(300)
    from ctypes import wintypes

    ctypes.windll.user32.GetWindowTextW(wintypes.HWND(hwnd), buf, 300)  # type: ignore[attr-defined]
    return buf.value


def is_own_window(title: str) -> bool:
    return "naskojarvis" in (title or "").lower()


def title_at(x: int, y: int) -> str:
    """Title of the window under a screen point (Windows), else the focused window's title."""
    if config.IS_WINDOWS:
        try:
            from ctypes import wintypes

            user32 = ctypes.windll.user32  # type: ignore[attr-defined]
            hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
            return _win_window_info(user32.GetAncestor(hwnd, 2))[2]
        except Exception:
            pass
    return active_window()["title"]
