"""Things Jarvis does on his own: scheduled tasks, watchers, and calendar alerts.

Runs on the server's event loop. Anything risky inside a scheduled task still asks on screen.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import psutil

from . import calendar_store, config, guard, popups, proactive, rules
from .events import bus
from .store import JsonList

log = logging.getLogger("nasko.automation")
SCHEDULES = JsonList("schedules.json", keep=200)
WATCHES = JsonList("watches.json", keep=100)
WATCH_KINDS = ("email", "webpage", "price", "file", "battery", "process")
_INTERVALS = {"email": 120, "webpage": 900, "price": 1800, "file": 15, "battery": 60, "process": 15}
_alerted: set[str] = set()


# ---------------------------------------------------------------- schedules

def next_run(last: float, repeat: str, now: float | None = None) -> float | None:
    """The next time after `now`, keeping the same clock time for daily/weekly jobs. None = no more runs."""
    now = now or time.time()
    if repeat in ("", "once"):
        return None
    at = datetime.fromtimestamp(last)
    every = re.fullmatch(r"every:(\d+)", repeat)
    if repeat == "hourly" or every:
        step = 3600 if repeat == "hourly" else max(1, int(every.group(1))) * 60
        missed = max(0, int((now - last) // step))
        return last + (missed + 1) * step
    step_days = 7 if repeat == "weekly" else 1
    while at.timestamp() <= now or (repeat == "weekdays" and at.weekday() >= 5):
        at += timedelta(days=step_days)
    return at.timestamp()


def valid_repeat(repeat: str) -> bool:
    return repeat in ("once", "daily", "weekdays", "weekly", "hourly") or bool(re.fullmatch(r"every:[1-9]\d*", repeat))


def add_schedule(goal: str, when: str, repeat: str = "once") -> dict:
    repeat = (repeat or "once").lower().replace(" ", "")
    if not valid_repeat(repeat):
        raise ValueError("Repeat must be once, daily, weekdays, weekly, hourly or every:MINUTES.")
    at = calendar_store.parse(when).timestamp()
    if at <= time.time() or (repeat == "weekdays" and datetime.fromtimestamp(at).weekday() >= 5):
        if repeat == "once":
            raise ValueError("That time is already in the past.")
        at = next_run(at, repeat)
    return SCHEDULES.add({"goal": goal.strip(), "at": at, "repeat": repeat})


def due_schedules(now: float | None = None) -> list[dict]:
    """Take the jobs that should run now and move them to their next time."""
    now = now or time.time()
    due = []
    for job in SCHEDULES.all():
        if job["at"] > now:
            continue
        missed = now - job["at"] > 12 * 3600 and job["repeat"] == "once"
        following = next_run(job["at"], job["repeat"], now)
        if following is None:
            SCHEDULES.remove(job["id"])
        else:
            SCHEDULES.update(job["id"], at=following)
        due.append({**job, "missed": missed})
    return due


# ---------------------------------------------------------------- watchers

def find_price(html: str) -> float | None:
    """Best-effort product price from a page."""
    patterns = (r'"price"\s*:\s*"?(\d[\d.,]*)', r'(?:property|itemprop)=["\'](?:og:price:amount|product:price:amount|price)["\'][^>]*content=["\'](\d[\d.,]*)',
                r'(?:€|\$|£)\s?(\d[\d.,]*)', r'(\d[\d.,]*)\s?(?:€|лв|BGN|EUR|USD)')
    for pattern in patterns:
        m = re.search(pattern, html)
        if m:
            return to_number(m.group(1))
    return None


def to_number(text: str) -> float | None:
    """'1,299.00', '1.299,00', '12,5' -> float"""
    t = text.strip(".,")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", t) else t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def check_watch(w: dict) -> tuple[str | None, dict]:
    """Look once. Returns (alert text or None, new state). The first look only records how things are."""
    kind, target, value = w["kind"], w["target"], w.get("value", "")
    state = dict(w.get("state") or {})
    first = not state.get("seen_once")
    state["seen_once"] = True
    alert = None
    if kind == "battery":
        bat = psutil.sensors_battery()
        low = bool(bat) and not bat.power_plugged and bat.percent <= float(target)
        if low and not state.get("low"):
            alert = f"Battery is at {bat.percent:.0f}%."
        state["low"] = low
    elif kind == "process":
        needle = target.lower().removesuffix(".exe")
        running = any(needle == (p.info["name"] or "").lower().removesuffix(".exe") for p in psutil.process_iter(["name"]))
        if state.get("running") and not running:
            alert = f"{target} has finished or closed."
        state["running"] = running
    elif kind == "file":
        p = Path(target).expanduser()
        if p.is_dir():
            now = sorted(f.name for f in p.iterdir() if f.is_file() and f.suffix.lower() not in (".crdownload", ".part", ".tmp"))
            new = [n for n in now if n not in set(state.get("files", []))]
            if not first and new:
                alert = f"New in {p.name}: {', '.join(new[:5])}"
            state["files"] = now
        else:
            exists = p.exists()
            if exists and state.get("exists") is False:
                alert = f"{p.name} is here."
            state["exists"] = exists
    elif kind == "email":
        from .tools import gmail_tools as g

        mails = (g._smtp_list if g._use_smtp() else g._oauth_list)(f"{target} newer_than:2d", 10)
        ids = [m["id"] for m in mails]
        new = [m for m in mails if m["id"] not in set(state.get("ids", []))]
        if not first and new:
            alert = "New email from " + "; ".join(f"{m.get('from', '?')}: {m.get('subject', '')}" for m in new[:3])
        state["ids"] = (ids + [i for i in state.get("ids", []) if i not in ids])[:200]
    elif kind in ("webpage", "price"):
        import requests

        from .tools.web_tools import _UA, read_webpage

        if kind == "price":
            if guard.is_own_server(target):
                raise PermissionError("I won't watch Nasko's own server.")
            resp = requests.get(target, headers=_UA, timeout=15)
            resp.raise_for_status()
            if guard.is_own_server(resp.url):     # a redirect must not land on the control server either
                raise PermissionError("That page redirects to Nasko's own server.")
            price = find_price(resp.text)
            if price is None:
                raise ValueError("I couldn't find a price on that page.")
            limit = to_number(value) if value else None
            below = limit is not None and price <= limit
            if below and not state.get("below"):
                alert = f"The price is now {price:g}, at or under your {limit:g}."
            elif limit is None and not first and price < state.get("price", price):
                alert = f"The price dropped from {state['price']:g} to {price:g}."
            state.update(price=price, below=below)
            from .tools.care_tools import note_price

            note_price(target, price)
        else:
            text = read_webpage(target, max_chars=50_000)["text"]
            if value:
                found = value.lower() in text.lower()
                if found and not state.get("found"):
                    alert = f"'{value}' is now on the page."
                state["found"] = found
            else:
                digest = hashlib.sha256(text.encode()).hexdigest()
                if not first and digest != state.get("hash"):
                    alert = "The page changed."
                state["hash"] = digest
    else:
        raise ValueError(f"Unknown kind of watch: {kind}")
    return alert, state


def add_watch(kind: str, target: str, value: str = "") -> dict:
    kind = kind.lower().strip()
    if kind not in WATCH_KINDS:
        raise ValueError(f"I can watch: {', '.join(WATCH_KINDS)}.")
    if kind in ("webpage", "price") and not target.startswith(("http://", "https://")):
        target = "https://" + target
    if kind == "file":
        from .tools.file_tools import _resolve

        target = str(_resolve(target))
    watch = {"kind": kind, "target": target.strip(), "value": value.strip(), "state": {}, "checked": 0.0}
    _, watch["state"] = check_watch(watch)          # fails now, not silently later, if it can't work
    watch["checked"] = time.time()
    return WATCHES.add(watch)


def alert(title: str, text: str) -> None:
    """Tell the user every way available."""
    bus.emit("alert", title=title, text=text)
    popups.show(title, text, kind="alert")
    try:
        from .tools.pc_tools import _os_notification

        _os_notification(title, text[:200])
    except Exception:
        pass
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        try:
            from .telegram_bot import send_message

            send_message(f"{title}: {text}")
        except Exception:
            log.warning("Couldn't send the alert to Telegram")


# ---------------------------------------------------------------- the loop

def _watch_pass() -> None:
    now = time.time()
    for w in WATCHES.all():
        if now - w.get("checked", 0) < _INTERVALS.get(w["kind"], 300):
            continue
        try:
            text, state = check_watch(w)
        except Exception as exc:
            log.warning("Watch %s failed: %s", w["id"], exc)
            WATCHES.update(w["id"], checked=now)
            continue
        if WATCHES.update(w["id"], state=state, checked=now) and text:
            alert("Watcher", text)


def _calendar_pass() -> None:
    if config.EVENT_ALERT_MIN <= 0:
        return
    now = datetime.now()
    for e in calendar_store.between(now, now + timedelta(minutes=config.EVENT_ALERT_MIN)):
        key = f"{e['id']}@{e['start']}"
        if not e["all_day"] and calendar_store.parse(e["start"]) > now and key not in _alerted:
            _alerted.add(key)
            alert("Coming up", f"{e['title']} at {e['start'][11:]}" + (f", {e['location']}" if e["location"] else ""))


def _run_due() -> None:
    from . import tasks

    for job in due_schedules():
        if job["missed"]:
            alert("Missed task", f"The PC was off when this should have run: {job['goal']}")
            continue
        tasks.start(job["goal"], popups.ask_user)


async def run() -> None:
    last_calendar = 0.0
    while True:
        try:
            _run_due()
            await asyncio.to_thread(proactive.tick)
            await asyncio.to_thread(_watch_pass)
            await asyncio.to_thread(rules.tick)
            every = 300 if calendar_store.backend() == "google" else 30
            if time.time() - last_calendar >= every:
                last_calendar = time.time()
                await asyncio.to_thread(_calendar_pass)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("automation loop")
        await asyncio.sleep(10)
