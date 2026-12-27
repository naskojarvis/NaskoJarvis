"""Automatic rules, the PC doctor, and saved window setups."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

import psutil

from .. import config, guard, rules
from ..events import bus
from ..store import JsonList
from .common import quiet
from .file_tools import _resolve
from .registry import REGISTRY, tool

# ------------------------------------------------------------------ rules

_WORDS = {"file": "a new file ({pattern}) lands in {what}", "app_opened": "{what} opens", "app_closed": "{what} closes", "battery_below": "the battery falls to {what}%",
          "plugged_in": "the charger is plugged in", "unplugged": "the charger is unplugged"}


def _then_words(r: dict) -> str:
    v = r["value"]
    if r["then"] == "tool":
        c = json.loads(v)
        return f"run {c['name'].replace('_', ' ')} {json.dumps(c.get('args') or {}, ensure_ascii=False) if c.get('args') else ''}".strip()
    return {"move_to": f"move it to {v}", "copy_to": f"copy it to {v}", "say": f"say: {v}", "task": f"do: {v}"}[r["then"]]


def _build(a: dict) -> dict:
    when, then, what, value = a.get("when", "").lower().strip(), a.get("then", "").lower().strip(), str(a.get("what", "")).strip(), str(a.get("value", "")).strip()
    if when not in _WORDS:
        raise ValueError(f"'when' must be one of: {', '.join(_WORDS)}.")
    if then not in rules.THEN:
        raise ValueError(f"'then' must be one of: {', '.join(rules.THEN)}.")
    if when == "file":
        folder = _resolve(what or "downloads")
        if not folder.is_dir():
            raise ValueError(f"'{folder}' is not a folder.")
        what = str(folder)
    elif when in ("app_opened", "app_closed", "battery_below") and not what:
        raise ValueError("I need to know which app, or which battery level.")
    if when == "battery_below" and not 1 <= float(what.rstrip("%")) <= 99:
        raise ValueError("The battery level must be 1 to 99.")
    if then in ("move_to", "copy_to"):
        if when != "file":
            raise ValueError("Only a file rule can move or copy.")
        value = str(_resolve(value))
        if Path(value) == Path(what):
            raise ValueError("That's the same folder.")
    elif then == "tool":
        call = json.loads(value)
        if not isinstance(call, dict) or call.get("name") not in REGISTRY:
            raise ValueError('value must be {"name": "tool_name", "args": {...}} with a real tool.')
    elif not value:
        raise ValueError("What should I do then?")
    return {"when": when, "what": what.rstrip("%"), "pattern": str(a.get("pattern") or "*"), "then": then, "value": value}


def _words(r: dict) -> str:
    return f"When {_WORDS[r['when']].format(**r)}, {_then_words(r)}"


@tool(confirm=lambda a: "Make this rule?\n" + _words(_build(a)) + "\n\nIt runs by itself while Nasko is on.", category="automation")
def add_rule(when: str, then: str, value: str, what: str = "", pattern: str = "*", name: str = "") -> str:
    """Make an automatic rule: when something happens, do something ('when a PDF lands in Downloads move it to School', 'when I open Minecraft turn on game mode').

    Args:
        when: file (a new file in a folder), app_opened, app_closed, battery_below, plugged_in or unplugged.
        then: move_to, copy_to (a folder), tool (run one tool), task (a bigger job in words) or say.
        value: The folder, the sentence, the job, or for tool JSON like {"name": "game_mode", "args": {"action": "on"}}. {file} stands for the new file.
        what: file: the folder. app: the program or window name, e.g. 'minecraft'. battery: the percentage.
        pattern: file: which files, e.g. '*.pdf' or '*.jpg,*.png'.
        name: Short name for the rule.
    """
    r = _build({"when": when, "then": then, "value": value, "what": what, "pattern": pattern})
    rules.RULES.add({**r, "name": name or _words(r)[:60], "on": True, "since": time.time(), "done": [], "runs": 0})
    bus.emit("data_changed", what="automations")
    return "Done. " + _words(r) + "."


@tool(category="automation")
def my_rules(action: str = "list", name: str = "") -> dict:
    """The automatic rules: list them, turn one on or off, or remove one.

    Args:
        action: list, on, off or remove.
        name: Its id or words from it.
    """
    items = rules.RULES.all()
    if action == "list":
        return {"rules": [f"{r['id']}: {_words(r)}" + ("" if r.get("on", True) else " (off)") + (f" [last error: {r['error']}]" if r.get("error") else "") for r in items]}
    hits = [r for r in items if name and (name == r["id"] or name.lower() in f"{r['name']} {_words(r)}".lower())]
    if len(hits) != 1:
        return {"error": "Which one? " + "; ".join(_words(r) for r in hits)} if hits else {"error": "No rule matches that."}
    if action == "remove":
        rules.RULES.remove(hits[0]["id"])
        return {"result": "Removed."}
    rules.RULES.update(hits[0]["id"], on=action == "on", fails=0, since=time.time())
    return {"result": f"The rule is {'on' if action == 'on' else 'off'}."}


# ------------------------------------------------------------------ PC doctor

def _events() -> list[str]:
    """Serious entries in Windows' own log from the last two days."""
    if not config.IS_WINDOWS:
        return []
    ps = ("Get-WinEvent -FilterHashtable @{LogName='System','Application'; Level=1,2; StartTime=(Get-Date).AddDays(-2)} -MaxEvents 200 -ErrorAction SilentlyContinue | "
          "Group-Object ProviderName | Sort-Object Count -Descending | Select-Object -First 5 | ForEach-Object { \"$($_.Count)x $($_.Name)\" }")
    return [ln.strip() for ln in quiet(["powershell", "-NoProfile", "-Command", ps], 40).stdout.splitlines() if ln.strip()]


@tool(category="system", timeout=120)
def pc_doctor(problem: str = "") -> dict:
    """Find out why the PC is slow, hot, loud or full, and what to do about it. Only looks, changes nothing.

    Args:
        problem: What the user notices, e.g. 'slow', 'hot', 'games lag'.
    """
    cores = psutil.cpu_count() or 1
    procs = []
    for p in psutil.process_iter(["name"]):
        try:
            p.cpu_percent(None)
            procs.append(p)
        except psutil.Error:
            pass
    io0, t0 = psutil.disk_io_counters(), time.time()
    psutil.cpu_percent(None)
    time.sleep(2)
    cpu, by_cpu, by_mem = psutil.cpu_percent(None), {}, {}
    for p in procs:
        try:
            n = (p.info["name"] or "?").removesuffix(".exe")
            if p.pid and n != "System Idle Process":
                by_cpu[n] = by_cpu.get(n, 0) + p.cpu_percent(None) / cores
                by_mem[n] = by_mem.get(n, 0) + p.memory_info().rss
        except psutil.Error:
            pass
    io1, ram, root = psutil.disk_io_counters(), psutil.virtual_memory(), "C:\\" if config.IS_WINDOWS else "/"
    disk, up, freq = psutil.disk_usage(root), (time.time() - psutil.boot_time()) / 3600, psutil.cpu_freq()
    mbs = ((io1.read_bytes + io1.write_bytes - io0.read_bytes - io0.write_bytes) / (time.time() - t0) / 1e6) if io0 and io1 else 0
    top_cpu = sorted(by_cpu.items(), key=lambda x: -x[1])[:3]
    top_mem = sorted(by_mem.items(), key=lambda x: -x[1])[:3]
    found, advice = [], []

    def note(what: str, do: str) -> None:
        found.append(what)
        advice.append(do)

    if cpu > 70:
        note(f"The processor is {cpu:.0f}% busy, mostly {top_cpu[0][0]} ({top_cpu[0][1]:.0f}%).", f"Close or restart {top_cpu[0][0]} if you don't need it (close_app).")
    if ram.percent > 80:
        note(f"Memory is {ram.percent:.0f}% full. The biggest are {', '.join(f'{n} ({m / 1e9:.1f} GB)' for n, m in top_mem)}.", f"Close {top_mem[0][0]} or some browser tabs.")
    if disk.percent > 88 or disk.free < 15e9:
        note(f"The disk is {disk.percent:.0f}% full, {disk.free / 1e9:.0f} GB left. Windows slows down below about 15 GB.", "Free some space: system_cleanup, then biggest_files.")
    if mbs > 80:
        note(f"The disk is very busy right now ({mbs:.0f} MB/s).", "Wait for updates, a virus scan or a download to finish.")
    if up > 24 * 5:
        note(f"The PC hasn't been restarted for {up / 24:.0f} days.", "Restart it (power_action). It clears a lot of small problems.")
    if freq and freq.max and freq.current < freq.max * 0.55 and cpu > 50:
        note(f"The processor runs at {freq.current / 1000:.1f} of {freq.max / 1000:.1f} GHz while busy. It may be too hot, or saving power.", "Plug in the charger, set Windows' power mode to best performance, and clean the fans.")
    bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if bat and not bat.power_plugged and re.search(r"slow|lag|game", problem, re.I):
        note("It runs on battery, so Windows holds the speed back.", "Plug in the charger for games.")
    autostart = 0
    if config.IS_WINDOWS:
        try:
            from .tuneup_tools import startup_apps

            autostart = len(startup_apps().get("startup", []))
        except Exception:
            pass
        if autostart > 12:
            note(f"{autostart} programs start together with Windows.", "Turn off the ones you don't need (startup_apps).")
        temp = 0
        try:
            from .tuneup_tools import system_cleanup

            m = re.search(r"([\d.]+) GB", system_cleanup(True))
            temp = float(m[1]) if m else 0
        except Exception:
            pass
        if temp > 3:
            note(f"{temp:.0f} GB of temporary files.", "Clean them up with system_cleanup.")
    return {"findings": found or ["Nothing stands out. The PC looks healthy right now."], "what_to_do": advice,
            "numbers": {"processor": f"{cpu:.0f}%", "memory": f"{ram.percent:.0f}%", "disk_free": f"{disk.free / 1e9:.0f} GB", "on_for": f"{up:.0f} hours",
                        "most_processor": [f"{n} {c:.0f}%" for n, c in top_cpu], "most_memory": [f"{n} {m / 1e9:.1f} GB" for n, m in top_mem], "start_with_windows": autostart},
            "windows_errors_last_2_days": _events(), "note": "Explain it simply, worst thing first, and offer to do the fix."}


# ------------------------------------------------------------------ saved setups
SETUPS = JsonList("setups.json", keep=40)


def _open_windows() -> list[dict]:
    if not config.IS_WINDOWS:
        raise RuntimeError("Saving window setups works on Windows only.")
    import ctypes
    from ctypes import wintypes

    user32, out = ctypes.windll.user32, []  # type: ignore[attr-defined]
    for hwnd, l, t, r, b in guard.visible_windows():
        title = guard.window_text(hwnd)
        if guard.is_own_window(title):
            continue
        pid, rect = wintypes.DWORD(), wintypes.RECT()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
        try:
            exe = psutil.Process(pid.value).exe()
        except psutil.Error:
            continue
        out.append({"hwnd": hwnd, "exe": exe, "title": title[:120], "rect": [rect.left, rect.top, rect.right, rect.bottom], "max": bool(user32.IsZoomed(wintypes.HWND(hwnd)))})
    return out


def _place(hwnd: int, w: dict) -> None:
    import ctypes
    from ctypes import wintypes

    user32, h = ctypes.windll.user32, wintypes.HWND(hwnd)  # type: ignore[attr-defined]
    user32.ShowWindow(h, 9)
    l, t, r, b = w["rect"]
    user32.SetWindowPos(h, None, l, t, r - l, b - t, 0x0014)
    if w["max"]:
        user32.ShowWindow(h, 3)


def _setup(name: str) -> dict:
    q = name.lower().replace("setup", "").strip()
    hits = [s for s in SETUPS.all() if s["name"].lower() == q] or [s for s in SETUPS.all() if q and q in s["name"].lower()]
    if not hits:
        raise ValueError("I don't have a setup with that name. I have: " + (", ".join(s["name"] for s in SETUPS.all()) or "none yet") + ".")
    return hits[-1]


def _ask_setup(a: dict) -> str | None:
    if a.get("action") != "open":
        return None
    return "Open this setup?\n" + "\n".join(dict.fromkeys(Path(w["exe"]).stem for w in _setup(a.get("name", ""))["windows"]))


@tool(confirm=_ask_setup, category="system", timeout=90)
def window_setup(action: str, name: str = "") -> dict:
    """Remember which apps are open and where ('save this as my coding setup'), and bring it all back later ('coding setup').

    Args:
        action: save, open, list or remove.
        name: The setup's name, e.g. 'coding'.
    """
    a = action.lower().strip()
    if a == "list":
        return {"setups": [f"{s['name']}: {', '.join(dict.fromkeys(Path(w['exe']).stem for w in s['windows']))}" for s in SETUPS.all()]}
    if a == "save":
        clean = name.lower().replace("setup", "").strip()
        if not clean:
            return {"error": "What should I call it?"}
        wins = [{k: w[k] for k in ("exe", "title", "rect", "max")} for w in _open_windows()]
        if not wins:
            return {"error": "I see no open windows."}
        for s in SETUPS.all():
            if s["name"] == clean:
                SETUPS.remove(s["id"])
        SETUPS.add({"name": clean, "windows": wins, "ts": time.time()})
        return {"result": f"Saved '{clean}' with {len(wins)} windows: {', '.join(dict.fromkeys(Path(w['exe']).stem for w in wins))}."}
    s = _setup(name)
    if a == "remove":
        SETUPS.remove(s["id"])
        return {"result": f"Removed '{s['name']}'."}
    if a != "open":
        return {"error": "I can save, open, list or remove."}
    todo, failed, used = list(s["windows"]), [], set()

    def settle() -> None:
        for w in list(todo):
            words = set(re.findall(r"\w{3,}", w["title"].lower()))
            same = [o for o in _open_windows() if o["hwnd"] not in used and Path(o["exe"]).name.lower() == Path(w["exe"]).name.lower()]
            if same:
                best = max(same, key=lambda o: len(words & set(re.findall(r"\w{3,}", o["title"].lower()))))
                used.add(best["hwnd"])
                _place(best["hwnd"], w)
                todo.remove(w)

    settle()
    for exe in dict.fromkeys(w["exe"] for w in todo):
        try:
            if "windowsapps" in exe.lower() or not Path(exe).is_file():
                REGISTRY["open_app"].func(Path(exe).stem)
            else:
                subprocess.Popen([exe], cwd=str(Path(exe).parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            failed.append(Path(exe).stem)
    end = time.time() + 40
    while todo and time.time() < end:
        time.sleep(1.5)
        settle()
    missing = list(dict.fromkeys([Path(w["exe"]).stem for w in todo] + failed))
    return {"result": f"Your {s['name']} setup is back." + (f" I couldn't place: {', '.join(missing)}." if missing else "")}
