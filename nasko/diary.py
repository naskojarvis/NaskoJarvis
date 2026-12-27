"""The screen diary: which program was in front and for how long. Only names and times, written on this PC, kept for 30 days."""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config

_LOCK = threading.Lock()
_now: dict = {}                 # the entry that is still growing
KEEP_DAYS = 30


def _file(day: str) -> Path:
    d = config.DATA_DIR / "diary"
    d.mkdir(exist_ok=True)
    return d / f"{day}.jsonl"


def _write(e: dict) -> None:
    if e and e["to"] - e["from"] >= 5:
        with _file(datetime.fromtimestamp(e["from"]).strftime("%Y-%m-%d")).open("a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def note(app: str, title: str, now: float | None = None) -> None:
    """Call every few seconds while someone is at the PC."""
    now = now or time.time()
    title = re.sub(r"^[●•*(\d) ]+", "", title)[:110]
    with _LOCK:
        if _now and _now["app"] == app and _now["title"] == title and now - _now["to"] < 60:
            _now["to"] = now
            return
        _write(dict(_now))
        _now.clear()
        _now.update({"app": app, "title": title, "from": now, "to": now})


def pause() -> None:
    with _LOCK:
        _write(dict(_now))
        _now.clear()


def remark(text: str) -> None:
    """What he understood from a glance, e.g. 'fixing a Python error in VS Code'."""
    now = time.time()
    with _LOCK, _file(time.strftime("%Y-%m-%d")).open("a", encoding="utf-8") as f:
        f.write(json.dumps({"saw": text[:200], "from": now, "to": now}, ensure_ascii=False) + "\n")


def day(which: str = "today") -> tuple[str, list[dict]]:
    d = {"today": date.today(), "": date.today(), "yesterday": date.today() - timedelta(days=1)}.get(which.lower().strip()) or date.fromisoformat(which)
    f, out = _file(d.isoformat()), []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    with _LOCK:
        if _now and d == date.today():
            out.append(dict(_now))
    return d.isoformat(), sorted(out, key=lambda e: e["from"])


def totals(entries: list[dict]) -> dict[str, float]:
    t: dict[str, float] = {}
    for e in entries:
        if e.get("app"):
            t[e["app"]] = t.get(e["app"], 0) + e["to"] - e["from"]
    return dict(sorted(t.items(), key=lambda x: -x[1]))


def clean() -> None:
    old = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    for f in (config.DATA_DIR / "diary").glob("*.jsonl"):
        if f.stem < old:
            f.unlink(missing_ok=True)


def forget() -> int:
    n = 0
    with _LOCK:
        _now.clear()
        for f in (config.DATA_DIR / "diary").glob("*.jsonl"):
            f.unlink(missing_ok=True)
            n += 1
    return n
