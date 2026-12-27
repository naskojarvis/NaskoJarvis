"""Long-term memory: facts about you, quick notes, and a searchable record of every conversation.

- facts / notes ........ small things Nasko should always know (data/memory.json)
- history.jsonl ........ every line you and Nasko (or task results) said, with timestamps
- summaries.json ....... a short summary of each past conversation, written automatically
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from . import config

_LOCK = threading.Lock()
_STORE = config.DATA_DIR / "memory.json"
_LOG = config.DATA_DIR / "history.jsonl"
_SUMMARIES = config.DATA_DIR / "summaries.json"


def _load() -> dict:
    if _STORE.exists():
        try:
            return json.loads(_STORE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {"facts": [], "notes": []}


def _save(data: dict) -> None:
    tmp = Path(str(_STORE) + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_STORE)


def add_fact(text: str) -> bool:
    text = text.strip()
    with _LOCK:
        data = _load()
        if any(f["text"].lower() == text.lower() for f in data["facts"]):
            return False
        data["facts"].append({"text": text, "ts": time.time()})
        _save(data)
        return True


def all_facts() -> list[str]:
    with _LOCK:
        return [f["text"] for f in _load()["facts"]]


def search_facts(query: str) -> list[str]:
    words = [w for w in query.lower().split() if len(w) > 2]
    facts = all_facts()
    if not words:
        return facts
    return [f for f in facts if any(w in f.lower() for w in words)]


def forget_exact(text: str) -> bool:
    with _LOCK:
        data = _load()
        keep = [f for f in data["facts"] if f["text"] != text]
        gone = len(keep) != len(data["facts"])
        data["facts"] = keep
        _save(data)
        return gone


def forget_fact(query: str) -> int:
    q = query.lower().strip()
    with _LOCK:
        data = _load()
        keep = [f for f in data["facts"] if q not in f["text"].lower()]
        removed = len(data["facts"]) - len(keep)
        data["facts"] = keep
        _save(data)
        return removed


def add_note(text: str) -> None:
    with _LOCK:
        data = _load()
        data["notes"].append({"text": text.strip(), "ts": time.time()})
        _save(data)


def get_notes(limit: int = 10) -> list[dict]:
    with _LOCK:
        return _load()["notes"][-limit:]


def remove_note(ts: float) -> bool:
    with _LOCK:
        data = _load()
        keep = [n for n in data["notes"] if n["ts"] != ts]
        removed = len(keep) != len(data["notes"])
        data["notes"] = keep
        _save(data)
        return removed


def edit_note(ts: float, text: str) -> bool:
    with _LOCK:
        data = _load()
        for n in data["notes"]:
            if n["ts"] == ts:
                n["text"] = text.strip()
                _save(data)
                return True
        return False


def clear_notes() -> int:
    with _LOCK:
        data = _load()
        n = len(data["notes"])
        data["notes"] = []
        _save(data)
        return n


def log_turn(role: str, text: str, src: str = "voice") -> None:
    """Append one line to the conversation log. role: user | nasko. src: voice | text | telegram | task."""
    text = text.strip()
    if not _meaningful(text):
        return
    try:
        with _LOCK, _LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.time(), "role": role, "text": text, "src": src}, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ----------------------------------------------------------------------- conversation history

def _meaningful(text: str) -> bool:
    """Skip empty lines and stray punctuation such as a lone '.' from a noisy mic."""
    return len(re.sub(r"[\W_]+", "", text)) >= 2


def read_log() -> list[dict]:
    rows: list[dict] = []
    try:
        with _LOG.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and row.get("text") and _meaningful(str(row["text"])):
                    rows.append(row)
    except OSError:
        pass
    return rows


def when(ts: float) -> str:
    """'today 21:03', 'yesterday 08:15', '12 Mar 18:40'"""
    dt, now = datetime.fromtimestamp(ts), datetime.now()
    days = (now.date() - dt.date()).days
    if days == 0:
        return f"today {dt:%H:%M}"
    if days == 1:
        return f"yesterday {dt:%H:%M}"
    return f"{dt:%d %b %H:%M}"


def recent_turns(n: int = 12, before: float | None = None) -> list[dict]:
    rows = [r for r in read_log() if before is None or r["ts"] < before]
    return rows[-max(0, n):]


def turns_since(hours: float) -> list[dict]:
    cutoff = time.time() - hours * 3600
    return [r for r in read_log() if r["ts"] >= cutoff]


def search_history(query: str, limit: int = 8, days: int | None = None) -> list[dict]:
    """Keyword search over every past line. Each hit comes with the line before and after it for context."""
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2]
    rows = read_log()
    if days:
        cutoff = time.time() - days * 86400
        rows = [r for r in rows if r["ts"] >= cutoff]
    scored: list[tuple[int, int]] = []
    for i, r in enumerate(rows):
        low = r["text"].lower()
        hit = sum(1 for w in words if w in low)
        if hit:
            scored.append((hit, i))
    scored.sort(key=lambda t: (-t[0], -rows[t[1]]["ts"]))
    out, seen = [], set()
    for _, i in scored:
        if i in seen:
            continue
        lo, hi = max(0, i - 1), min(len(rows), i + 2)
        seen.update(range(lo, hi))
        out.append({"when": when(rows[i]["ts"]), "ts": rows[i]["ts"],
                    "lines": [f"{rows[j]['role']}: {rows[j]['text'][:300]}" for j in range(lo, hi)]})
        if len(out) >= limit:
            break
    return out


def clear_history() -> int:
    with _LOCK:
        n = len(read_log())
        for f in (_LOG, _SUMMARIES):
            try:
                f.unlink()
            except OSError:
                pass
        return n


# ------------------------------------------------------------------------------ summaries

def _load_summaries() -> list[dict]:
    try:
        data = json.loads(_SUMMARIES.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def add_summary(start: float, end: float, text: str) -> None:
    text = text.strip()
    if not text:
        return
    with _LOCK:
        items = _load_summaries()
        items.append({"start": start, "end": end, "text": text})
        tmp = Path(str(_SUMMARIES) + ".tmp")
        tmp.write_text(json.dumps(items[-300:], indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_SUMMARIES)


def recent_summaries(n: int = 6) -> list[str]:
    return [f"{when(i['start'])}: {i['text']}" for i in _load_summaries()[-max(0, n):]]


def unsummarized_groups(gap_seconds: int = 1800, min_turns: int = 4, skip_after: float | None = None) -> list[list[dict]]:
    """Conversations (groups of lines separated by a 30 min silence) that have no summary yet."""
    covered = _load_summaries()
    last_end = max((i["end"] for i in covered), default=0.0)
    rows = [r for r in read_log() if r["ts"] > last_end and (skip_after is None or r["ts"] < skip_after)]
    groups: list[list[dict]] = []
    for r in rows:
        if groups and r["ts"] - groups[-1][-1]["ts"] <= gap_seconds:
            groups[-1].append(r)
        else:
            groups.append([r])
    return [g for g in groups if len(g) >= min_turns]


def transcript(rows: list[dict], limit_chars: int = 12000) -> str:
    text = "\n".join(f"[{when(r['ts'])}] {r['role']}: {r['text']}" for r in rows)
    return text[-limit_chars:]
