"""Remembers what went wrong in Nasko's tools, so he can explain and repair it."""
from __future__ import annotations

import re
import time
import traceback

from .store import JsonList

LOG = JsonList("problems.json", keep=100)
_SECRET = re.compile(r"pass|token|key|secret|pin", re.I)
_EXPECTED = (ValueError, PermissionError, FileNotFoundError, NotADirectoryError)      # messages meant for the user, not faults


def record(tool: str, args: dict, exc: BaseException) -> None:
    try:
        frames = traceback.extract_tb(exc.__traceback__)
        where = [f"{f.filename.replace(chr(92), '/').split('/')[-1]}:{f.lineno} {f.line}" for f in frames][-6:]
        ours = [w for w in where if "_tools.py" in w or "forge" in w]
        if isinstance(exc, _EXPECTED) and (not frames or frames[-1].line and frames[-1].line.strip().startswith("raise")):
            return
        LOG.add({"tool": tool, "args": {k: "(hidden)" if _SECRET.search(k) else str(v)[:120] for k, v in args.items()}, "error": f"{type(exc).__name__}: {exc}"[:400],
                 "where": ours or where, "ts": time.time()})
    except Exception:
        pass
