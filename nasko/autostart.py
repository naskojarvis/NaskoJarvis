"""Start NaskoJarvis (in the tray) when you log in."""
from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path

from . import config

ROOT = config.ROOT
NAME = "NaskoJarvis"


def _command() -> list[str]:
    exe = sys.executable
    if config.IS_WINDOWS and exe.lower().endswith("python.exe"):
        exe = exe[:-10] + "pythonw.exe"  # no console window
    return [exe, str(ROOT / "main.py"), "--tray"]


def is_enabled() -> bool:
    if config.IS_WINDOWS:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, NAME)
            return True
        except OSError:
            return False
    if config.IS_MAC:
        return (Path.home() / "Library/LaunchAgents/com.nasko.jarvis.plist").exists()
    return (Path.home() / ".config/autostart/nasko-jarvis.desktop").exists()


def set_enabled(enabled: bool) -> None:
    cmd = _command()
    if config.IS_WINDOWS:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, " ".join(f'"{c}"' for c in cmd))
            else:
                try:
                    winreg.DeleteValue(k, NAME)
                except OSError:
                    pass
    elif config.IS_MAC:
        path = Path.home() / "Library/LaunchAgents/com.nasko.jarvis.plist"
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(plistlib.dumps({"Label": "com.nasko.jarvis", "ProgramArguments": cmd, "RunAtLoad": True,
                                             "WorkingDirectory": str(ROOT)}))
        else:
            path.unlink(missing_ok=True)
    else:
        path = Path.home() / ".config/autostart/nasko-jarvis.desktop"
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"[Desktop Entry]\nType=Application\nName={NAME}\nExec={' '.join(cmd)}\nPath={ROOT}\n")
        else:
            path.unlink(missing_ok=True)
