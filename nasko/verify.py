"""Nasko checks his own work: after a tool says "done", the result is looked up in the real world (is the file there? did the program start? is the volume right?).

Nothing here asks Gemini, so it costs nothing. A check that can't tell says nothing. What it finds goes back to Nasko, and into the list in his room.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable

from .store import JsonList

LOG = JsonList("checks.json", keep=300)
CHECKS: dict[str, Callable[[dict, object, dict], tuple[bool | None, str] | None]] = {}


def check(*names: str):
    def deco(fn):
        for n in names:
            CHECKS[n] = fn
        return fn
    return deco


def before(name: str, args: dict) -> object:
    """Something to compare with afterwards."""
    if name in ("open_app", "close_app"):
        return _programs()
    if name in ("delete_path", "move_path"):
        p = _path(args.get("path") or args.get("source"))
        return p.exists() if p else None
    return None


def _path(raw) -> Path | None:
    from .tools.file_tools import _resolve

    try:
        return _resolve(str(raw)) if raw else None
    except (OSError, ValueError):
        return None


def _programs() -> dict[str, int]:
    import psutil

    out: dict[str, int] = {}
    for p in psutil.process_iter(["name"]):
        n = (p.info.get("name") or "").lower().removesuffix(".exe")
        out[n] = out.get(n, 0) + 1
    return out


def _wait(test: Callable[[], bool], seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.25)
    return test()


def _said(res: dict) -> str:
    return str(res.get("result") or "")


@check("write_text_file")
def _written(a, was, res):
    p = _path(a.get("path"))
    if not p or not re.match(r"(?:Wrote|Appended)", _said(res)):
        return None
    if not p.is_file():
        return False, f"{p.name} isn't there"
    text = p.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    want = str(a.get("content", "")).replace("\r\n", "\n").strip()
    return (True, f"{p.name} is saved, {p.stat().st_size} bytes") if want[:2000] in text else (False, f"{p.name} doesn't contain the text")


@check("create_document", "make_folder", "backup_folder")
def _there(a, was, res):
    p = _path(a.get("path"))
    m = re.search(r"([A-Za-z]:[\\/][^\"<>|?*\n]+?\.\w{2,5}|/[^\"\n]+?\.\w{2,5})(?=[\s.,)]|$)", str(res))
    p = Path(m[1]) if m else p
    if not p:
        return None
    return (True, f"{p.name} exists") if p.exists() and (p.is_dir() or p.stat().st_size > 0) else (False, f"{p.name} isn't there or is empty")


@check("move_path")
def _moved(a, was, res):
    src, dst = _path(a.get("source")), _path(a.get("destination"))
    if not src or not dst or not _said(res).startswith("Moved") or not was:
        return None
    dst = dst / src.name if dst.is_dir() and (dst / src.name).exists() else dst
    return (True, f"{dst.name} is in its new place") if dst.exists() and not src.exists() else (False, "the file isn't where it should be")


@check("copy_path")
def _copied(a, was, res):
    src, dst = _path(a.get("source")), _path(a.get("destination"))
    if not src or not dst or not _said(res).startswith("Copied"):
        return None
    dst = dst / src.name if dst.is_dir() and src.is_file() else dst
    return (True, "the copy is complete") if dst.exists() and (src.is_dir() or dst.stat().st_size == src.stat().st_size) else (False, "the copy is missing or incomplete")


@check("delete_path")
def _deleted(a, was, res):
    p = _path(a.get("path"))
    return None if not p or not was or not _said(res).startswith("Moved") else (True, f"{p.name} is gone from its folder") if not p.exists() else (False, f"{p.name} is still there")


@check("download_file")
def _downloaded(a, was, res):
    m = re.match(r"Downloaded (.+?) \(.*?\) to (.+)\.$", _said(res))
    if not m:
        return None
    p = Path(m[2]) / m[1]
    return (True, f"{p.name} is on the disk, {p.stat().st_size} bytes") if p.is_file() and p.stat().st_size else (False, "the downloaded file is missing or empty")


@check("open_app")
def _opened(a, was, res):
    if not _said(res).startswith("Opened") or not isinstance(was, dict):
        return None
    word = re.sub(r"[^a-z0-9]", "", str(a.get("name", "")).lower())

    def up() -> bool:
        from . import guard

        now = _programs()
        w = guard.active_window()
        front = re.sub(r"[^a-z0-9]", "", f"{w['title']} {w['app']}".lower())
        return any(n > was.get(k, 0) for k, n in now.items() if k not in ("conhost", "svchost", "python", "runtimebroker", "backgroundtaskhost")) or bool(word and (word in front or any(word in re.sub(r"[^a-z0-9]", "", k) for k in now)))

    return (True, f"{a.get('name')} is running") if _wait(up, 6) else (None, f"I don't see {a.get('name')} yet. It may still be starting, so don't say it is open")


@check("close_app")
def _closed(a, was, res):
    if not _said(res).startswith("Closed"):
        return None
    needle = str(a.get("name", "")).lower().replace(".exe", "")
    return (True, f"{needle} is closed") if _wait(lambda: not any(needle in n for n in _programs()), 4) else (False, f"{needle} is still running")


@check("set_volume")
def _volume(a, was, res):
    from .tools.registry import REGISTRY

    m = re.search(r"(\d+)\s*%", str(REGISTRY["get_volume"].func()))
    if not m:
        return None
    want = max(0, min(100, int(float(a.get("level", 0)))))
    return (True, f"the volume is {m[1]}%") if abs(int(m[1]) - want) <= 2 else (False, f"the volume is {m[1]}%, not {want}%")


@check("add_todo")
def _todo(a, was, res):
    from .tools.todo_tools import TODOS

    t = str(a.get("text", "")).lower().strip()
    return (True, "it's on the list") if any(t[:40] in x["text"].lower() for x in TODOS.all()) else (False, "it isn't on the list")


@check("add_note")
def _note(a, was, res):
    from .tools.registry import REGISTRY

    return (True, "the note is saved") if str(a.get("text", ""))[:40].lower() in str(REGISTRY["read_notes"].func()).lower() else None


@check("play_song")
def _music(a, was, res):
    from .player import player

    if a.get("when", "now") != "now" or not str(res.get("result", "")).startswith("Playing"):
        return None
    return (True, "the music is running") if _wait(lambda: player.playing and (player.position > 0.4 or bool(player.now and player.now["kind"] == "radio")), 9) else (False, f"the player is open, but I don't hear the song yet{': ' + player.note if player.note else ''}")


def after(name: str, args: dict, was: object, res: dict) -> dict:
    """Adds what a look at the real world says. Never raises."""
    fn = CHECKS.get(name)
    if not fn or "error" in res or "verified" in res:
        return res
    try:
        verdict = fn(args, was, res)
    except Exception:
        return res
    if verdict is None:
        return res
    ok, text = verdict
    if ok is None:                          # can't be sure yet
        return {**res, "checked": text}
    LOG.add({"tool": name, "ok": ok, "text": text[:160], "ts": time.time()})
    if ok:
        return {**res, "verified": True, "checked": text}
    return {**res, "verified": False, "checked": text, "tell_the_user": "I looked, and it did NOT work. Try another way now, or say plainly what is wrong. Don't say it's done."}


def score(days: int = 7) -> dict:
    rows = [r for r in LOG.all() if r["ts"] > time.time() - days * 86400]
    return {"checked": len(rows), "right": sum(r["ok"] for r in rows), "last": rows[-12:][::-1]}
