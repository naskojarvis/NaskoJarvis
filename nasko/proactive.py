"""What Nasko does without being asked: greetings, breaks, nudges, follow-ups, focus sessions, meetings, out-of-office mail.

tick() is called every ~10 seconds from automation.run(). It never interrupts a full-screen game or film, or a focus session.
"""
from __future__ import annotations

import logging
import re
import time
import webbrowser
from datetime import datetime
from email.utils import parseaddr

from . import calendar_store, config, growth, guard, popups
from .events import bus
from .store import JsonList

log = logging.getLogger("nasko.proactive")
NUDGES = JsonList("nudges.json", keep=20)
FOLLOWUPS = JsonList("followups.json", keep=300)
MEETINGS = JsonList("meetings.json", keep=100)
AWAY = JsonList("away.json", keep=1)
GREETED = JsonList("greeted.json", keep=1)
LINES = {"water": "Time for a sip of water.", "eyes": "Look at something far away for 20 seconds. Your eyes will thank you.",
         "stretch": "Stand up and stretch for a minute.", "posture": "Posture check. Shoulders back."}
_focus: dict = {}
_active_since = time.time()
_last_mail = 0.0


def idle_seconds() -> float:
    """How long since the mouse or keyboard was touched. 0 where we can't tell."""
    if not config.IS_WINDOWS:
        return 0.0
    import ctypes

    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]

    info = Info(ctypes.sizeof(Info), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))  # type: ignore[attr-defined]
    return ((ctypes.windll.kernel32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000  # type: ignore[attr-defined]


def say(text: str, kind: str = "nudge") -> None:
    """A light touch: a speech bubble from the desktop buddy, or a popup if he's hidden."""
    from .buddy_hub import hub

    bus.emit("nudge", text=text, kind=kind)
    if not (hub.connected() or popups.SESSIONS):        # the open window shows it in the chat
        popups.show("Nasko", text)


def quiet() -> bool:
    return bool(_focus) or guard.fullscreen_app()


# ------------------------------------------------------------------ focus sessions

def focus_start(minutes: int, rest: int, rounds: int) -> None:
    _focus.clear()
    _focus.update(work=minutes * 60, rest=rest * 60, left=rounds, resting=False, until=time.time() + minutes * 60)
    bus.emit("focus", on=True, until=_focus["until"])


def focus_stop() -> bool:
    was = bool(_focus)
    _focus.clear()
    bus.emit("focus", on=False, until=0)
    return was


def focus_status() -> dict:
    return {"on": True, "resting": _focus["resting"], "minutes_left": max(0, round((_focus["until"] - time.time()) / 60)),
            "rounds_left": _focus["left"]} if _focus else {"on": False}


def _focus_tick(now: float) -> None:
    if not _focus or now < _focus["until"]:
        return
    if _focus["resting"]:
        _focus.update(resting=False, until=now + _focus["work"])
        bus.emit("focus", on=True, until=_focus["until"])
        say("Break's over. Back to it.")
        return
    _focus["left"] -= 1
    if _focus["left"] <= 0:
        focus_stop()
        say("That was the last round. Nice work.", "happy")
        growth.add(25, "a full focus session")
    else:
        _focus.update(resting=True, until=now + _focus["rest"])
        bus.emit("focus", on=False, until=0)
        growth.add(10, "a focus round")
        say(f"Round done. Take {round(_focus['rest'] / 60)} minutes off.", "happy")


# ------------------------------------------------------------------ presence, nudges, follow-ups

def _greeting() -> str:
    h = datetime.now().hour
    hello = "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"
    bits = []
    try:
        now = datetime.now()
        left = calendar_store.between(now, now.replace(hour=23, minute=59))
        if left:
            first = left[0]
            bits.append(f"{len(left)} thing{'s' if len(left) > 1 else ''} on your calendar"
                        + ("" if first["all_day"] else f", next is {first['title']} at {first['start'][11:]}"))
    except Exception:
        pass
    from .tools.todo_tools import TODOS

    todo = sum(1 for t in TODOS.all() if not t["done"])
    if todo:
        bits.append(f"{todo} open to-do{'s' if todo > 1 else ''}")
    return f"{hello}, {config.USER_NAME}. " + ("You have " + " and ".join(bits) + "." if bits else "Nothing on the calendar today.")


def _presence_tick(now: float) -> None:
    global _active_since
    if not config.PRESENCE:
        return
    if idle_seconds() > 300:
        _active_since = now
        return
    today = datetime.now().strftime("%Y-%m-%d")
    from .buddy_hub import hub

    if (GREETED.all() or [{}])[-1].get("day") != today:
        if not (hub.connected() or popups.SESSIONS):
            return                      # still starting up: greet once there's someone to say it
        GREETED.save([{"id": "g", "day": today}])
        say(_greeting(), "happy")
    elif config.BREAK_AFTER_MIN and now - _active_since > config.BREAK_AFTER_MIN * 60:
        _active_since = now
        say(f"You've been at it for {config.BREAK_AFTER_MIN // 60 or 1}+ hours. Good moment for a short break?")


def _due_tick(now: float) -> None:
    for n in NUDGES.all():
        if now >= n["next"]:
            NUDGES.update(n["id"], next=now + n["every"] * 60)
            if idle_seconds() < 300:
                say(n["text"])
                return              # one at a time
    for f in FOLLOWUPS.all():
        if not f["done"] and not f.get("nudged") and f["at"] and now >= f["at"]:
            FOLLOWUPS.update(f["id"], nudged=True)
            say(f"You said you'd {f['text']}. Want to do it now?")
            return


def _meeting_tick(now: float) -> None:
    for m in MEETINGS.all():
        if now >= m["at"]:
            MEETINGS.remove(m["id"])
            if now - m["at"] < 1200:
                webbrowser.open(m["link"])
                say(f"Opening {m['title']} for you.")
            else:
                say(f"You missed {m['title']}. The PC was off.")


# ------------------------------------------------------------------ out-of-office replies

_ROBOT = re.compile(r"no-?reply|do-?not-?reply|mailer-daemon|postmaster|notification|newsletter|bounce|automated|support@|info@|news@", re.I)


def _mail_tick(now: float) -> None:
    global _last_mail
    away = (AWAY.all() or [None])[-1]
    if not away or now - _last_mail < 180:
        return
    _last_mail = now
    if now > away["until"]:
        AWAY.save([])
        say("Your out-of-office replies have ended.")
        return
    from .tools import gmail_tools as g

    for mail in (g._smtp_list if g._use_smtp() else g._oauth_list)("in:inbox is:unread category:primary newer_than:1d", 10):
        sender = parseaddr(mail.get("from", ""))[1].lower()
        if mail["id"] in away["seen"] or sender in away["replied"] or len(away["replied"]) >= 50:
            continue
        away["seen"].append(mail["id"])
        AWAY.save([away])               # saved first, so a crash can never send the same reply twice
        body = str((g._smtp_read if g._use_smtp() else g._oauth_read)(mail["id"]).get("body", ""))
        if sender and sender != config.GMAIL_ADDRESS.lower() and not _ROBOT.search(sender) and "unsubscribe" not in body.lower():
            away["replied"].append(sender)
            AWAY.save([away])
            g.gmail_reply(mail["id"], away["text"])


def _goal_tick(now: float) -> None:
    """Ask about a goal nobody touched for three days, in the afternoon, one a day."""
    from .tools.growth_tools import GOALS, next_step

    if idle_seconds() > 300 or datetime.now().hour < 14 or any(now - g["asked"] < 86400 and g["asked"] > g["ts"] + 60 for g in GOALS.all()):
        return
    for g in GOALS.all():
        if next_step(g) and now - g["asked"] > 3 * 86400:
            GOALS.update(g["id"], asked=now)
            say(f"About your goal '{g['text']}': the next step is '{next_step(g)}'. Shall we?")
            return


def _keep_tick(now: float) -> None:
    from . import versions

    versions.tick(now)


def _subs_tick(now: float) -> None:
    from .tools.everyday_tools import subs_tick

    from .tools.life_tools import birthday_tick

    if idle_seconds() < 300:
        subs_tick(now)
        birthday_tick(now)


def _files_tick(now: float) -> None:
    from .tools import meaning_tools

    meaning_tools.daily()


def _care_tick(now: float) -> None:
    from .tools import care_tools, school_tools

    care_tools.tick(now)
    if idle_seconds() < 300 and not quiet():
        school_tools.school_tick(now)


def tick() -> None:
    now = time.time()
    for job in (_focus_tick, _meeting_tick, _mail_tick, _files_tick, _keep_tick, _care_tick):
        try:
            job(now)
        except Exception:
            log.exception("proactive")
    if not quiet():
        for job in (_presence_tick, _due_tick, _goal_tick, _subs_tick):
            try:
                job(now)
            except Exception:
                log.exception("proactive")
