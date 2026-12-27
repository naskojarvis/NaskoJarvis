"""The data behind Jarvis's own apps. Everything here is a direct click by the user, and sits behind the same
origin and PIN checks as the rest of the server."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

import psutil
from fastapi import APIRouter, Body

from . import automation, calendar_store as cal, config, growth, guard, memory, popups
from .events import bus
from .secrets_guard import is_secret_path
from .tools import REGISTRY, is_available
from .tools import (comms_tools, gamer_tools, school_tools, device_tools, file_tools, gmail_tools, meeting_tools, pc_tools, reminder_tools,
                    system_tools, todo_tools, util_tools, web_tools)

router = APIRouter(prefix="/api")


def _changed(what: str) -> None:
    bus.emit("data_changed", what=what)


# ---------------------------------------------------------------- popups

@router.get("/popup/{pid}")
def popup_get(pid: str):
    return popups.get(pid) or {"error": "That popup is gone."}


@router.post("/popup/{pid}")
def popup_answer(pid: str, body: dict = Body(...)):
    return {"ok": popups.answer(pid, str(body.get("choice", "")))}


# ---------------------------------------------------------------- calendar

@router.get("/apps/calendar")
def calendar_list(start: str, end: str):
    return {"backend": cal.backend(), "events": cal.between(cal.parse(start), cal.parse(end))}


@router.post("/apps/calendar")
def calendar_new(body: dict = Body(...)):
    if not str(body.get("title", "")).strip():
        raise ValueError("Give the event a title.")
    e = cal.add(body["title"].strip(), body["start"], int(body.get("minutes") or 60), body.get("location", ""))
    _changed("calendar")
    return e


@router.patch("/apps/calendar/{event_id}")
def calendar_edit(event_id: str, body: dict = Body(...)):
    e = cal.update(event_id, body.get("title", ""), body.get("start", ""), int(body.get("minutes") or 0), body.get("location"))
    _changed("calendar")
    return e


@router.delete("/apps/calendar/{event_id}")
def calendar_remove(event_id: str):
    ok = cal.delete(event_id)
    _changed("calendar")
    return {"ok": ok}


# ---------------------------------------------------------------- to-do and notes

@router.get("/apps/todos")
def todos():
    return {"todos": todo_tools.TODOS.all()}


@router.post("/apps/todos")
def todo_new(body: dict = Body(...)):
    if str(body.get("text", "")).strip():
        todo_tools.add_todo(body["text"], body.get("due", ""))
    return {"ok": True}


@router.patch("/apps/todos/{item}")
def todo_edit(item: str, body: dict = Body(...)):
    changes = {k: body[k] for k in ("text", "due", "done") if k in body}
    old = todo_tools.TODOS.get(item)
    if changes.get("done") and old and not old["done"]:
        todo_tools.finish(old)
    todo_tools.TODOS.update(item, **changes)
    _changed("todos")
    return {"ok": True}


@router.delete("/apps/todos/{item}")
def todo_remove(item: str):
    todo_tools.TODOS.remove(item)
    _changed("todos")
    return {"ok": True}


@router.get("/apps/notes")
def notes():
    return {"notes": [{"id": repr(n["ts"]), "text": n["text"], "ts": n["ts"]} for n in reversed(memory.get_notes(500))]}


@router.post("/apps/notes")
def note_new(body: dict = Body(...)):
    if str(body.get("text", "")).strip():
        memory.add_note(body["text"])
    _changed("notes")
    return {"ok": True}


@router.patch("/apps/notes/{item}")
def note_edit(item: str, body: dict = Body(...)):
    ok = memory.edit_note(float(item), str(body.get("text", "")))
    _changed("notes")
    return {"ok": ok}


@router.delete("/apps/notes/{item}")
def note_remove(item: str):
    ok = memory.remove_note(float(item))
    _changed("notes")
    return {"ok": ok}


# ---------------------------------------------------------------- school and chess

@router.get("/apps/school")
def school():
    return {"table": school_tools.TABLE.all(), "work": sorted(school_tools.WORK.all(), key=lambda w: w["due"]), "tests": school_tools.TESTS.all()[-8:]}


@router.post("/apps/school")
def school_new(body: dict = Body(...)):
    if body.get("lesson"):
        r = school_tools.school_planner("lesson", subject=str(body.get("subject", ""))[:60], day=str(body.get("day", "")), start=str(body.get("start", "")))
    else:
        r = school_tools.school_planner("add", subject=str(body.get("subject", ""))[:60], what=str(body.get("what", ""))[:200], due=str(body.get("due", "")), kind=str(body.get("kind", "homework")))
    if r.get("error"):
        raise ValueError(r["error"])
    return {"ok": True}


@router.patch("/apps/school/{item}")
def school_edit(item: str, body: dict = Body(...)):
    old = school_tools.WORK.get(item)
    school_tools.WORK.update(item, done=bool(body.get("done")))
    if body.get("done") and old and not old["done"]:
        growth.add(8, f"school: {old['subject']}")
    return {"ok": True}


@router.delete("/apps/school/{item}")
def school_remove(item: str):
    return {"ok": school_tools.WORK.remove(item) or school_tools.TABLE.remove(item)}


@router.get("/apps/chess")
def chess_board():
    return gamer_tools.chess_state()


@router.post("/apps/chess")
def chess_play(body: dict = Body(...)):
    if body.get("new"):
        import chess

        gamer_tools._game.update(board=chess.Board(), level=max(1, min(3, int(body.get("level") or 2))), last="")
        return gamer_tools.chess_state()
    if body.get("undo"):
        b = gamer_tools._game["board"]
        if b is not None and len(b.move_stack) >= 2:
            b.pop()
            b.pop()
            gamer_tools._game["last"] = ""
        return gamer_tools.chess_state()
    return gamer_tools.chess_move(str(body.get("move", ""))[:6])


# ---------------------------------------------------------------- automations

@router.get("/apps/automations")
def automations():
    with reminder_tools._LOCK:
        reminders = sorted(reminder_tools._load(), key=lambda r: r["at"])
    with util_tools._TLOCK:
        timers = [{"id": k, "label": v["label"], "ends_at": v["ends_at"]} for k, v in util_tools._TIMERS.items()]
    watches = [{k: w.get(k) for k in ("id", "kind", "target", "value", "checked")} for w in automation.WATCHES.all()]
    return {"schedules": automation.SCHEDULES.all(), "watches": watches, "reminders": reminders, "timers": timers,
            "watch_kinds": list(automation.WATCH_KINDS)}


@router.post("/apps/automations/{kind}")
def automation_new(kind: str, body: dict = Body(...)):
    if kind == "schedule":
        if not str(body.get("goal", "")).strip():
            raise ValueError("Say what Nasko should do.")
        automation.add_schedule(body["goal"], body.get("when", ""), body.get("repeat", "once"))
    elif kind == "watch":
        if not str(body.get("target", "")).strip():
            raise ValueError("Say what to watch.")
        automation.add_watch(body.get("watch", ""), body["target"], body.get("value", ""))
    elif kind == "reminder":
        message = reminder_tools.remind_at(body.get("when", "").replace("T", " "), body.get("text", "Reminder"))
        if not message.startswith("I'll remind"):
            raise ValueError(message)
    elif kind == "timer":
        util_tools.set_timer(int(float(body.get("minutes") or 0) * 60), body.get("label") or "Timer")
    else:
        raise ValueError("Unknown kind.")
    _changed("automations")
    return {"ok": True}


@router.delete("/apps/automations/{kind}/{item}")
def automation_remove(kind: str, item: str):
    if kind == "schedule":
        automation.SCHEDULES.remove(item)
    elif kind == "watch":
        automation.WATCHES.remove(item)
    elif kind == "reminder":
        reminder_tools.cancel_reminder(item)
    elif kind == "timer":
        with util_tools._TLOCK:
            t = util_tools._TIMERS.pop(item, None)
        if t:
            t["handle"].cancel()
        util_tools._publish_timers()
    _changed("automations")
    return {"ok": True}


# ---------------------------------------------------------------- files

@router.get("/apps/files")
def files(path: str = "~", q: str = ""):
    p = file_tools._resolve(path or "~")
    if not p.is_dir():
        raise ValueError(f"'{p}' is not a folder.")
    if q:
        found = [Path(m) for m in file_tools.search_files(q, str(p), 60)["matches"]]
    else:
        found = [c for c in p.iterdir() if not c.name.startswith(".")]
    rows = []
    for c in found:
        try:
            st, folder = c.stat(), c.is_dir()
        except OSError:
            continue
        rows.append({"name": c.name, "path": str(c), "dir": folder, "size": "" if folder else file_tools._fmt_size(st.st_size),
                     "modified": st.st_mtime, "runnable": not folder and guard.is_runnable(c)})
    rows.sort(key=lambda r: (not r["dir"], r["name"].lower()))
    return {"path": str(p), "parent": str(p.parent), "home": str(Path.home()), "items": rows[:500]}


@router.post("/apps/files/open")
def files_open(body: dict = Body(...)):
    p = file_tools._resolve(body["path"])
    if guard.is_runnable(p) and body.get("sure") is not True:
        raise PermissionError("That file runs code. Confirm before opening it.")
    return {"message": file_tools.open_path(str(p))}


@router.post("/apps/files/delete")
def files_delete(body: dict = Body(...)):
    p = file_tools._resolve(body["path"])
    if is_secret_path(p) or p == config.ROOT or p in config.ROOT.parents:
        raise PermissionError("I won't delete that.")
    message = file_tools.delete_path(str(p))
    _changed("files")
    return {"message": message}


# ---------------------------------------------------------------- mail

def _need_mail() -> None:
    if not is_available(REGISTRY["gmail_unread"]):
        raise RuntimeError("Gmail isn't set up yet. Add GMAIL_ADDRESS and GMAIL_APP_PASSWORD to .env (see README).")


@router.get("/apps/mail")
def mail(q: str = ""):
    _need_mail()
    return {"emails": gmail_tools.gmail_search(q or "in:inbox", 10)["emails"]}


@router.get("/apps/mail/{message_id}")
def mail_read(message_id: str):
    _need_mail()
    if not message_id.isalnum():
        raise ValueError("Bad message id.")
    return gmail_tools.gmail_read(message_id)


@router.post("/apps/mail/save")
def mail_save(body: dict = Body(...)):
    _need_mail()
    from .tools import phone_tools

    return {"message": phone_tools.gmail_save_attachment(str(body["id"]))}


@router.post("/apps/mail/send")
def mail_send(body: dict = Body(...)):
    _need_mail()
    return {"message": gmail_tools.gmail_send(body.get("to", ""), body.get("subject", ""), body.get("body", ""))}


# ---------------------------------------------------------------- clipboard, system, launcher

@router.get("/apps/clipboard")
def clipboard():
    return {"enabled": config.CLIPBOARD_HISTORY, "items": list(device_tools.CLIPS)}


@router.post("/apps/clipboard")
def clipboard_copy(body: dict = Body(...)):
    import pyperclip

    pyperclip.copy(str(body.get("text", "")))
    return {"ok": True}


@router.delete("/apps/clipboard")
def clipboard_clear():
    device_tools.CLIPS.clear()
    return {"ok": True}


@router.get("/apps/system")
def system():
    rows: dict[str, dict] = {}
    for p in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            name, rss = p.info["name"] or "?", p.info["memory_info"].rss
        except (psutil.Error, AttributeError):
            continue
        r = rows.setdefault(name, {"name": name, "mb": 0, "count": 0})
        r["mb"] += rss / 1_048_576
        r["count"] += 1
    top = sorted(rows.values(), key=lambda r: -r["mb"])[:25]
    try:
        volume = system_tools._get_volume()
    except Exception:
        volume = None
    return {"info": system_tools.system_info(), "volume": volume, "processes": [{**r, "mb": round(r["mb"])} for r in top]}


@router.post("/apps/system/volume")
def system_volume(body: dict = Body(...)):
    system_tools._set_volume(int(body.get("level", 50)))
    return {"ok": True}


@router.post("/apps/system/kill")
def system_kill(body: dict = Body(...)):
    name = str(body.get("name", ""))
    if not name or name.isdigit():
        raise ValueError("Which process?")
    return {"message": pc_tools.kill_process(name)}


def installed() -> dict[str, str]:
    """name -> what to launch"""
    found: dict[str, str] = {}
    if config.IS_WINDOWS:
        for link in system_tools._start_menu_shortcuts():
            if "uninstall" not in link.stem.lower():
                found.setdefault(link.stem, str(link))
    elif config.IS_MAC:
        for app in Path("/Applications").glob("*.app"):
            found[app.stem] = str(app)
    else:
        for folder in (Path("/usr/share/applications"), Path.home() / ".local/share/applications"):
            for entry in folder.glob("*.desktop"):
                text = entry.read_text(encoding="utf-8", errors="ignore")
                name = next((ln[5:] for ln in text.splitlines() if ln.startswith("Name=")), entry.stem)
                if "NoDisplay=true" not in text:
                    found[name] = entry.stem
    return found


@router.get("/apps/launcher")
def launcher():
    return {"apps": sorted(installed(), key=str.lower)}


@router.post("/apps/launcher")
def launch(body: dict = Body(...)):
    target = installed().get(str(body.get("name", "")))
    if not target:
        raise LookupError("I can't find that app.")
    if config.IS_WINDOWS:
        os.startfile(target)  # type: ignore[attr-defined]
    elif config.IS_MAC:
        subprocess.Popen(["open", target])
    elif shutil.which("gtk-launch"):
        subprocess.Popen(["gtk-launch", target])
    else:
        raise RuntimeError("I can't launch apps on this system.")
    return {"ok": True}


# ---------------------------------------------------------------- calculator, weather, contacts, recorder

@router.post("/apps/calculator")
def calculator(body: dict = Body(...)):
    return {"result": util_tools.calculate(str(body.get("expression", ""))[:200])}


@router.get("/apps/weather")
def weather(city: str = ""):
    if not (city.strip() or config.DEFAULT_CITY):
        return {"need_city": True}
    return web_tools.get_weather(city)


@router.get("/apps/contacts")
def contacts():
    return {"contacts": comms_tools._contacts()}


@router.post("/apps/contacts")
def contact_save(body: dict = Body(...)):
    message = comms_tools.save_contact(body.get("name", ""), body.get("phone", ""))
    if not message.startswith("Saved"):
        raise ValueError(message)
    return {"message": message}


@router.get("/apps/recorder")
def recorder():
    saved = sorted(meeting_tools.FOLDER.glob("*.*"), reverse=True)[:40] if meeting_tools.FOLDER.exists() else []
    return {**meeting_tools.status(), "files": [{"name": f.name, "path": str(f)} for f in saved]}


@router.post("/apps/recorder")
def recorder_control(body: dict = Body(...)):
    return {"message": meeting_tools.start() if body.get("action") == "start" else meeting_tools.stop()}
