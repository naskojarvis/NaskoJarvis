"""Everything Nasko makes for the user: one folder per project in Documents/Nasko Projects, with a picture and older versions."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import versions
from .events import bus

_CYR = dict(zip("абвгдежзийклмнопрстуфхцчшщъьюя", ["a", "b", "v", "g", "d", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "h", "ts", "ch", "sh", "sht", "a", "y", "yu", "ya"]))


BASE: Path | None = None            # the tool check works in a scratch folder


def base() -> Path:
    from .tools.file_tools import _resolve

    d = BASE or _resolve("documents") / "Nasko Projects"
    d.mkdir(parents=True, exist_ok=True)
    return d


def slug(name: str) -> str:
    plain = "".join(_CYR.get(ch, ch) for ch in name.lower())
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", plain)).strip("-")[:48].strip("-") or "project"


def new(title: str, kind: str, request: str) -> Path:
    root, name = base(), slug(title)
    d, n = root / name, 2
    while d.exists():
        d, n = root / f"{name}-{n}", n + 1
    d.mkdir()
    save(d, title=title, kind=kind, request=request[:600], created=time.time(), file="index.html")
    return d


def meta(d: Path) -> dict:
    try:
        return json.loads((d / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(d: Path, **changes) -> dict:
    m = {**meta(d), **changes, "changed": time.time()}
    (d / "project.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    return m


def main_file(d: Path) -> Path:
    return d / Path(meta(d).get("file", "index.html")).name


def write(d: Path, name: str, text: str) -> Path:
    """Save a file of the project and keep the version before it."""
    p = d / name
    if p.exists():
        versions.keep(p, now=True)
    p.write_text(text, encoding="utf-8")
    versions.keep(p, now=True)
    return p


def all_() -> list[dict]:
    out = []
    for d in base().iterdir():
        m = meta(d) if d.is_dir() else {}
        if m:
            out.append({"slug": d.name, "path": str(main_file(d)), "thumb": (d / "thumb.jpg").exists(), "versions": len(versions.history(main_file(d))), **m})
    return sorted(out, key=lambda m: -m.get("changed", 0))


def find(name: str) -> Path | None:
    items = all_()
    if not items:
        return None
    if not name.strip():
        return base() / items[0]["slug"]
    q = slug(name)
    hit = next((i for i in items if i["slug"] == q), None) or next((i for i in items if q in i["slug"] or q in slug(i.get("title", "")) or name.lower() in i.get("title", "").lower()), None)
    return base() / hit["slug"] if hit else None


def of(path: Path) -> Path | None:
    """The project folder a file belongs to."""
    try:
        rel = path.resolve().relative_to(base().resolve())
    except ValueError:
        return None
    return base() / rel.parts[0] if rel.parts and meta(base() / rel.parts[0]) else None


def step(d: Path | None, title: str, text: str, percent: int, done: bool = False, ok: bool = True) -> None:
    """Tell the window (and little Nasko) how far the work is."""
    bus.emit("build", slug=d.name if d else "", title=title[:80], text=text[:200], percent=percent, done=done, ok=ok)
