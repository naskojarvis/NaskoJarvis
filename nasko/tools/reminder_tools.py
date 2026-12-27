"""Reminders for a specific date and time. Unlike timers they survive restarts."""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime

from .. import config, popups
from ..events import bus
from .registry import tool

_FILE = config.DATA_DIR / "reminders.json"
_LOCK = threading.Lock()
_started = False


def _load() -> list[dict]:
    try:
        data = json.loads(_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    _FILE.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")


def _check() -> None:
    now = time.time()
    with _LOCK:
        items = _load()
        due = [r for r in items if r["at"] <= now]
        if not due:
            return
        _save([r for r in items if r["at"] > now])
    for r in due:
        late = now - r["at"] > 120
        when = datetime.fromtimestamp(r["at"]).strftime("%d %b %H:%M")
        bus.emit("reminder", text=r["text"], late=late, was_due=when)
        popups.show("Reminder", r["text"] + (f"\n(was due {when})" if late else ""), kind="alert")


def start() -> None:
    """Called once by the server. Checks every 15 seconds, and straight away to catch reminders missed while the PC was off."""
    global _started
    if _started:
        return
    _started = True

    def loop() -> None:
        while True:
            try:
                _check()
            except Exception:
                pass
            time.sleep(15)

    threading.Thread(target=loop, daemon=True, name="nasko-reminders").start()


@tool(category="utility")
def remind_at(when: str, text: str) -> str:
    """Set a reminder for a specific date and time (it survives restarts, unlike a timer).

    Args:
        when: Local time as 'YYYY-MM-DD HH:MM' (24-hour). Work out the exact date from today's date yourself.
        text: What to remind the user about.
    """
    try:
        at = datetime.strptime(when.strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        return "I need the time as YYYY-MM-DD HH:MM."
    if at.timestamp() <= time.time():
        return "That time is already in the past."
    with _LOCK:
        items = _load()
        items.append({"id": uuid.uuid4().hex[:6], "at": at.timestamp(), "text": text.strip()})
        _save(items)
    return f"I'll remind you on {at:%A %d %B at %H:%M}: {text.strip()}"


@tool(category="utility")
def list_reminders() -> dict:
    """List upcoming reminders."""
    with _LOCK:
        items = sorted(_load(), key=lambda r: r["at"])
    return {"reminders": [f"{r['id']}: {datetime.fromtimestamp(r['at']):%a %d %b %H:%M} - {r['text']}" for r in items]}


@tool(category="utility")
def cancel_reminder(text_or_id: str) -> str:
    """Cancel a reminder by its id or by words from its text.

    Args:
        text_or_id: The reminder id, or part of its text.
    """
    q = text_or_id.lower().strip()
    with _LOCK:
        items = _load()
        keep = [r for r in items if r["id"] != q and q not in r["text"].lower()]
        _save(keep)
    return f"Cancelled {len(items) - len(keep)} reminder(s)."
