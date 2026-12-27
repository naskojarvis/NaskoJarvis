"""The safety backup: once a day, copies of what changed on the Desktop and in Documents, with older versions.

Every file is stored once by its content, so a day costs only what changed. It lives in "Nasko Backup" in the user's home folder, or on another drive.
Nothing of the user's is ever deleted or overwritten: the only files removed are old copies inside the backup itself.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import threading
import time
from pathlib import Path

from . import config
from .store import JsonList

log = logging.getLogger("nasko.backups")
SETTINGS = JsonList("backup.json", keep=1)
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", ".cache", "$recycle.bin", ".idea", ".vs", "build", "dist", "nasko backup", "nasko tool check"}
MAX_FILE, KEEP_FREE = 300 * 2**20, 8 * 2**30
_busy = threading.Lock()


def settings() -> dict:
    return {"on": config.SAFETY_BACKUP, "place": "", "told": False, "limit_gb": config.BACKUP_GB, **(SETTINGS.all() or [{}])[-1]}


def change(**new) -> dict:
    s = {**settings(), **new, "id": "b"}
    SETTINGS.save([s])
    return s


def home() -> Path:
    place = settings()["place"]
    return (Path(place) if place else Path.home()) / "Nasko Backup"


def folders() -> list[Path]:
    from .tools.file_tools import _resolve

    out: list[Path] = []
    for n in ("desktop", "documents"):
        p = _resolve(n)
        if p.is_dir() and not any(p == o or p.is_relative_to(o) for o in out):
            out.append(p)
    return out


def _online_only(st: os.stat_result) -> bool:
    """A OneDrive file that isn't on this PC: reading it would download it."""
    return bool(getattr(st, "st_file_attributes", 0) & (0x1000 | 0x40000 | 0x400000))


def _walk(root: Path):
    skip = home().resolve()
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x.lower() not in SKIP_DIRS and not Path(d, x).is_symlink() and Path(d, x) != skip]
        for n in names:
            if not n.startswith("~$") and n.lower() not in ("desktop.ini", "thumbs.db"):
                yield Path(d, n)


def days() -> list[Path]:
    d = home() / "days"
    return sorted(d.glob("*.json")) if d.is_dir() else []


def read(day: Path) -> dict:
    try:
        return json.loads(day.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"files": {}}


def _blob(digest: str) -> Path:
    return home() / "files" / digest[:2] / digest


def _store(p: Path) -> tuple[str, int]:
    """Copy into the backup under the name of its content. (digest, new bytes)"""
    tmp = home() / "files" / f"_{os.getpid()}.part"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    h, size = hashlib.sha256(), 0
    with p.open("rb") as src, tmp.open("wb") as out:
        while chunk := src.read(1 << 20):
            h.update(chunk)
            out.write(chunk)
            size += len(chunk)
    dest = _blob(h.hexdigest())
    if dest.exists():
        tmp.unlink()
        return h.hexdigest(), 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp.replace(dest)
    return h.hexdigest(), size


def run() -> dict:
    """Back up now."""
    if not _busy.acquire(blocking=False):
        return {"error": "A backup is running already."}
    try:
        base = home()
        base.mkdir(parents=True, exist_ok=True)
        before = read(days()[-1])["files"] if days() else {}
        used, limit = total(), settings()["limit_gb"] * 2**30
        files, new, copied, skipped, big = {}, 0, 0, 0, 0
        for root in folders():
            for p in _walk(root):
                try:
                    st = p.stat()
                    old = before.get(str(p))
                    if old and old[1] == st.st_size and abs(old[2] - st.st_mtime) < 1.5 and _blob(old[0]).exists():
                        files[str(p)] = old
                        continue
                    if st.st_size > MAX_FILE:
                        big += 1
                        continue
                    if _online_only(st):
                        skipped += 1
                        continue
                    if shutil.disk_usage(base).free - st.st_size < KEEP_FREE or used + copied + st.st_size > limit:
                        if used + copied > limit * .5 and _forget_oldest():
                            used = total() - copied
                        if shutil.disk_usage(base).free - st.st_size < KEEP_FREE or used + copied + st.st_size > limit:
                            if old:
                                files[str(p)] = old         # better an older copy than none
                            skipped += 1
                            continue
                    digest, n = _store(p)
                    files[str(p)] = [digest, st.st_size, st.st_mtime]
                    copied, new = copied + n, new + 1
                except OSError:
                    skipped += 1
        d = base / "days"
        d.mkdir(exist_ok=True)
        f = d / f"{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        f.write_text(json.dumps({"at": time.time(), "files": files}, ensure_ascii=False), encoding="utf-8")
        thin()
        return {"files": len(files), "new_or_changed": new, "copied_mb": round(copied / 2**20, 1), "left_out": skipped, "too_big": big, "where": str(base), "uses_mb": round(total() / 2**20)}
    finally:
        _busy.release()


def total() -> int:
    root = home() / "files"
    return sum(e.stat().st_size for d in (root.iterdir() if root.is_dir() else ()) if d.is_dir() for e in d.iterdir())


def _forget_oldest() -> bool:
    ds = days()
    if len(ds) <= 2:
        return False
    ds[0].unlink()
    _sweep()
    return True


def thin() -> None:
    """Every backup of the last 14 days, then one a week for two months."""
    now, weeks = time.time(), set()
    for f in reversed(days()):
        age = (now - read(f).get("at", now)) / 86400
        week = int(age // 7)
        if age > 14:
            if age > 63 or week in weeks:
                f.unlink()
            weeks.add(week)
    _sweep()


def _sweep() -> None:
    """Remove stored copies that no day needs any more."""
    lists = [read(f) for f in days()]
    if not lists or any(not x["files"] and "at" not in x for x in lists):       # an unreadable list: don't guess what it needed
        return
    need = {v[0] for x in lists for v in x["files"].values()}
    root = home() / "files"
    for d in root.iterdir() if root.is_dir() else ():
        for f in d.iterdir() if d.is_dir() else ():
            if len(f.name) == 64 and f.name not in need:
                f.unlink(missing_ok=True)


def find(name: str) -> list[dict]:
    """Every version of files whose path contains the words, newest first."""
    words, out, seen = name.lower().split(), [], set()
    for f in reversed(days()):
        d = read(f)
        for path, (digest, size, mtime) in d["files"].items():
            if all(w in path.lower() for w in words) and (path, digest) not in seen:
                seen.add((path, digest))
                out.append({"path": path, "digest": digest, "size": size, "changed": mtime, "backed_up": d.get("at", 0), "missing_now": not Path(path).exists()})
    return sorted(out, key=lambda x: (-x["missing_now"], -x["changed"]))


def restore(item: dict) -> Path:
    """Put a version back. An existing file is never overwritten: the old version gets a name of its own next to it."""
    src, dest = _blob(item["digest"]), Path(item["path"])
    if not src.exists():
        raise FileNotFoundError("That copy isn't in the backup any more.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        stamp = time.strftime("%Y-%m-%d %H-%M", time.localtime(item["changed"]))
        n, first = 2, dest.with_name(f"{dest.stem} (from {stamp}){dest.suffix}")
        dest = first
        while dest.exists():
            dest, n = first.with_name(f"{first.stem} {n}{first.suffix}"), n + 1
    shutil.copyfile(src, dest)
    os.utime(dest, (item["changed"], item["changed"]))
    return dest


def boot() -> None:
    """Once a day, when the user isn't in the middle of a game."""
    threading.Thread(target=_loop, daemon=True).start()


def _loop() -> None:
    from . import guard, popups

    time.sleep(240)
    while True:
        try:
            s = settings()
            last = read(days()[-1]).get("at", 0) if days() else 0
            if s["on"] and time.time() - last > 20 * 3600 and not guard.fullscreen_app():
                r = run()
                log.info("backup: %s", r)
                if not s["told"] and "error" not in r:
                    change(told=True)
                    popups.show("Your files are safe now", f"From now on I copy what changed on your Desktop and in Documents once a day. Older versions stay for two months.\n\nIt uses {r['uses_mb']} MB now, never more than {s['limit_gb']} GB.\n"
                                f"Place: {r['where']}\n\nSay \"get back my file ...\" if something is gone, or \"turn off the backup\". A copy on the same PC doesn't help if the disk breaks. With a USB stick, say \"back up to E\".")
        except Exception as exc:
            log.warning("backup: %s", exc)
        time.sleep(1800)
