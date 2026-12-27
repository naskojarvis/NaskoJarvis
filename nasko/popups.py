"""Jarvis's own pop-up windows, and the one place that knows whether a confirmation is waiting.

If a Nasko window is open the popup appears inside it. If not (tray mode), a small separate window opens on the PC.
"""
from __future__ import annotations

import asyncio
import threading
import time
import uuid

from . import desktop
from .events import bus

_LOCK = threading.Lock()
POPUPS: dict[str, dict] = {}
SESSIONS: list = []                 # connected UI sessions, each has a .confirmer
_WAITING: set[str] = set()          # confirmations currently on screen


def confirmation_open() -> bool:
    return bool(_WAITING)


def waiting(cid: str, on: bool) -> None:
    (_WAITING.add if on else _WAITING.discard)(cid)


def show(title: str, message: str, kind: str = "info", buttons: list[str] | None = None) -> str:
    """Show a popup. Safe to call from any thread."""
    pid = uuid.uuid4().hex
    item = {"id": pid, "title": title[:120], "message": message[:3000], "kind": kind,
            "buttons": buttons or ["OK"], "ts": time.time(), "answer": None}
    with _LOCK:
        POPUPS[pid] = item
        for old in sorted(POPUPS, key=lambda k: POPUPS[k]["ts"])[:-40]:
            POPUPS.pop(old)
    if SESSIONS:
        bus.emit("popup", **{k: item[k] for k in ("id", "title", "message", "kind", "buttons")})
    else:
        desktop.open_window(f"/popup?id={pid}", size=(460, 300))
    return pid


def get(pid: str) -> dict | None:
    with _LOCK:
        return POPUPS.get(pid)


def answer(pid: str, choice: str) -> bool:
    with _LOCK:
        item = POPUPS.get(pid)
        if not item or item["answer"] is not None or choice not in item["buttons"]:
            return False
        item["answer"] = choice
    return True


async def ask_user(question: str, timeout: float = 60.0) -> bool:
    """Confirmation for work that nobody started by talking (schedules). Silence means no."""
    if SESSIONS:
        return await SESSIONS[-1].confirmer.ask(question, timeout)
    from .buddy_hub import hub

    if hub.connected():
        return await hub.ask(question, timeout)
    cid = uuid.uuid4().hex
    waiting(cid, True)
    try:
        pid = show("Nasko needs your OK", question, kind="confirm", buttons=["Deny", "Allow"])
        end = time.time() + timeout
        while time.time() < end:
            item = get(pid)
            if item and item["answer"] is not None:
                return item["answer"] == "Allow"
            await asyncio.sleep(0.3)
        return False
    finally:
        waiting(cid, False)
