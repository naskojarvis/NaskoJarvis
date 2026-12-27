"""Install and update programs with winget (Windows' own app installer), and the volume of single apps."""
from __future__ import annotations

import re
import time
from functools import lru_cache

from .. import config
from .common import quiet
from .registry import tool

_FLAGS = ["--disable-interactivity"]
_AGREE = ["--accept-source-agreements", "--accept-package-agreements"]


def _winget(args: list[str], timeout: int = 60) -> str:
    if not config.IS_WINDOWS:
        raise RuntimeError("Installing apps works on Windows only.")
    try:
        res = quiet(["winget", *args, *_FLAGS], timeout)
    except FileNotFoundError:
        raise RuntimeError("Windows' app installer (winget) is missing. Install 'App Installer' from the Microsoft Store.")
    return res.stdout + ("\n" + res.stderr if res.returncode and res.stderr else "")


def table(text: str) -> list[list[str]]:
    """winget prints a table with a line of dashes under the headings. Returns the cells of each row, in any Windows language."""
    lines = [ln.split("\r")[-1].rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
    rule = next((i for i, ln in enumerate(lines) if re.fullmatch(r"-{20,}", ln.strip())), None)
    if not rule:
        return []
    starts = [m.start() for m in re.finditer(r"(?:(?<=^)|(?<=\s))\S+", lines[rule - 1])]
    out = []
    for ln in lines[rule + 1:]:
        if not ln.strip() or len(ln) < starts[min(2, len(starts) - 1)]:
            break
        out.append([ln[a:b].strip() for a, b in zip(starts, [*starts[1:], None])])
    return out


@lru_cache(maxsize=40)
def _find(name: str, _hour: int) -> tuple[tuple[str, str, str], ...]:
    rows = table(_winget(["search", name, "--source", "winget", "--accept-source-agreements"]))
    return tuple((r[0], r[1], r[2]) for r in rows if len(r) > 2 and "." in r[1])


def pick(name: str) -> tuple[str, str, str]:
    """(name, id, version) of the package the user means. Raises ValueError with the options when it isn't clear."""
    q = name.lower().strip()
    rows = _find(q, int(time.time() // 3600))
    if not rows:
        raise ValueError(f"I can't find '{name}' in Windows' app catalogue. Check the spelling, or it may only be on its own website.")
    same = [r for r in rows if r[0].lower() == q or r[1].lower() == q] or [r for r in rows if r[1].lower().split(".")[-1] == q.replace(" ", "")]
    if same:
        return same[0]
    near = [r for r in rows if r[0].lower().startswith(q)]
    if len(near) == 1 or len(rows) == 1:
        return (near or rows)[0]
    raise ValueError("Which one? " + "; ".join(f"{r[0]} ({r[1]})" for r in (near or rows)[:6]))


def _ask_install(a: dict) -> str:
    n, i, v = pick(a["name"])
    return f"Install {n} {v}?\nPackage: {i}, by {i.split('.')[0]}, through Windows' app installer.\nThis also accepts the program's licence terms for you."


@tool(confirm=_ask_install, category="apps", timeout=1200)
def install_app(name: str) -> str:
    """Install a program through Windows' own app installer: no websites, no fake download buttons.

    Args:
        name: The program, e.g. 'OBS Studio', or its exact package id.
    """
    n, i, _ = pick(name)
    out = _winget(["install", "--id", i, "--exact", "--source", "winget", "--silent", *_AGREE], 1150)
    if re.search(r"0x[0-9a-f]{8}|failed|error", out, re.I) and not re.search(r"success", out, re.I):
        last = [ln for ln in out.splitlines() if ln.strip()][-1:]
        return f"Windows couldn't install {n}: {last[0][:240] if last else 'no reason given'}"
    return f"{n} is installed."


def updates() -> list[tuple[str, str, str, str]]:
    return [(r[0], r[1], r[2], r[3]) for r in table(_winget(["upgrade", "--source", "winget", "--accept-source-agreements"], 90)) if len(r) > 3 and "." in r[1]]


def _ask_update(a: dict) -> str | None:
    if a.get("action", "list") == "list":
        return None
    if a["action"] == "all":
        return "Update these programs?\n" + "\n".join(f"{n}: {old} -> {new}" for n, _, old, new in updates()) + "\n\nSave your work first: some of them close while updating."
    return f"Update {a.get('name')}?"


@tool(confirm=_ask_update, category="apps", timeout=3600)
def update_apps(action: str = "list", name: str = "") -> dict:
    """See which programs have updates, and install the updates.

    Args:
        action: list, all, or one.
        name: one: which program.
    """
    found = updates()
    if action == "list":
        return {"updates": [f"{n}: {old} -> {new}" for n, _, old, new in found]} if found else {"result": "Everything is up to date."}
    if action == "all":
        if not found:
            return {"result": "Everything is up to date."}
        good, bad = [], []
        for n, i, _, _ in found:
            out = _winget(["upgrade", "--id", i, "--exact", "--source", "winget", "--silent", *_AGREE], 900)
            (good if re.search(r"success", out, re.I) or not re.search(r"0x[0-9a-f]{8}|failed|error", out, re.I) else bad).append(n)
        return {"updated": good, "not_updated": bad}
    hit = [f for f in found if name and name.lower() in f"{f[0]} {f[1]}".lower()]
    if len(hit) != 1:
        return {"error": "Which one? " + "; ".join(h[0] for h in hit)} if hit else {"result": f"There is no update for {name}."}
    out = _winget(["upgrade", "--id", hit[0][1], "--exact", "--source", "winget", "--silent", *_AGREE], 900)
    return {"result": f"{hit[0][0]}: " + ("updated." if re.search(r"success", out, re.I) else (out.strip().splitlines() or ["done"])[-1][:200])}


# ------------------------------------------------------------------ volume per app

def _sessions() -> dict[str, list]:
    if not config.IS_WINDOWS:
        raise RuntimeError("The volume of single apps works on Windows only.")
    import comtypes

    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    from pycaw.pycaw import AudioUtilities

    out: dict[str, list] = {}
    for s in AudioUtilities.GetAllSessions():
        if s.Process:
            out.setdefault(re.sub(r"\.exe$", "", s.Process.name(), flags=re.I), []).append(s.SimpleAudioVolume)
    return out


@tool(category="system")
def app_volume(app: str = "", level: int = -1, change: int = 0, mute: str = "") -> dict:
    """The volume of one app, separate from the rest ('Discord quieter', 'mute Chrome', 'game to 80'). Without an app it lists what's playing.

    Args:
        app: Program name, e.g. 'discord', 'chrome', 'spotify'. Minecraft is 'javaw'.
        level: 0 to 100, or -1 to leave it.
        change: Louder or quieter by this much, e.g. -20.
        mute: on, off, or empty.
    """
    found = _sessions()
    if not app:
        return {"apps": {n: f"{round(v[0].GetMasterVolume() * 100)}%" + (" muted" if v[0].GetMute() else "") for n, v in found.items()}}
    q = {"minecraft": "javaw", "edge": "msedge"}.get(app.lower().strip(), app.lower().strip().replace(" ", ""))
    hits = [n for n in found if q in n.lower()]
    if not hits:
        return {"error": f"{app} isn't playing anything right now. I can hear: {', '.join(found) or 'nothing'}."}
    for n in hits:
        for v in found[n]:
            if level >= 0 or change:
                v.SetMasterVolume(max(0.0, min(1.0, (level / 100 if level >= 0 else v.GetMasterVolume()) + change / 100)), None)
            if mute:
                v.SetMute(1 if mute.lower() in ("on", "true", "yes") else 0, None)
    v = found[hits[0]][0]
    return {"result": f"{hits[0]} is at {round(v.GetMasterVolume() * 100)}%" + (", muted." if v.GetMute() else ".")}
