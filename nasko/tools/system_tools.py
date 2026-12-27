"""Apps, processes, volume, power and system information."""
from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import psutil

from .. import config
from .registry import tool

# --------------------------------------------------------------------------- apps

WIN_ALIASES = {
    "calculator": "calc", "calc": "calc", "notepad": "notepad", "paint": "mspaint",
    "command prompt": "cmd", "cmd": "cmd", "terminal": "wt", "powershell": "powershell",
    "file explorer": "explorer", "explorer": "explorer", "files": "explorer",
    "settings": "ms-settings:", "task manager": "taskmgr", "control panel": "control",
    "edge": "msedge", "microsoft edge": "msedge", "chrome": "chrome", "google chrome": "chrome",
    "firefox": "firefox", "brave": "brave", "word": "winword", "excel": "excel",
    "powerpoint": "powerpnt", "snipping tool": "snippingtool", "camera": "microsoft.windows.camera:",
    "clock": "ms-clock:", "store": "ms-windows-store:", "photos": "ms-photos:",
    "vscode": "code", "vs code": "code", "visual studio code": "code",
}
MAC_ALIASES = {"chrome": "Google Chrome", "vscode": "Visual Studio Code", "terminal": "Terminal"}

# A plain program name: no paths, no drive letters or protocols, no file extension, no shell symbols
_APP_NAME = re.compile(r"^[\w][\w +\-()']{0,60}$")

_start_menu_cache: list[Path] | None = None


def _start_menu_shortcuts() -> list[Path]:
    global _start_menu_cache
    if _start_menu_cache is None:
        roots = [
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        ]
        found: list[Path] = []
        for root in roots:
            if root.exists():
                found.extend(root.rglob("*.lnk"))
        _start_menu_cache = found
    return _start_menu_cache


def _best_shortcut(name: str) -> Path | None:
    name = name.lower()
    links = _start_menu_shortcuts()
    for p in links:
        if name == p.stem.lower():
            return p
    for p in links:
        if name in p.stem.lower():
            return p
    stems = {p.stem.lower(): p for p in links}
    close = difflib.get_close_matches(name, list(stems), n=1, cutoff=0.7)
    return stems[close[0]] if close else None


def _open_windows(name: str) -> str | None:
    alias = WIN_ALIASES.get(name.lower())
    if alias is None and not _APP_NAME.match(name):
        return None
    target = alias or name
    try:
        os.startfile(target)  # type: ignore[attr-defined]  # no shell, so nothing can be chained onto the name
        return f"Opened {name}."
    except OSError:
        pass
    link = _best_shortcut(name)
    if link:
        os.startfile(str(link))  # type: ignore[attr-defined]
        return f"Opened {link.stem}."
    return None


@tool(category="system")
def open_app(name: str) -> str:
    """Open an application or program by its name, e.g. Chrome, Spotify, Notepad, Discord, Calculator.

    Args:
        name: The app's name as a person would say it.
    """
    if config.IS_WINDOWS:
        done = _open_windows(name)
        if done:
            return done
    elif config.IS_MAC:
        app = MAC_ALIASES.get(name.lower(), name)
        if subprocess.run(["open", "-a", app], capture_output=True).returncode == 0:
            return f"Opened {app}."
    else:
        exe = shutil.which(name.lower().replace(" ", "-")) or shutil.which(name.lower())
        if exe:
            subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return f"Opened {name}."
    return f"Couldn't find an app called '{name}'."


@tool(confirm=lambda a: f"Close every running '{a['name']}' process?", category="system")
def close_app(name: str) -> str:
    """Close a running application by name (all its processes).

    Args:
        name: Process or app name, e.g. chrome, spotify, notepad.
    """
    needle = name.lower().replace(".exe", "")
    killed = 0
    for proc in psutil.process_iter(["name"]):
        pname = (proc.info.get("name") or "").lower().replace(".exe", "")
        if needle and needle in pname and proc.pid != os.getpid():
            try:
                proc.terminate()
                killed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    return f"Closed {killed} process(es) matching '{name}'." if killed else f"Nothing named '{name}' is running."


@tool(category="system")
def list_running_apps(limit: int = 8) -> dict:
    """List the apps using the most memory right now.

    Args:
        limit: How many to list.
    """
    usage: dict[str, int] = {}
    for proc in psutil.process_iter(["name", "memory_info"]):
        try:
            usage[proc.info["name"]] = usage.get(proc.info["name"], 0) + proc.info["memory_info"].rss
        except (psutil.NoSuchProcess, psutil.AccessDenied, TypeError):
            continue
    top = sorted(usage.items(), key=lambda kv: kv[1], reverse=True)[: max(1, limit)]
    return {"apps": [f"{n}: {b / 1_048_576:.0f} MB" for n, b in top]}


# ------------------------------------------------------------------- system info

@tool(category="system")
def system_info() -> dict:
    """Get CPU, memory, disk and battery status of this computer."""
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    info = {
        "cpu_percent": psutil.cpu_percent(interval=0.4),
        "cpu_cores": psutil.cpu_count(logical=True),
        "ram_used_gb": round(mem.used / 1e9, 1),
        "ram_total_gb": round(mem.total / 1e9, 1),
        "ram_percent": mem.percent,
        "disk_free_gb": round(disk.free / 1e9, 1),
        "disk_percent": disk.percent,
        "uptime_hours": round((time.time() - psutil.boot_time()) / 3600, 1),
    }
    bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if bat:
        info["battery_percent"] = round(bat.percent)
        info["charging"] = bool(bat.power_plugged)
    return info


# ----------------------------------------------------------------------- volume

def _win_volume():
    from pycaw.pycaw import AudioUtilities

    dev = AudioUtilities.GetSpeakers()
    if hasattr(dev, "EndpointVolume"):
        return dev.EndpointVolume
    from comtypes import CLSCTX_ALL, POINTER, cast
    from pycaw.pycaw import IAudioEndpointVolume

    iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def _get_volume() -> int:
    if config.IS_WINDOWS:
        return round(_win_volume().GetMasterVolumeLevelScalar() * 100)
    if config.IS_MAC:
        out = subprocess.run(["osascript", "-e", "output volume of (get volume settings)"], capture_output=True, text=True)
        return int(out.stdout.strip() or 0)
    out = subprocess.run(["amixer", "sget", "Master"], capture_output=True, text=True).stdout
    import re
    m = re.search(r"\[(\d+)%\]", out)
    return int(m.group(1)) if m else 0


def _set_volume(level: int) -> None:
    level = max(0, min(100, int(level)))
    if config.IS_WINDOWS:
        _win_volume().SetMasterVolumeLevelScalar(level / 100, None)
    elif config.IS_MAC:
        subprocess.run(["osascript", "-e", f"set volume output volume {level}"], check=False)
    else:
        subprocess.run(["amixer", "sset", "Master", f"{level}%"], check=False, capture_output=True)


@tool(category="system")
def get_volume() -> str:
    """Get the current speaker volume."""
    return f"Volume is {_get_volume()}%."


@tool(category="system")
def set_volume(level: int) -> str:
    """Set the speaker volume.

    Args:
        level: Volume from 0 to 100.
    """
    _set_volume(level)
    return f"Volume set to {max(0, min(100, level))}%."


@tool(category="system")
def change_volume(delta: int) -> str:
    """Turn the volume up or down by an amount.

    Args:
        delta: Positive to raise, negative to lower, e.g. 10 or -15.
    """
    new = max(0, min(100, _get_volume() + delta))
    _set_volume(new)
    return f"Volume is now {new}%."


@tool(category="system")
def set_mute(muted: bool) -> str:
    """Mute or unmute the speakers.

    Args:
        muted: True to mute, false to unmute.
    """
    if config.IS_WINDOWS:
        _win_volume().SetMute(1 if muted else 0, None)
    elif config.IS_MAC:
        subprocess.run(["osascript", "-e", f"set volume output muted {'true' if muted else 'false'}"], check=False)
    else:
        subprocess.run(["amixer", "sset", "Master", "mute" if muted else "unmute"], check=False, capture_output=True)
    return "Muted." if muted else "Unmuted."


@tool(category="system")
def set_brightness(level: int) -> str:
    """Set the screen brightness (laptops and most monitors).

    Args:
        level: Brightness from 0 to 100.
    """
    try:
        import screen_brightness_control as sbc
    except ImportError:
        return "Brightness control isn't installed on this system."
    sbc.set_brightness(max(0, min(100, level)))
    return f"Brightness set to {level}%."


# ---------------------------------------------------------------- power / shell

def _power_question(a: dict) -> str | None:
    act = a.get("action", "").lower()
    if act in ("restart", "shutdown", "sleep"):
        return f"{act.capitalize()} the computer?"
    return None


@tool(confirm=_power_question, category="system")
def power_action(action: str, delay_seconds: int = 10) -> str:
    """Lock, sleep, restart or shut down the computer, or cancel a pending shutdown.

    Args:
        action: One of lock, sleep, restart, shutdown, cancel.
        delay_seconds: Delay before restart or shutdown.
    """
    act = action.lower().strip()
    d = str(max(0, int(delay_seconds)))
    if config.IS_WINDOWS:
        cmds = {
            "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
            "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            "restart": ["shutdown", "/r", "/t", d],
            "shutdown": ["shutdown", "/s", "/t", d],
            "cancel": ["shutdown", "/a"],
        }
    elif config.IS_MAC:
        cmds = {
            "lock": ["pmset", "displaysleepnow"], "sleep": ["pmset", "sleepnow"],
            "restart": ["shutdown", "-r", "+1"], "shutdown": ["shutdown", "-h", "+1"], "cancel": ["killall", "shutdown"],
        }
    else:
        cmds = {
            "lock": ["loginctl", "lock-session"], "sleep": ["systemctl", "suspend"],
            "restart": ["shutdown", "-r", "+1"], "shutdown": ["shutdown", "-h", "+1"], "cancel": ["shutdown", "-c"],
        }
    if act not in cmds:
        return "Unknown action. Use lock, sleep, restart, shutdown or cancel."
    subprocess.Popen(cmds[act])
    return f"Okay, {act} initiated." if act != "cancel" else "Pending shutdown cancelled."


@tool(confirm=lambda a: f"Run this command?\n{a['command']}", category="system")
def run_command(command: str, timeout_seconds: int = 30) -> dict:
    """Run a shell command (PowerShell/cmd/bash) and return its output.

    Args:
        command: The exact command line to run.
        timeout_seconds: Give up after this many seconds.
    """
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=max(1, min(120, timeout_seconds)))
    except subprocess.TimeoutExpired:
        return {"error": "Command timed out."}
    out = (res.stdout or "").strip()
    err = (res.stderr or "").strip()
    return {"exit_code": res.returncode, "output": out[-3000:], "errors": err[-1500:]}


@tool(category="system")
def network_status() -> dict:
    """Check internet connectivity and the Wi-Fi/network adapters that are up."""
    import socket

    online = False
    try:
        socket.create_connection(("1.1.1.1", 53), timeout=2).close()
        online = True
    except OSError:
        pass
    adapters = [n for n, s in psutil.net_if_stats().items() if s.isup and not n.lower().startswith(("lo", "loopback"))]
    return {"online": online, "active_adapters": adapters}
