"""Schedule tasks and watch for things."""
from __future__ import annotations

from datetime import datetime

from .. import automation
from ..events import bus
from .registry import tool


@tool(confirm=lambda a: f"Let Nasko do this on his own?\n{a['goal']}\nWhen: {a['when']} ({a.get('repeat') or 'once'})",
      category="automation")
def schedule_task(goal: str, when: str, repeat: str = "once") -> str:
    """Run a task automatically later, once or repeatedly ('every weekday at 8 brief me'). Use remind_at for a plain reminder.

    Args:
        goal: The complete task in plain words.
        when: First run as 'YYYY-MM-DD HH:MM' local time.
        repeat: once, daily, weekdays, weekly, hourly, or every:MINUTES (for example every:30).
    """
    job = automation.add_schedule(goal, when, repeat)
    bus.emit("data_changed", what="automations")
    return f"Scheduled. First run {datetime.fromtimestamp(job['at']):%A %d %B at %H:%M}, repeat: {job['repeat']}."


def _watch_question(a: dict) -> str | None:
    if a.get("kind", "").lower() not in ("webpage", "price"):
        return None
    from .pc_tools import _host_is_private
    from urllib.parse import urlparse

    target = a.get("target", "")
    host = urlparse(target if "://" in target else "https://" + target).hostname or ""
    return f"Keep checking a page on your own network?\n{target[:200]}" if _host_is_private(host) else None


@tool(confirm=_watch_question, category="automation", timeout=90)
def watch_for(kind: str, target: str, value: str = "") -> str:
    """Keep an eye on something and alert the user when it happens.

    Args:
        kind: email, webpage, price, file, battery or process.
        target: email: a Gmail search like 'from:ivan'. webpage/price: the URL. file: a folder or file path. battery: percent. process: program name.
        value: webpage: words to wait for (empty = any change). price: alert at or below this number (empty = any drop).
    """
    w = automation.add_watch(kind, target, value)
    bus.emit("data_changed", what="automations")
    return f"Watching ({w['kind']}: {w['target']}). I'll tell you."


@tool(category="automation")
def list_scheduled() -> dict:
    """List scheduled tasks and watchers, with their ids."""
    return {
        "scheduled": [f"{j['id']}: {datetime.fromtimestamp(j['at']):%a %d %b %H:%M} ({j['repeat']}) {j['goal']}" for j in automation.SCHEDULES.all()],
        "watching": [f"{w['id']}: {w['kind']} {w['target']} {w['value']}".strip() for w in automation.WATCHES.all()],
    }


@tool(category="automation")
def cancel_scheduled(item: str) -> str:
    """Stop a scheduled task or a watcher.

    Args:
        item: Its id, or words from it. 'all' stops everything.
    """
    q = item.lower().strip()
    hits = []
    for book, text in ((automation.SCHEDULES, lambda i: i["goal"]), (automation.WATCHES, lambda i: f"{i['kind']} {i['target']}")):
        hits += [(book, i["id"], text(i)) for i in book.all() if q == "all" or q == i["id"] or (len(q) > 2 and q in text(i).lower())]
    if not hits:
        return "Nothing scheduled matches that."
    if len(hits) > 1 and q != "all":
        return "Which one? " + "; ".join(f"{i}: {t}" for _, i, t in hits[:8])
    for book, id_, _ in hits:
        book.remove(id_)
    bus.emit("data_changed", what="automations")
    return f"Stopped {len(hits)}."
