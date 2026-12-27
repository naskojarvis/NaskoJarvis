"""Automatic rules: "when a PDF lands in Downloads, move it to School", "when Minecraft opens, turn on game mode".

tick() is called every 10 seconds. A rule only acts on what happens after it was made, and anything risky it starts still asks on screen.
"""
from __future__ import annotations

import asyncio
import fnmatch
import json
import logging
import shutil
import time
from pathlib import Path

import psutil

from . import config, guard, popups, proactive, undo
from .events import bus
from .store import JsonList

log = logging.getLogger("nasko.rules")
RULES = JsonList("rules.json", keep=100)
WHEN = ("file", "app_opened", "app_closed", "battery_below", "plugged_in", "unplugged")
THEN = ("move_to", "copy_to", "tool", "task", "say")
_PART = (".crdownload", ".part", ".tmp", ".download", ".partial")
_seen: dict = {"apps": None, "power": None, "low": set(), "sizes": {}}


def running() -> set[str]:
    """Names of programs, plus the titles of open windows (Minecraft runs as 'javaw')."""
    names = {(p.info["name"] or "").lower().removesuffix(".exe") for p in psutil.process_iter(["name"])}
    if config.IS_WINDOWS:
        names |= {"title:" + guard.window_text(w[0]).lower() for w in guard.visible_windows()}
    return names


def _is_open(what: str, apps: set[str]) -> bool:
    q = what.lower().removesuffix(".exe").strip()
    return any(a == q or (a.startswith("title:") and q in a) for a in apps)


def _new_files(rule: dict) -> list[Path]:
    folder, pattern = Path(rule["what"]), rule.get("pattern") or "*"
    out = []
    for p in folder.iterdir() if folder.is_dir() else ():
        try:
            st = p.stat()
        except OSError:
            continue
        if not p.is_file() or p.suffix.lower() in _PART or p.name.startswith(("~$", ".")) or not any(fnmatch.fnmatch(p.name.lower(), x.strip().lower()) for x in pattern.split(",")):
            continue
        if max(st.st_mtime, st.st_ctime) < rule["since"] or f"{p.name}:{int(st.st_mtime)}" in rule.get("done", []):
            continue
        key = str(p)
        if _seen["sizes"].get(key) != st.st_size or not st.st_size:         # still being written: look again next time
            _seen["sizes"][key] = st.st_size
            continue
        _seen["sizes"].pop(key, None)
        out.append(p)
    return out


def _fill(text: str, file: Path | None) -> str:
    return text.replace("{file}", str(file or "")).replace("{name}", file.name if file else "")


def act(rule: dict, file: Path | None = None) -> str:
    """Carry out the 'then' part. Returns what happened."""
    kind, value = rule["then"], rule["value"]
    if kind in ("move_to", "copy_to") and file:
        from .tools.common import free_target

        dest = Path(value)
        dest.mkdir(parents=True, exist_ok=True)
        new = free_target(dest / file.name)
        if kind == "move_to":
            shutil.move(str(file), str(new))
            undo.record_moves([(file, new)], f"rule: {file.name}")
        else:
            shutil.copy2(file, new)
        return f"{'Moved' if kind == 'move_to' else 'Copied'} {file.name} to {dest.name}."
    if kind == "say":
        return _fill(value, file)
    loop = bus._loop
    if not loop:
        return ""
    if kind == "tool":
        from .tools import run_tool

        call = json.loads(value)
        args = {k: _fill(v, file) if isinstance(v, str) else v for k, v in call.get("args", {}).items()}
        res = asyncio.run_coroutine_threadsafe(run_tool(call["name"], args, popups.ask_user), loop).result(180)
        if "error" in res:
            raise RuntimeError(res["error"])
        return str(res.get("result") or f"{call['name'].replace('_', ' ')}: done.")[:200]
    from . import tasks

    loop.call_soon_threadsafe(lambda: tasks.start(_fill(value, file), popups.ask_user))
    return ""


def _fire(rule: dict, file: Path | None = None) -> None:
    if file:
        st = file.stat()
        RULES.update(rule["id"], done=[*rule.get("done", []), f"{file.name}:{int(st.st_mtime)}"][-300:])       # first, so a crash can't repeat it
    try:
        text = act(rule, file)
        RULES.update(rule["id"], runs=rule.get("runs", 0) + 1, last=time.time(), error="")
        if text:
            proactive.say(text)
    except Exception as exc:
        log.warning("rule %s: %s", rule["id"], exc)
        fails = rule.get("fails", 0) + 1
        RULES.update(rule["id"], error=str(exc)[:200], fails=fails, on=fails < 5)
        proactive.say(f"My rule '{rule['name']}' didn't work: {str(exc)[:140]}" + (" I turned it off." if fails >= 5 else ""))


def tick() -> None:
    rules = [r for r in RULES.all() if r.get("on", True)]
    kinds = {r["when"] for r in rules}
    if kinds & {"app_opened", "app_closed"}:
        now, before = running(), _seen["apps"]
        _seen["apps"] = now
        if before is not None:
            for r in rules:
                if r["when"] in ("app_opened", "app_closed"):
                    was, is_ = _is_open(r["what"], before), _is_open(r["what"], now)
                    if (r["when"] == "app_opened" and is_ and not was) or (r["when"] == "app_closed" and was and not is_):
                        _fire(r)
    else:
        _seen["apps"] = None
    bat = psutil.sensors_battery() if kinds & {"battery_below", "plugged_in", "unplugged"} and hasattr(psutil, "sensors_battery") else None
    if bat:
        before, _seen["power"] = _seen["power"], bat.power_plugged
        for r in rules:
            if before is not None and before != bat.power_plugged and r["when"] == ("plugged_in" if bat.power_plugged else "unplugged"):
                _fire(r)
            if r["when"] == "battery_below":
                low = not bat.power_plugged and bat.percent <= float(r["what"])
                if low and r["id"] not in _seen["low"]:
                    _seen["low"].add(r["id"])
                    _fire(r)
                elif not low:
                    _seen["low"].discard(r["id"])
    for r in rules:
        if r["when"] == "file":
            for p in _new_files(r)[:20]:
                _fire(RULES.get(r["id"]) or r, p)
