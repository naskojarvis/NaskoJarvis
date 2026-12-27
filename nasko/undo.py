"""A short journal of file changes Nasko made, so the last ones can be reversed."""
from __future__ import annotations

import shutil
import time
import uuid
from pathlib import Path

from . import config
from .secrets_guard import is_secret_path
from .store import JsonList

_JOURNAL = JsonList("undo.json", keep=30)
_BACKUPS = config.DATA_DIR / "undo"
_MAX_BACKUP = 10 * 1024 * 1024


def record(kind: str, path: Path, other: Path | None = None, backup: str = "") -> None:
    _JOURNAL.add({"kind": kind, "path": str(path), "other": str(other or ""), "backup": backup, "ts": time.time()})


def record_moves(moves: list[tuple[Path, Path]], label: str) -> None:
    """Many moves as ONE undo step. moves = [(old place, new place), ...]"""
    if moves:
        _JOURNAL.add({"kind": "moves", "path": label, "other": "", "backup": "", "ts": time.time(),
                      "moves": [[str(a), str(b)] for a, b in moves]})


def record_edits(paths: list[Path], label: str) -> None:
    """Back up many files as ONE undo step. Call before changing them."""
    folder = _BACKUPS / f"set-{uuid.uuid4().hex}"
    folder.mkdir(parents=True, exist_ok=True)
    pairs = []
    for i, p in enumerate(paths):
        shutil.copy2(p, folder / str(i))
        pairs.append([str(p), str(folder / str(i))])
    _JOURNAL.add({"kind": "edits", "path": label, "other": "", "backup": str(folder), "ts": time.time(), "moves": pairs})


def before_write(path: Path) -> None:
    """Call just before creating or changing a file."""
    if not path.exists():
        record("create", path)
    elif path.is_file() and path.stat().st_size <= _MAX_BACKUP and not is_secret_path(path):
        _BACKUPS.mkdir(exist_ok=True)
        copy = _BACKUPS / uuid.uuid4().hex
        shutil.copy2(path, copy)
        record("change", path, backup=str(copy))
    for old in sorted(_BACKUPS.glob("*"), key=lambda p: p.stat().st_mtime)[:-30]:
        shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)


def _trash(p: Path) -> None:
    try:
        from send2trash import send2trash

        send2trash(str(p))
    except Exception:
        bin_ = config.DATA_DIR / "trash"
        bin_.mkdir(exist_ok=True)
        shutil.move(str(p), str(bin_ / f"{int(time.time())}_{p.name}"))


def last() -> dict | None:
    items = _JOURNAL.all()
    return items[-1] if items else None


def describe(e: dict) -> str:
    name = Path(e["path"]).name
    if e["kind"] in ("moves", "edits"):
        return f"{e['path']} ({len(e['moves'])} files)"
    return {"move": f"move {name} back to {e['other']}", "copy": f"remove the copy {name}",
            "create": f"remove the new file {name}", "change": f"restore the previous version of {name}",
            "folder": f"remove the new folder {name}"}[e["kind"]]


def undo_last() -> str:
    e = last()
    if not e:
        return "There's nothing to undo."
    path, kind = Path(e["path"]), e["kind"]
    text = describe(e)
    if kind == "moves":
        done = 0
        for old, new in reversed(e["moves"]):
            if Path(new).exists() and not Path(old).exists():
                Path(old).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(new, old)
                done += 1
        _JOURNAL.remove(e["id"])
        return f"Undone: {done} of {len(e['moves'])} files are back where they were."
    if kind == "edits":
        for target, copy in e["moves"]:
            if Path(copy).is_file():
                shutil.copy2(copy, target)
        shutil.rmtree(e["backup"], ignore_errors=True)
        _JOURNAL.remove(e["id"])
        return f"Undone: restored {len(e['moves'])} files."
    if kind == "move":
        back = Path(e["other"])
        if not path.exists() or back.exists():
            return f"Can't undo: {path.name} has changed since, or something is already at {back}."
        back.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(back))
    elif kind == "change":
        copy = Path(e["backup"])
        if not copy.is_file():
            return "Can't undo: the backup is gone."
        shutil.copy2(copy, path)
        copy.unlink(missing_ok=True)
    elif kind == "folder":
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
        elif path.exists():
            _JOURNAL.remove(e["id"])
            return f"{path.name} has files in it now, so I left it."
    elif path.exists():
        _trash(path)
    _JOURNAL.remove(e["id"])
    return f"Undone: {text}."
