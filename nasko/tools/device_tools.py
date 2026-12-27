"""Audio output, Wi-Fi and Bluetooth, windows, and clipboard history."""
from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
from collections import deque

from .. import config, guard
from .registry import tool


def _run(cmd: list[str], timeout: int = 25) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# ------------------------------------------------------------------ audio output

def _win_outputs() -> list[tuple[str, str]]:
    from pycaw.constants import DEVICE_STATE, EDataFlow
    from pycaw.pycaw import AudioUtilities

    enum = AudioUtilities.GetDeviceEnumerator()
    col = enum.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
    out = []
    for i in range(col.GetCount()):
        dev = AudioUtilities.CreateDevice(col.Item(i))
        out.append((dev.id, dev.FriendlyName or dev.id))
    return out


def _win_set_default(device_id: str) -> None:
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT
    from ctypes import c_int
    from ctypes.wintypes import LPCWSTR

    class IPolicyConfig(comtypes.IUnknown):
        """Undocumented but long-stable Windows interface; only SetDefaultEndpoint is used."""
        _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
        _methods_ = tuple(COMMETHOD([], HRESULT, f"_unused{i}") for i in range(10)) + (
            COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], LPCWSTR, "device"), (["in"], c_int, "role")),)

    policy = comtypes.CoCreateInstance(GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}"), IPolicyConfig, comtypes.CLSCTX_ALL)
    for role in (0, 1, 2):
        policy.SetDefaultEndpoint(device_id, role)


def _outputs() -> list[tuple[str, str]]:
    if config.IS_WINDOWS:
        return _win_outputs()
    if config.IS_MAC and shutil.which("SwitchAudioSource"):
        return [(n, n) for n in _run(["SwitchAudioSource", "-a", "-t", "output"]).stdout.splitlines() if n]
    if shutil.which("pactl"):
        rows = [r.split("\t") for r in _run(["pactl", "list", "short", "sinks"]).stdout.splitlines()]
        return [(r[1], r[1]) for r in rows if len(r) > 1]
    raise RuntimeError("Switching audio devices isn't supported on this system "
                       "(Linux needs pactl, Mac needs 'brew install switchaudio-osx').")


@tool(category="system", timeout=30)
def set_audio_device(name: str = "") -> str:
    """Switch sound output between speakers, headphones and so on. Leave name empty to list the devices.

    Args:
        name: Part of the device name, e.g. 'headphones'.
    """
    devices = _outputs()
    if not name:
        return "Audio outputs: " + ", ".join(n for _, n in devices)
    hit = next((d for d in devices if name.lower() in d[1].lower()), None)
    if not hit:
        return f"No output matches '{name}'. I see: " + ", ".join(n for _, n in devices)
    if config.IS_WINDOWS:
        _win_set_default(hit[0])
    elif config.IS_MAC:
        _run(["SwitchAudioSource", "-s", hit[0], "-t", "output"])
    else:
        _run(["pactl", "set-default-sink", hit[0]])
    return f"Sound now goes to {hit[1]}."


# ------------------------------------------------------------------ radios

_WIN_RADIO = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) { $t = $as.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait() | Out-Null; $t.Result }
[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$r = $radios | ? { $_.Kind -eq '__KIND__' }
if (-not $r) { Write-Output 'NONE'; exit }
foreach ($x in $r) { Write-Output (Await ($x.SetStateAsync('__STATE__')) ([Windows.Devices.Radios.RadioAccessStatus])) }
"""


def _radio_question(a: dict) -> str | None:
    on = a.get("on")
    return None if on in (True, "true", "True", 1) else \
        f"Turn {a.get('device')} off?" + (" Nasko will lose the internet." if "wi" in str(a.get("device", "")).lower() else "")


@tool(confirm=_radio_question, category="system", timeout=40)
def toggle_wifi_bluetooth(device: str, on: bool) -> str:
    """Turn Wi-Fi or Bluetooth on or off.

    Args:
        device: wifi or bluetooth.
        on: True to turn on, false to turn off.
    """
    d = device.lower().replace("-", "").replace(" ", "")
    if d not in ("wifi", "bluetooth"):
        return "I can switch wifi or bluetooth."
    word = "on" if on else "off"
    if config.IS_WINDOWS:
        script = _WIN_RADIO.replace("__KIND__", "WiFi" if d == "wifi" else "Bluetooth").replace("__STATE__", word.title())
        out = _run(["powershell", "-NoProfile", "-Command", script]).stdout.strip()
        if "Allowed" not in out:
            return "No such radio on this PC." if "NONE" in out else "Windows wouldn't let me switch it."
    elif config.IS_MAC:
        if d == "wifi":
            _run(["networksetup", "-setairportpower", "en0", word])
        elif shutil.which("blueutil"):
            _run(["blueutil", "--power", "1" if on else "0"])
        else:
            return "Bluetooth on Mac needs 'brew install blueutil'."
    else:
        cmd = ["nmcli", "radio", "wifi", word] if d == "wifi" else ["rfkill", "unblock" if on else "block", "bluetooth"]
        if not shutil.which(cmd[0]) or _run(cmd).returncode != 0:
            return f"Couldn't switch it ({cmd[0]} failed or is missing)."
    return f"{'Wi-Fi' if d == 'wifi' else 'Bluetooth'} is {word}."


# ------------------------------------------------------------------ windows

@tool(category="input")
def active_window() -> dict:
    """Which app and window the user is using right now."""
    w = guard.active_window()
    return {"app": w["app"], "title": w["title"]} if w["title"] or w["app"] else {"error": "I can't tell on this system."}


def _work_area() -> tuple[int, int, int, int]:
    if config.IS_WINDOWS:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0)  # type: ignore[attr-defined]
        return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    import pyautogui

    w, h = pyautogui.size()
    return 0, 0, w, h


@tool(category="input")
def snap_windows(left: str, right: str = "") -> str:
    """Put a window on the left half of the screen and optionally another on the right half (Windows).

    Args:
        left: Part of the first window's title.
        right: Part of the second window's title, optional.
    """
    try:
        import pygetwindow as gw
    except Exception:
        return "Snapping windows only works on Windows."
    x, y, w, h = _work_area()
    done, missing = [], []
    for i, name in enumerate(n for n in (left, right) if n):
        win = next((c for c in gw.getAllWindows() if name.lower() in c.title.lower() and c.title.strip()), None)
        if not win:
            missing.append(name)
            continue
        win.restore()
        win.moveTo(x + i * (w // 2), y)
        win.resizeTo(w // 2, h)
        done.append(win.title)
    return (f"Snapped: {', '.join(done)}. " if done else "") + (f"No window matches {', '.join(missing)}." if missing else "")


# ------------------------------------------------------------------ clipboard history (memory only)

CLIPS: deque = deque(maxlen=40)
_started = False


def remember_clip(text: str) -> None:
    if re.fullmatch(r"(\w{5}-){3}\w{5}", (text or "").strip()):
        return      # a password from encrypt_file stays out of the history
    if text and text.strip() and not text.startswith("nasko-") and (not CLIPS or CLIPS[0]["text"] != text):
        for old in [c for c in CLIPS if c["text"] == text]:
            CLIPS.remove(old)
        CLIPS.appendleft({"text": text[:20_000], "ts": time.time()})


def start_clipboard_watch() -> None:
    global _started
    if _started or not config.CLIPBOARD_HISTORY:
        return
    _started = True

    def loop() -> None:
        import pyperclip

        while True:
            try:
                remember_clip(pyperclip.paste())
            except Exception:
                time.sleep(30)          # no clipboard available right now
            time.sleep(1.5)

    threading.Thread(target=loop, daemon=True, name="nasko-clipboard").start()


@tool(category="utility")
def clipboard_history(restore: int = 0, limit: int = 8) -> dict:
    """See things copied earlier since Nasko started, or put one back on the clipboard.

    Args:
        restore: Number of the item to copy back (1 = newest), 0 to just list.
        limit: How many to list.
    """
    if restore:
        if not 1 <= restore <= len(CLIPS):
            return {"error": "No item with that number."}
        import pyperclip

        pyperclip.copy(CLIPS[restore - 1]["text"])
        return {"result": f"Item {restore} is back on your clipboard."}
    return {"items": [f"{i}. {c['text'][:120]}" for i, c in enumerate(list(CLIPS)[:max(1, limit)], 1)]}
