"""Counts what Nasko asks Gemini each day, and remembers when a limit was hit. Google doesn't tell programs how much of a free limit is left."""
from __future__ import annotations

import json
import threading
import time

from . import config

_LOCK = threading.Lock()
_mem: dict = {"path": None, "days": {}, "saved": 0.0}


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _load() -> dict:
    path = config.DATA_DIR / "usage.json"
    if _mem["path"] != path:
        try:
            days = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            days = {}
        _mem.update(path=path, days=days if isinstance(days, dict) else {}, saved=0.0)
    return _mem["days"]


def _save(force: bool = False) -> None:
    if force or time.time() - _mem["saved"] > 5:
        _mem["saved"] = time.time()
        try:
            _mem["path"].write_text(json.dumps(dict(sorted(_mem["days"].items())[-60:])), encoding="utf-8")
        except OSError:
            pass


def add(model: str, meta=None, calls: int = 1) -> None:
    """meta: the usage_metadata of a Gemini answer."""
    def n(*names: str) -> int:
        return next((int(v) for x in names if (v := getattr(meta, x, None))), 0)

    with _LOCK:
        row = _load().setdefault(_today(), {}).setdefault(model, {"calls": 0, "in": 0, "out": 0, "limit": 0})
        row["calls"] += calls
        row["in"] += n("prompt_token_count")
        row["out"] += n("candidates_token_count", "response_token_count") + n("thoughts_token_count")
        _save()


def limit_hit(model: str) -> None:
    with _LOCK:
        row = _load().setdefault(_today(), {}).setdefault(model, {"calls": 0, "in": 0, "out": 0, "limit": 0})
        row["limit"] += 1
        row["limit_at"] = time.time()
        _save(True)


def today() -> dict:
    with _LOCK:
        if _mem["path"]:
            _save()
        return json.loads(json.dumps(_load().get(_today(), {})))


def history(days: int = 7) -> dict:
    with _LOCK:
        return {d: sum(m["calls"] for m in v.values()) for d, v in sorted(_load().items())[-days:]}
