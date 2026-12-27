"""One calendar for the voice tools and the Calendar app.

Stored on this PC (data/calendar.json). If Google Calendar is set up, that is used instead,
unless CALENDAR_BACKEND=local is in .env.
"""
from __future__ import annotations

from datetime import datetime, time as dtime, timedelta

from . import config
from .store import JsonList

_LOCAL = JsonList("calendar.json", keep=5000)
FMT = "%Y-%m-%d %H:%M"


def backend() -> str:
    if config.CALENDAR_BACKEND == "local":
        return "local"
    has_google = config.GOOGLE_CREDENTIALS.exists() or (config.DATA_DIR / "google_token.json").exists()
    return "google" if has_google else "local"


def parse(value: str) -> datetime:
    value = value.strip().replace("T", " ")
    for fmt in (FMT, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError("I need the time as YYYY-MM-DD HH:MM.")


def _event(id_: str, title: str, start: datetime, end: datetime, location: str = "", all_day: bool = False) -> dict:
    return {"id": id_, "title": title, "start": start.strftime(FMT), "end": end.strftime(FMT),
            "location": location, "all_day": all_day}


def _gcal():
    from .tools.google_tools import _svc

    return _svc("calendar", "v3").events()


def _from_google(e: dict) -> dict:
    def when(part: dict) -> tuple[datetime, bool]:
        if part.get("dateTime"):
            return datetime.fromisoformat(part["dateTime"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None), False
        return datetime.fromisoformat(part["date"]), True

    start, all_day = when(e["start"])
    end, _ = when(e.get("end", e["start"]))
    return _event(e["id"], e.get("summary", "(no title)"), start, end, e.get("location", ""), all_day)


def between(start: datetime, end: datetime) -> list[dict]:
    """Events that overlap [start, end), soonest first."""
    if backend() == "google":
        items, token = [], None
        while True:
            page = _gcal().list(calendarId="primary", timeMin=start.astimezone().isoformat(),
                                timeMax=end.astimezone().isoformat(), singleEvents=True, orderBy="startTime",
                                maxResults=250, pageToken=token).execute()
            items += page.get("items", [])
            token = page.get("nextPageToken")
            if not token or len(items) >= 1000:
                return [_from_google(e) for e in items]
    hits = [e for e in _LOCAL.all() if parse(e["start"]) < end and parse(e["end"]) > start]
    return sorted(hits, key=lambda e: e["start"])


def get(event_id: str) -> dict | None:
    if backend() == "google":
        try:
            return _from_google(_gcal().get(calendarId="primary", eventId=event_id).execute())
        except Exception:
            return None
    return _LOCAL.get(event_id)


def add(title: str, start: str, duration_minutes: int = 60, location: str = "") -> dict:
    begin = parse(start)
    end = begin + timedelta(minutes=max(5, int(duration_minutes)))
    if backend() == "google":
        body = {"summary": title, "location": location, "start": {"dateTime": begin.astimezone().isoformat()},
                "end": {"dateTime": end.astimezone().isoformat()}}
        return _from_google(_gcal().insert(calendarId="primary", body=body).execute())
    event = _event("", title, begin, end, location)
    event.pop("id")
    return _LOCAL.add(event)


def update(event_id: str, title: str = "", start: str = "", duration_minutes: int = 0, location: str | None = None) -> dict:
    old = get(event_id)
    if not old:
        raise LookupError("No event with that id.")
    begin = parse(start) if start else parse(old["start"])
    length = timedelta(minutes=max(5, int(duration_minutes))) if duration_minutes else parse(old["end"]) - parse(old["start"])
    changes: dict = {}
    if title:
        changes["title"] = title
    if location is not None:
        changes["location"] = location
    if start or duration_minutes:
        changes.update(start=begin.strftime(FMT), end=(begin + length).strftime(FMT), all_day=False)
    if backend() == "google":
        body: dict = {}
        if title:
            body["summary"] = title
        if location is not None:
            body["location"] = location
        if start or duration_minutes:
            body["start"] = {"dateTime": begin.astimezone().isoformat(), "date": None}
            body["end"] = {"dateTime": (begin + length).astimezone().isoformat(), "date": None}
        return _from_google(_gcal().patch(calendarId="primary", eventId=event_id, body=body).execute())
    return _LOCAL.update(event_id, **changes)


def delete(event_id: str) -> bool:
    if backend() == "google":
        _gcal().delete(calendarId="primary", eventId=event_id).execute()
        return True
    return _LOCAL.remove(event_id)


def free_slots(day: str, minutes: int = 60, day_start: int = 9, day_end: int = 18) -> list[tuple[datetime, datetime]]:
    date = parse(day).date()
    start = datetime.combine(date, dtime(max(0, min(23, day_start))))
    end = datetime.combine(date, dtime(0)) + timedelta(hours=max(1, min(24, day_end)))
    if date == datetime.now().date():
        start = max(start, datetime.now().replace(second=0, microsecond=0))
    cursor, gaps = start, []
    for e in between(start, end):
        if e["all_day"]:        # birthdays and holidays don't block the day
            continue
        begin, finish = parse(e["start"]), parse(e["end"])
        if begin - cursor >= timedelta(minutes=minutes):
            gaps.append((cursor, begin))
        cursor = max(cursor, finish)
    if end - cursor >= timedelta(minutes=minutes):
        gaps.append((cursor, end))
    return gaps
