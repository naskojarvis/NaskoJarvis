"""Homework help, spending, habits, birthdays, free games, the game booster, backups and updates."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import psutil

from .. import __version__, camera, config, growth, guard, llm, popups
from ..store import JsonList
from .common import need_file, quiet
from .file_tools import _resolve
from .registry import tool

# ------------------------------------------------------------------ homework


@tool(category="growth", timeout=120)
async def homework_help(question: str = "", photo: str = "", look: str = "camera") -> dict:
    """Explain a homework task step by step so the user understands it. Look at it through the camera, on the screen, or in a photo.

    Args:
        question: The task, or what they don't understand.
        photo: A photo of the task, if there is one.
        look: Without a photo: camera, screen, or none when the question says it all.
    """
    import asyncio

    image = None
    if photo:
        image = need_file(photo).read_bytes()
    elif look == "screen":
        from .vision_tools import _grab

        image = (await asyncio.to_thread(_grab))[0]
    elif look == "camera" and not question:
        image = await camera.capture()
    raw = await asyncio.to_thread(llm.ask, "Help a student with this task, in the student's or task's language. " + (f"They say: {question}. " if question else "") +
                                  'Check your result twice. JSON: {"task": "what is asked", "idea": "the key idea in 1-2 simple sentences", "steps": ["one small step each"], "answer": "the result", "check_question": "a similar small question to see if they got it"}',
                                  image=image, json_mode=True, think="medium")
    d = json.loads(raw)
    popups.show("Homework", f"{d.get('task', '')}\n\n{d.get('idea', '')}\n\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(d.get("steps", []), 1)))
    return {**d, "how_to_help": "The steps are on screen, without the answer. Explain the idea and the first step, let them try, and give the answer only when they have tried or ask for it. Then ask the check question."}


# ------------------------------------------------------------------ spending
SPENT = JsonList("spending.json", keep=5000)


@tool(category="companion", timeout=60)
def spending(action: str = "list", amount: float = 0, what: str = "", category: str = "", photo: str = "", days: int = 30) -> dict:
    """Keep track of money spent. Reads receipts from a photo.

    Args:
        action: add, list or remove (the last one that matches).
        amount: add: how much.
        what: add: on what. remove: words from it.
        category: food, games, clothes, school, transport, home, fun or other.
        photo: add: a photo of the receipt instead.
        days: list: how far back.
    """
    if action == "add":
        currency, when = "EUR", date.today().isoformat()
        if photo:
            d = json.loads(llm.ask('Read this receipt. JSON: {"total": number, "currency": "EUR", "shop": "name", "date": "YYYY-MM-DD or empty", "category": "food|games|clothes|school|transport|home|fun|other"}', image=need_file(photo).read_bytes(), json_mode=True, model=config.VISION_MODEL))
            amount, what, category, currency = float(d.get("total") or 0), what or d.get("shop", ""), category or d.get("category", ""), str(d.get("currency") or "EUR").upper()[:3]
            when = d["date"] if re.fullmatch(r"20\d\d-\d\d-\d\d", str(d.get("date"))) else when
        if amount <= 0:
            return {"error": "I couldn't read an amount." if photo else "How much was it?"}
        SPENT.add({"amount": round(amount, 2), "currency": currency, "what": what or "something", "category": category.lower() or "other", "date": when})
        return {"result": f"Noted: {amount:.2f} {currency} for {what or 'something'}."}
    items = SPENT.all()
    if action == "remove":
        hit = next((s for s in reversed(items) if what.lower() in s["what"].lower()), None)
        if not hit:
            return {"error": "I don't have that."}
        SPENT.remove(hit["id"])
        return {"result": f"Removed {hit['what']}, {hit['amount']:.2f}."}
    since = (date.today() - timedelta(days=max(1, days))).isoformat()
    rows = [s for s in items if s["date"] >= since]
    by: dict[str, float] = {}
    for s in rows:
        by[f"{s['category']} ({s['currency']})"] = round(by.get(f"{s['category']} ({s['currency']})", 0) + s["amount"], 2)
    total: dict[str, float] = {}
    for s in rows:
        total[s["currency"]] = round(total.get(s["currency"], 0) + s["amount"], 2)
    return {"days": days, "total": total, "by_category": dict(sorted(by.items(), key=lambda x: -x[1])), "latest": [f"{s['date']} {s['what']}: {s['amount']:.2f} {s['currency']}" for s in rows[-10:]]}


# ------------------------------------------------------------------ habits and birthdays
HABITS, BIRTHDAYS = JsonList("habits.json", keep=60), JsonList("birthdays.json", keep=300)


def _streak(days: list[str]) -> int:
    d, n, have = date.today(), 0, set(days)
    if d.isoformat() not in have:
        d -= timedelta(days=1)
    while d.isoformat() in have:
        n, d = n + 1, d - timedelta(days=1)
    return n


@tool(category="growth")
def habits(action: str = "list", name: str = "") -> dict:
    """Daily habits with streaks: 'I want to read every day', 'I did my push-ups'.

    Args:
        action: add, done, list or remove.
        name: The habit.
    """
    items = HABITS.all()
    if action == "list":
        return {"habits": [f"{h['name']}: {_streak(h['days'])} days in a row" + ("" if date.today().isoformat() in h["days"] else ", not done today") for h in items] or ["none yet"]}
    if action == "add":
        if not name:
            return {"error": "Which habit?"}
        HABITS.add({"name": name, "days": []})
        return {"result": f"Added: {name}. Tell me when you did it."}
    hits = [h for h in items if name and name.lower() in h["name"].lower()] or (items if len(items) == 1 and not name else [])
    if len(hits) != 1:
        return {"error": "Which one? " + ", ".join(h["name"] for h in hits or items)}
    h, today = hits[0], date.today().isoformat()
    if action == "remove":
        HABITS.remove(h["id"])
        return {"result": f"Removed {h['name']}."}
    if today not in h["days"]:
        HABITS.update(h["id"], days=[*h["days"], today][-800:])
        growth.add(5, f"habit: {h['name']}")
    return {"result": f"Nice. {h['name']}: {_streak([*h['days'], today])} days in a row."}


def _next_birthday(day: str, today: date | None = None) -> date:
    today = today or date.today()
    m, d = (int(x) for x in day.split("-")[-2:])
    for y in range(today.year, today.year + 9):
        try:
            hit = date(y, m, d)
        except ValueError:                      # 29 February
            hit = date(y, 3, 1)
        if hit >= today:
            return hit
    raise ValueError("That's not a day.")


@tool(category="companion", timeout=60)
def birthdays(action: str = "list", name: str = "", day: str = "", likes: str = "") -> dict:
    """Remember birthdays. Nasko reminds the user a week before and on the day, and has gift ideas.

    Args:
        action: add, list, gifts (ideas) or remove.
        name: Whose.
        day: 'YYYY-MM-DD', or 'MM-DD' without the year.
        likes: What they like, for gift ideas.
    """
    items = BIRTHDAYS.all()
    if action == "add":
        if not name or not re.fullmatch(r"(\d{4}-)?\d{2}-\d{2}", day):
            return {"error": "I need the name and the day, like 05-24."}
        nxt = _next_birthday(day)
        for b in items:
            if b["name"].lower() == name.lower():
                BIRTHDAYS.remove(b["id"])
        BIRTHDAYS.add({"name": name, "day": day, "likes": likes, "told": ""})
        return {"result": f"I'll remember {name} on {nxt:%d %B}."}
    if action == "list":
        return {"birthdays": [f"{b['name']}: {_next_birthday(b['day']):%d %B}, in {(_next_birthday(b['day']) - date.today()).days} days" for b in sorted(items, key=lambda b: _next_birthday(b["day"]))] or ["none yet"]}
    hits = [b for b in items if name and name.lower() in b["name"].lower()]
    if len(hits) != 1:
        return {"error": "Whose? " + ", ".join(b["name"] for b in hits or items)}
    if action == "remove":
        BIRTHDAYS.remove(hits[0]["id"])
        return {"result": f"Forgot {hits[0]['name']}'s birthday."}
    return {"ideas": llm.ask(f"Five short, thoughtful gift ideas in different price ranges for {hits[0]['name']}, who likes: {likes or hits[0]['likes'] or 'unknown'}. One line each.")}


def birthday_tick(now: float) -> None:
    from .. import proactive

    for b in BIRTHDAYS.all():
        left = (_next_birthday(b["day"]) - date.today()).days
        key = f"{date.today().year}:{'now' if left == 0 else 'soon' if left <= 7 else ''}"
        if left <= 7 and b.get("told") != key:
            BIRTHDAYS.update(b["id"], told=key)
            proactive.say(f"It's {b['name']}'s birthday today!" if left == 0 else f"{b['name']}'s birthday is in {left} day{'s' if left > 1 else ''}. Want gift ideas?", "happy")
            return


# ------------------------------------------------------------------ gaming

@tool(category="gaming", timeout=60)
def free_games() -> dict:
    """PC games that are free to keep right now (Epic Games Store, Steam and others), and until when."""
    import requests

    out, errors = [], 0
    try:
        r = requests.get("https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions", params={"locale": "en-US"}, timeout=20).json()
        for g in r["data"]["Catalog"]["searchStore"]["elements"]:
            for group in (g.get("promotions") or {}).get("promotionalOffers") or []:
                for o in group["promotionalOffers"]:
                    if o["discountSetting"]["discountPercentage"] == 0:
                        out.append(f"{g['title']} (Epic, until {datetime.fromisoformat(o['endDate'].replace('Z', '+00:00')).astimezone():%d %b %H:%M})")
    except Exception:
        errors += 1
    try:
        for g in requests.get("https://www.gamerpower.com/api/giveaways", params={"platform": "pc", "type": "game"}, timeout=20).json()[:14]:
            if g.get("status") == "Active" and "epic" not in g.get("platforms", "").lower():
                out.append(f"{g['title']} ({g['platforms'].replace('PC, ', '')}" + (f", until {g['end_date'][:10]}" if g.get("end_date", "N/A") != "N/A" else "") + ")")
    except Exception:
        errors += 1
    if errors == 2:
        return {"error": "Neither game service is answering right now."}
    return {"free_now": list(dict.fromkeys(out)) or ["nothing new right now"]}


BOOST = JsonList("boost.json", keep=1)
_KEEP = re.compile(r"^(system|registry|smss|csrss|wininit|winlogon|services|lsass|svchost|explorer|dwm|sihost|taskhostw|runtimebroker|searchhost|startmenuexperiencehost|shellexperiencehost|ctfmon|conhost|fontdrvhost|spoolsv|"
                   r"msmpeng|nissrv|securityhealth.*|memcompression|vmmem.*|audiodg|rtk.*|nvcontainer|nvidia.*|amd.*|atieclxx|igfx.*|acer.*|python.*|claude|discord|cmd|powershell|windowsterminal|openconsole|applicationframehost|systemsettings|"
                   r"textinputhost|widgets|lockapp|msedgewebview2|ffmpeg|obs64|voicemod.*|medal.*)$", re.I)
_GAMES = re.compile(r"^(javaw?|minecraft.*|robloxplayer.*|robloxstudio.*|fortnite.*|gta.*|cs2?|csgo|hl2?|valorant.*|steam.*|epicgames.*|rockstar.*|playgtav|bloxstrap|leagueclient.*|unity.*|unreal.*|.*-win64-shipping)$", re.I)


def _heavy() -> list[dict]:
    """Programs that aren't needed for a game, biggest first."""
    windows = set()
    if config.IS_WINDOWS:
        import ctypes
        from ctypes import wintypes

        for w in guard.visible_windows():
            pid = wintypes.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(w[0]), ctypes.byref(pid))  # type: ignore[attr-defined]
            windows.add(pid.value)
    apps: dict[str, dict] = {}
    for p in psutil.process_iter(["pid", "name", "exe", "memory_info", "cmdline"]):
        name, exe = re.sub(r"\.exe$", "", p.info["name"] or "", flags=re.I), p.info["exe"] or ""
        if not exe or _KEEP.match(name) or _GAMES.match(name) or "\\windows\\" in exe.lower() or not p.info["memory_info"]:
            continue
        a = apps.setdefault(name, {"name": name, "exe": exe, "mb": 0, "ours": False, "window": False})
        a["mb"] += p.info["memory_info"].rss / 1e6
        a["ours"] |= any("browser-profile" in str(c) for c in p.info["cmdline"] or [])
        a["window"] |= p.info["pid"] in windows
    return sorted((a for a in apps.values() if a["mb"] > 200 and a["window"] and not a["ours"]), key=lambda a: -a["mb"])[:8]


def _pick(names: str) -> list[dict]:
    heavy = _heavy()
    keep = [k.strip().lower() for k in names.split(",") if k.strip()]
    return [a for a in heavy if not any(k in a["name"].lower() for k in keep)]


def _ask_boost(a: dict) -> str | None:
    if a.get("action", "on") != "on":
        return None
    apps = _pick(a.get("keep", ""))
    if not apps:
        return None
    return "Close these programs to free memory for your game?\n" + "\n".join(f"{x['name']}: {x['mb']:.0f} MB" for x in apps) + "\n\nSave your work in them first. I close them normally and can open them again afterwards."


@tool(confirm=_ask_boost, category="gaming", timeout=90)
def game_boost(action: str = "on", keep: str = "") -> dict:
    """Make room for a game: closes heavy programs that aren't needed (never the game, Discord or Windows) and opens them again afterwards.

    Args:
        action: on, off (reopen what was closed) or look (only show what could be closed).
        keep: Programs to leave open, separated by commas, e.g. 'spotify, chrome'.
    """
    if action == "look":
        return {"could_close": [f"{a['name']}: {a['mb']:.0f} MB" for a in _heavy()] or ["nothing heavy is running"], "memory": f"{psutil.virtual_memory().percent:.0f}% used"}
    if action == "off":
        old = (BOOST.all() or [{}])[-1].get("closed", [])
        back = []
        for a in old:
            if Path(a["exe"]).is_file():
                try:
                    subprocess.Popen([a["exe"]], cwd=str(Path(a["exe"]).parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    back.append(a["name"])
                except OSError:
                    continue
        BOOST.save([])
        return {"result": f"Opened again: {', '.join(back)}." if back else "There was nothing to open again."}
    apps, before = _pick(keep), psutil.virtual_memory()
    if not apps:
        return {"result": f"Nothing heavy to close. Memory is {before.percent:.0f}% used, mostly by the game and Windows."}
    if not config.IS_WINDOWS:
        return {"error": "The booster works on Windows only."}
    for a in apps:
        quiet(["taskkill", "/IM", Path(a["exe"]).name], 15)         # without /F: the program may ask to save first
    time.sleep(5)
    alive = {re.sub(r"\.exe$", "", p.info["name"] or "", flags=re.I) for p in psutil.process_iter(["name"])}
    closed = [a for a in apps if a["name"] not in alive]
    BOOST.save([{"id": "b", "closed": [{"name": a["name"], "exe": a["exe"]} for a in closed]}])
    after = psutil.virtual_memory()
    return {"verified": bool(closed), "closed": [a["name"] for a in closed], "still_open": [a["name"] for a in apps if a["name"] in alive], "memory": f"{before.percent:.0f}% -> {after.percent:.0f}% used", "note": "game_boost off opens them again."}


# ------------------------------------------------------------------ backup and updates
_LEAVE = {"browser-profile", "agent-browser", "versions", "certs", "undo", "trash", "uploads", "code_backups"}


def _ask_backup(a: dict) -> str | None:
    return f"Put back Nasko's memory from this backup?\n{need_file(a.get('path', ''), {'.zip'})}\nWhat he knows now is saved in a new backup first." if a.get("action") == "restore" else None


def _backup() -> Path:
    d = _resolve("documents") / "Nasko Backups"
    d.mkdir(parents=True, exist_ok=True)
    from .phone_tools import free_path

    dest = free_path(d, f"nasko-memory-{time.strftime('%Y-%m-%d_%H-%M-%S')}.zip")        # never over an older backup
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in config.DATA_DIR.rglob("*"):
            rel = p.relative_to(config.DATA_DIR)
            if p.is_file() and rel.parts[0] not in _LEAVE and p.suffix in (".json", ".jsonl", ".db", ".py", ".txt") and "google" not in p.name and "remote" not in p.name and p.name != "boost.json":
                z.write(p, str(rel))
    return dest


@tool(confirm=_ask_backup, category="app", timeout=180)
def backup_nasko(action: str = "create", path: str = "") -> dict:
    """Save everything Nasko knows (memory, chats, to-dos, notes, goals, own tools, settings) into one file, or put it back, e.g. on a new PC. Keys and passwords are not included.

    Args:
        action: create or restore.
        path: restore: the backup file.
    """
    if action != "restore":
        dest = _backup()
        return {"verified": zipfile.ZipFile(dest).testzip() is None, "saved": str(dest), "note": "Without the .env file: keep your keys somewhere safe yourself."}
    src, before = need_file(path, {".zip"}), _backup()
    with zipfile.ZipFile(src) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        if not names or any(n.startswith(("/", "\\")) or ".." in Path(n).parts or ":" in n or Path(n).suffix not in (".json", ".jsonl", ".db", ".py", ".txt") for n in names):
            return {"error": "That isn't one of my backups."}
        z.extractall(config.DATA_DIR)
    return {"result": f"{len(names)} files are back. Restart me so I notice. The state from before is in {before.name}."}


def _zips() -> list[tuple[tuple[int, ...], Path]]:
    out = []
    for folder in {_resolve("downloads"), config.ROOT.parent, _resolve("desktop")}:
        for z in folder.glob("NaskoJarvis*.zip") if folder.is_dir() else ():
            try:
                with zipfile.ZipFile(z) as f:
                    m = re.search(r'__version__ = "([\d.]+)"', f.read("NaskoJarvis/nasko/__init__.py").decode())
                out.append((tuple(int(x) for x in m[1].split(".")), z))      # type: ignore[index]
            except (OSError, KeyError, TypeError, zipfile.BadZipFile):
                continue
    return sorted(out, reverse=True)


def _version(text: str = __version__) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def _ask_update(a: dict) -> str | None:
    act = a.get("action", "check")
    if act == "install":
        new = [z for z in _zips() if z[0] > _version()]
        return f"Update me from {__version__} to {'.'.join(map(str, new[0][0]))}?\n{new[0][1]}\nYour settings and my memory stay. I restart by myself." if new else None
    if act == "undo":
        last = next(iter(sorted((config.DATA_DIR / "code_backups").glob("*.zip"), reverse=True)), None)
        return f"Go back to the version from before?\n{last.name}" if last else None
    return None


def _replace_code(z: Path) -> None:
    """Unpack a version over the current one, but never the user's settings, data or libraries."""
    with zipfile.ZipFile(z) as f:
        for n in f.namelist():
            rel = Path(n).parts[1:]
            if n.endswith("/") or not n.startswith("NaskoJarvis/") or not rel or ".." in rel or ":" in n or rel[0] in ("data", ".venv", ".env"):
                continue
            dest = config.ROOT.joinpath(*rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(f.read(n))


def _restart() -> None:
    """A new process takes over: main.py asks the old one to quit."""
    bat = config.ROOT / "start.bat"
    if config.IS_WINDOWS and bat.exists():
        subprocess.Popen(["cmd", "/c", "start", "NaskoJarvis", "/min", str(bat)], cwd=str(config.ROOT))
    else:
        subprocess.Popen([sys.executable, str(config.ROOT / "main.py")], cwd=str(config.ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@tool(confirm=_ask_update, category="app", timeout=180)
def update_nasko(action: str = "check") -> dict:
    """Update Nasko himself from a newer NaskoJarvis zip in Downloads or on the Desktop, in the same folder, keeping settings and memory. Or go back to the version before.

    Args:
        action: check, install or undo.
    """
    new = [z for z in _zips() if z[0] > _version()]
    if action == "check":
        return {"version": __version__, "newer": f"{'.'.join(map(str, new[0][0]))} in {new[0][1]}" if new else "none found in Downloads, on the Desktop or next to my folder"}
    store = config.DATA_DIR / "code_backups"
    if action == "undo":
        last = next(iter(sorted(store.glob("*.zip"), reverse=True)), None)
        if not last:
            return {"error": "I have no older version saved."}
        _replace_code(last)
        last.unlink()
        _restart()
        return {"result": "The older version is back. I'm restarting."}
    if not new:
        return {"result": "I'm already the newest version I can find."}
    store.mkdir(exist_ok=True)
    dest = store / f"{time.strftime('%Y%m%d_%H%M%S')}_{__version__}.zip"
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in config.ROOT.rglob("*"):
            rel = p.relative_to(config.ROOT)
            if p.is_file() and rel.parts[0] not in ("data", ".venv", ".git") and not p.name.startswith(".env.b") and p.name != ".env" and "__pycache__" not in rel.parts and p.suffix != ".zip":
                z.write(p, "NaskoJarvis/" + rel.as_posix())
    _replace_code(new[0][1])
    _restart()
    return {"result": f"Updated to {'.'.join(map(str, new[0][0]))}. I'm restarting, back in a moment."}


