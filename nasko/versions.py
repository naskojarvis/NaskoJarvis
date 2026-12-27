"""The file time machine: keeps older versions of the files and folders the user picked. Everything stays on this PC, in data/versions."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from . import config
from .secrets_guard import is_secret_path
from .store import JsonList

PLACES = JsonList("versions_places.json", keep=50)
KEEP, MAX_BYTES, MAX_FILES = 20, 60_000_000, 3000
_SKIP = {"node_modules", ".git", ".venv", "venv", "__pycache__"}
_TEMP = (".tmp", ".crdownload", ".part", ".lock")
_last = 0.0


def _box(path: Path) -> Path:
    return config.DATA_DIR / "versions" / hashlib.sha1(str(path).lower().encode()).hexdigest()[:20]


def files() -> list[Path]:
    out: list[Path] = []
    for place in PLACES.all():
        root = Path(place["path"])
        if root.is_file():
            out.append(root)
            continue
        for p in root.rglob("*") if root.is_dir() else ():
            if len(out) >= MAX_FILES:
                return out
            if not _SKIP & {x.lower() for x in p.parts} and p.is_file() and not p.name.startswith("~$") and p.suffix.lower() not in _TEMP and not is_secret_path(p):
                out.append(p)
    return out


def history(path: Path) -> list[tuple[float, Path]]:
    """(time, stored copy), newest first."""
    box = _box(path)
    return sorted(((float(p.name.split("_")[0]), p) for p in box.glob("*_*") if p.name[0].isdigit()), reverse=True) if box.is_dir() else []


def keep(path: Path, now: bool = False) -> bool:
    """Store the file as it is now, if it's different from the newest copy. now=True: even if that one is only a moment old."""
    st = path.stat()
    if st.st_size > MAX_BYTES or not st.st_size:
        return False
    old, box = history(path), _box(path)
    if old and not now and abs(old[0][0] - st.st_mtime) < 1:
        return False
    if old and old[0][1].stat().st_size == st.st_size and hashlib.sha1(old[0][1].read_bytes()).digest() == hashlib.sha1(path.read_bytes()).digest():
        return False
    box.mkdir(parents=True, exist_ok=True)
    (box / "from.json").write_text(json.dumps({"path": str(path)}), encoding="utf-8")
    tmp = box / "tmp"
    shutil.copyfile(path, tmp)
    at = max(st.st_mtime, old[0][0] + 0.01) if old and now else st.st_mtime
    tmp.replace(box / f"{at:.3f}_{path.name}")
    for _, extra in history(path)[KEEP:]:
        extra.unlink(missing_ok=True)
    return True


def tick(now: float) -> None:
    global _last
    if now - _last < 60 or not PLACES.all():
        return
    _last = now
    for p in files():
        try:
            keep(p)
        except OSError:
            continue


def lost(name: str) -> list[Path]:
    """Files that have versions, by part of their name, even if the file itself is gone."""
    out = []
    for info in (config.DATA_DIR / "versions").glob("*/from.json"):
        try:
            p = Path(json.loads(info.read_text(encoding="utf-8"))["path"])
        except (OSError, ValueError, KeyError):
            continue
        if name.lower() in str(p).lower():
            out.append(p)
    return sorted(out)
