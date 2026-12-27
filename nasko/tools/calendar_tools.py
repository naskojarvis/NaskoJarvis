"""Calendar: see, add, move, cancel, find free time."""
from __future__ import annotations

from datetime import datetime, timedelta

from .. import calendar_store as cal
from ..events import bus
from .registry import tool


@tool(category="calendar", timeout=120)
def calendar_agenda(days: int = 1) -> dict:
    """Get the calendar agenda from now for the next N days (1 = today). Each event has an id for moving or cancelling.

    Args:
        days: Number of days to look ahead.
    """
    now = datetime.now()
    end = now.replace(hour=23, minute=59, second=59) + timedelta(days=max(0, days - 1))
    return {"events": cal.between(now, end)[:25]}


@tool(category="calendar", timeout=120)
def calendar_add(title: str, start: str, duration_minutes: int = 60, location: str = "") -> str:
    """Add an event to the user's calendar.

    Args:
        title: Event title.
        start: Local start time as 'YYYY-MM-DD HH:MM' (24-hour).
        duration_minutes: Length in minutes.
        location: Optional place.
    """
    e = cal.add(title, start, duration_minutes, location)
    bus.emit("data_changed", what="calendar")
    return f"Added '{title}' on {cal.parse(e['start']):%A %d %B at %H:%M}."


@tool(confirm=lambda a: f"Change calendar event {a['event_id']}?\n" + "\n".join(
    f"{k}: {v}" for k, v in a.items() if k != "event_id" and v), category="calendar", timeout=120)
def calendar_update(event_id: str, start: str = "", title: str = "", duration_minutes: int = 0, location: str = "") -> str:
    """Move, rename or change a calendar event. Get the event id from calendar_agenda first.

    Args:
        event_id: The event's id.
        start: New start as 'YYYY-MM-DD HH:MM', or empty to keep it.
        title: New title, or empty to keep it.
        duration_minutes: New length, or 0 to keep it.
        location: New place, or empty to keep it.
    """
    e = cal.update(event_id, title, start, duration_minutes, location or None)
    bus.emit("data_changed", what="calendar")
    return f"'{e['title']}' is now on {cal.parse(e['start']):%A %d %B at %H:%M}."


@tool(confirm=lambda a: f"Delete calendar event {a['event_id']}?", category="calendar", timeout=120)
def calendar_delete(event_id: str) -> str:
    """Cancel (delete) a calendar event. Get the event id from calendar_agenda first.

    Args:
        event_id: The event's id.
    """
    event = cal.get(event_id)
    if not event:
        return "No event with that id."
    cal.delete(event_id)
    bus.emit("data_changed", what="calendar")
    return f"Deleted '{event['title']}'."


@tool(category="calendar", timeout=120)
def find_free_time(day: str, minutes: int = 60, day_start_hour: int = 9, day_end_hour: int = 18) -> dict:
    """Find free gaps in the calendar on a given day.

    Args:
        day: The date as 'YYYY-MM-DD'.
        minutes: How long the gap must be.
        day_start_hour: Earliest hour to consider.
        day_end_hour: Latest hour to consider.
    """
    gaps = cal.free_slots(day, minutes, day_start_hour, day_end_hour)
    return {"day": day, "free": [f"{a:%H:%M} to {b:%H:%M}" for a, b in gaps] or ["nothing long enough"]}
