"""Nasko tests himself: every tool for real, in a scratch folder, once a week while nobody is at the PC, or when asked."""
from __future__ import annotations

import logging
import re
import subprocess
import sys
import threading
import time

from . import config, proactive
from .events import bus
from .store import JsonList

log = logging.getLogger("nasko.health")
RESULTS = JsonList("health.json", keep=20)
_run: dict = {"proc": None, "began": 0.0, "quick": False}


def running() -> bool:
    return bool(_run["proc"] and _run["proc"].poll() is None)


def last() -> dict | None:
    return (RESULTS.all() or [None])[-1]


def read(text: str) -> dict:
    """What the report file says."""
    rows = [ln for ln in text.splitlines() if re.match(r"(?:OK|LOOK|FAIL|SKIP) ", ln)]
    bad = [re.sub(r"\s+", " ", ln)[:260] for ln in rows if ln.startswith(("FAIL", "LOOK"))]
    return {"worked": sum(ln.startswith("OK") for ln in rows), "bad": bad, "skipped": sum(ln.startswith("SKIP") for ln in rows), "finished": bool(re.search(r"\d+ worked, \d+ failed", text))}


def progress() -> str:
    f = config.ROOT / "data" / "toolcheck.txt"
    if not running() or not f.exists() or f.stat().st_mtime < _run["began"]:
        return ""
    r = read(f.read_text(encoding="utf-8", errors="replace"))
    return f"{r['worked'] + len(r['bad'])} tools tried"


def start(why: str = "asked") -> bool:
    if running():
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    _run.update(began=time.time(), proc=subprocess.Popen([sys.executable, "-m", "nasko.toolcheck"], cwd=str(config.ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags))
    threading.Thread(target=_wait, args=(why,), daemon=True).start()
    return True


def stop() -> bool:
    if not running():
        return False
    import psutil

    try:
        me = psutil.Process(_run["proc"].pid)
        for p in [*me.children(recursive=True), me]:
            p.terminate()
    except psutil.Error:
        pass
    return True


def _wait(why: str) -> None:
    proc = _run["proc"]
    while proc.poll() is None:
        time.sleep(2)
        if why == "weekly" and (proactive.idle_seconds() < 5 or time.time() - _run["began"] > 5400):       # the user is back: they need the PC now
            stop()
            break
    f = config.ROOT / "data" / "toolcheck.txt"
    if not f.exists() or f.stat().st_mtime < _run["began"]:
        return
    r = read(f.read_text(encoding="utf-8", errors="replace"))
    if not r["worked"]:
        return
    old = {b.split(":")[0].split()[-1] for b in (last() or {}).get("bad", [])}
    RESULTS.add({"ts": time.time(), "minutes": round((time.time() - _run["began"]) / 60, 1), "why": why, **r})
    new = [b.split(":")[0].split()[-1] for b in r["bad"] if b.split(":")[0].split()[-1] not in old]
    bus.emit("data_changed")
    if why != "weekly" or new:
        proactive.say(f"I tested myself: {r['worked']} tools work" + (f", {len(r['bad'])} have a problem: {', '.join(b.split(':')[0].split()[-1].replace('_', ' ') for b in r['bad'][:4])}. The details are in my room." if r["bad"] else " and none is broken.") + ("" if r["finished"] else " I didn't get through all of them."))


def boot() -> None:
    threading.Thread(target=_weekly, daemon=True).start()


def _weekly() -> None:
    import psutil

    from . import guard, light, pilot, popups

    while True:
        time.sleep(300)
        try:
            bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
            done = (last() or {}).get("ts", 0)
            if (config.WEEKLY_TEST and time.time() - done > 7 * 86400 and proactive.idle_seconds() > 1500 and not guard.fullscreen_app() and not light.on() and not pilot.playing() and (bat is None or bat.power_plugged)
                    and not any(getattr(s, "bridge", None) for s in popups.SESSIONS) and not running()):
                start("weekly")
                time.sleep(3600)
        except Exception as exc:
            log.warning("weekly test: %s", exc)
