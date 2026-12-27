"""Settings the user can change in Nasko's room, without opening .env. Keys and passwords stay in .env and are never shown here."""
from __future__ import annotations

import json

from . import config
from .store import JsonList

SAVED = JsonList("settings.json", keep=1)
# name -> (group, label, what it does, kind, extra)
ITEMS: dict[str, tuple] = {
    "USER_NAME": ("You", "Your name", "What Nasko calls you", "text", 30), "DEFAULT_CITY": ("You", "Your city", "For the weather", "text", 60),
    "VOICE": ("Voice", "Nasko's voice", "From the next talk on", "choice", config.VOICES), "MUSIC_SLEEP": ("Voice", "Sleep after 'play ...'", "So a song isn't taken for talking", "switch", None),
    "IDLE_SLEEP_MIN": ("Voice", "Sleeps after", "Minutes without a word", "number", (1, 60)),
    "WATCH_ALWAYS_EVERY_SEC": ("Screen", "A picture every", "Seconds, while you talk. More saves your free voice limit", "number", (3, 120)), "WATCH_LOOKS_PER_DAY": ("Screen", "Looks while he sleeps", "Per day, at most", "number", (0, 300)),
    "LIGHT_MODE": ("Games", "Light mode", "Makes himself small while you play", "switch", None), "COACH_EVERY_SEC": ("Games", "Coach looks every", "Seconds", "number", (5, 60)),
    "PLAY_THINK_SEC": ("Games", "New plan every", "Seconds, when he plays himself", "number", (8, 90)), "MC_MEMORY_MB": ("Games", "Memory for the Minecraft world", "Megabytes", "number", (700, 6000)),
    "CHECK_WORK": ("Quality", "Check his own work", "Looks after each job whether it really worked", "switch", None), "WEEKLY_TEST": ("Quality", "Weekly test", "Tries all tools when you're away", "switch", None),
    "PRESENCE": ("Every day", "Greeting and breaks", "Says hello and reminds you to rest", "switch", None), "BREAK_AFTER_MIN": ("Every day", "Break after", "Minutes, 0 is never", "number", (0, 300)),
    "FOLLOW_UPS": ("Every day", "Remember promises", "Asks about things you wanted to do", "switch", None), "EVENT_ALERT_MIN": ("Every day", "Calendar reminder", "Minutes before", "number", (0, 120)),
}


def load() -> None:
    """At the start: what the user changed here wins over .env."""
    for k, v in ((SAVED.all() or [{}])[-1].get("values") or {}).items():
        if k in ITEMS and _fits(k, v) is not None:
            setattr(config, k, _fits(k, v))


def _fits(name: str, value):
    """The value in its right form, or None."""
    kind, extra = ITEMS[name][3], ITEMS[name][4]
    if kind == "switch":
        return value if isinstance(value, bool) else None
    if kind == "number":
        try:
            return max(extra[0], min(extra[1], int(value)))
        except (TypeError, ValueError):
            return None
    if kind == "choice":
        return value if value in extra else None
    text = " ".join(str(value).split())[:extra]
    return text if text or name != "USER_NAME" else None


def change(name: str, value) -> object:
    if name not in ITEMS:
        raise ValueError("I don't have that setting.")
    v = _fits(name, value)
    if v is None:
        raise ValueError("That value doesn't fit.")
    setattr(config, name, v)
    now = (SAVED.all() or [{}])[-1].get("values") or {}
    SAVED.save([{"id": "s", "values": {**now, name: v}}])
    return v


def all_() -> list[dict]:
    return [{"name": k, "group": g, "label": label, "about": about, "kind": kind, "extra": extra, "value": json.loads(json.dumps(getattr(config, k)))} for k, (g, label, about, kind, extra) in ITEMS.items()]
