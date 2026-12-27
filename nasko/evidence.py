"""Keeps the background worker honest: before he reports, he is shown what really failed and which pages don't work."""
from __future__ import annotations

from pathlib import Path

from . import webtest


class Ledger:
    def __init__(self) -> None:
        self.failed: dict[str, str] = {}            # tool -> last error, removed when it works later
        self.pages: dict[str, float] = {}           # html files he touched
        self.checked: dict[str, float] = {}         # pages a real test approved, with the file's time
        self.told: set[str] = set()

    def add(self, name: str, args: dict, result: dict) -> None:
        text = str(result.get("error") or "")
        if "error" in result or result.get("verified") is False:
            self.failed[name] = text or "; ".join(map(str, result.get("still_wrong") or [])) or str(result.get("result", "it isn't verified"))
        else:
            self.failed.pop(name, None)
        for v in [*args.values(), result.get("made"), result.get("file")]:
            if isinstance(v, str) and v.lower().endswith((".html", ".htm")) and len(v) < 400:
                from .tools.file_tools import _resolve

                p = _resolve(v)
                if p.is_file():
                    self.pages[str(p)] = p.stat().st_mtime
                    if result.get("verified"):
                        self.checked[str(p)] = p.stat().st_mtime

    def objection(self) -> str:
        """What stands against saying 'done', or ''."""
        notes = []
        for f in self.pages:
            p = Path(f)
            if p.is_file() and self.checked.get(f) != p.stat().st_mtime:
                res = webtest.check(p)
                if res["ok"]:
                    self.checked[f] = p.stat().st_mtime
                else:
                    notes.append(f"A real browser test of {p} says: {'; '.join(res['problems'])}. Repair it with fix_page.")
        fresh = {k: v for k, v in self.failed.items() if k not in self.told}
        self.told |= set(fresh)
        notes += [f"{k} failed: {v[:200]}." for k, v in fresh.items()]
        return ("[Check before you answer] " + " ".join(notes) + " Fix it another way if you can. Otherwise tell the user plainly what didn't work.") if notes else ""
