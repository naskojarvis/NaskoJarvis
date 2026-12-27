"""Browse, read, write, search and open files."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from .. import config, guard, undo
from ..secrets_guard import is_secret_path
from .registry import tool

_SKIP_DIRS = {"node_modules", ".git", "__pycache__", "AppData", "$Recycle.Bin", "Windows", "Program Files",
              "Program Files (x86)", "ProgramData", "Library", ".cache", ".venv", "venv"}

_ALIASES = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads", "pictures": "Pictures",
            "music": "Music", "videos": "Videos"}


_SHELL = {"desktop": "Desktop", "documents": "Personal", "pictures": "My Pictures", "music": "My Music", "videos": "My Video", "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}


@lru_cache(maxsize=16)
def _known(key: str) -> Path:
    """Where Desktop, Documents... really are. OneDrive likes to move them."""
    if config.IS_WINDOWS:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                p = Path(os.path.expandvars(winreg.QueryValueEx(k, _SHELL[key])[0]))
            if p.is_dir():
                return p
        except OSError:
            pass
    return Path.home() / _ALIASES[key]


def _own_home(p: Path) -> Path:
    """Models like to guess 'C:/Users/User/Desktop'. If there is no such user here, they mean this one."""
    users = Path.home().parent
    try:
        rest = p.relative_to(users).parts
    except ValueError:
        return p
    if not rest or rest[0].lower() == Path.home().name.lower() or (users / rest[0]).exists():
        return p
    if len(rest) > 1 and rest[1].lower() in _ALIASES:
        return _known(rest[1].lower()).joinpath(*rest[2:])
    return Path.home().joinpath(*rest[1:])


def _resolve(path: str) -> Path:
    p = path.strip().strip('"')
    first, _, rest = p.replace("\\", "/").partition("/")
    if first.lower() in _ALIASES:           # "desktop", and "Desktop/plovdiv.html"
        return (_known(first.lower()) / rest).resolve() if rest.strip("/") else _known(first.lower())
    return _own_home(Path(os.path.expandvars(os.path.expanduser(p))).resolve())


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


@tool(category="files")
def list_directory(path: str = "~", limit: int = 40) -> dict:
    """List files and folders in a directory. Accepts 'desktop', 'downloads', 'documents' as shortcuts.

    Args:
        path: Folder path or shortcut name.
        limit: Max entries to return.
    """
    p = _resolve(path)
    if not p.is_dir():
        return {"error": f"'{p}' is not a folder."}
    entries = []
    for child in sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower())):
        try:
            entries.append(f"[folder] {child.name}" if child.is_dir() else f"{child.name} ({_fmt_size(child.stat().st_size)})")
        except OSError:
            continue
    return {"path": str(p), "count": len(entries), "entries": entries[:limit]}


@tool(category="files")
def read_text_file(path: str, max_chars: int = 4000) -> dict:
    """Read a text or code file.

    Args:
        path: File path.
        max_chars: Maximum characters to return.
    """
    p = _resolve(path)
    if not p.is_file():
        return {"error": f"No file at '{p}'."}
    if is_secret_path(p):
        return {"error": "That file holds Nasko's secrets (keys/tokens), so I won't read it out."}
    data = p.read_text(encoding="utf-8", errors="replace")
    return {"path": str(p), "chars": len(data), "content": data[:max_chars]}


def _write_question(a: dict) -> str | None:
    p = _resolve(a["path"])
    if guard.risky_write(p):
        return f"Write a file that can run code?\n{p}\n\n{str(a.get('content', ''))[:600]}"
    return f"Overwrite {a['path']}?" if p.exists() and not a.get("append") else None


def photo_warning(p: Path) -> str:
    """Checks a page's picture addresses, so nobody claims it works when the photos are missing."""
    from .. import webtest

    dead = webtest.quick(p)
    if not dead:
        return ""
    return (f" NOT READY: {len(dead)} picture address{'es' if len(dead) > 1 else ''} in it lead nowhere ({'; '.join(x[:80] for x in dead[:3])}). "
            f"Run fix_page on this file now. Don't tell the user it's finished, and never invent picture addresses.")


_WARNED: dict[str, float] = {}


@tool(confirm=_write_question, category="files")
def write_text_file(path: str, content: str, append: bool = False) -> str:
    """Create or write a text file. Use append to add to the end instead of replacing.

    Args:
        path: File path to write.
        content: Text to write.
        append: Add to the end of an existing file.
    """
    p = _resolve(path)
    if is_secret_path(p):
        return "That file holds Nasko's settings and secrets. Edit it yourself in Notepad."
    p.parent.mkdir(parents=True, exist_ok=True)
    undo.before_write(p)
    with p.open("a" if append else "w", encoding="utf-8") as fh:
        fh.write(content)
    return f"{'Appended to' if append else 'Wrote'} {p}." + (photo_warning(p) if p.suffix.lower() in (".html", ".htm") else "")


@tool(confirm=lambda a: f"Move '{a['path']}' to the recycle bin?", category="files")
def delete_path(path: str) -> str:
    """Delete a file or folder (it goes to the recycle bin when possible).

    Args:
        path: File or folder path.
    """
    p = _resolve(path)
    if not p.exists():
        return f"'{p}' doesn't exist."
    if p == Path.home() or len(p.parts) <= 2:
        return "Refusing to delete a top-level location."
    try:
        from send2trash import send2trash

        send2trash(str(p))
        return f"Moved {p.name} to the recycle bin."
    except Exception:
        trash = config.DATA_DIR / "trash"
        trash.mkdir(exist_ok=True)
        shutil.move(str(p), str(trash / f"{int(time.time())}_{p.name}"))
        return f"Moved {p.name} to Nasko's trash folder."


@tool(category="files")
def search_files(query: str, root: str = "~", limit: int = 15) -> dict:
    """Find files by part of their name.

    Args:
        query: Part of the file name.
        root: Folder to search in, default is the home folder.
        limit: Max results.
    """
    base = _resolve(root)
    q = query.lower()
    hits: list[str] = []
    deadline = time.time() + 20
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for name in filenames + dirnames:
            if q in name.lower():
                hits.append(os.path.join(dirpath, name))
                if len(hits) >= limit:
                    return {"matches": hits}
        if time.time() > deadline:
            break
    return {"matches": hits, "note": "Search timed out." if time.time() > deadline else ""}


def _open_question(a: dict) -> str | None:
    p = _resolve(a["path"])
    return f"Run this file?\n{p}" if guard.is_runnable(p) else None


@tool(confirm=_open_question, category="files")
def open_path(path: str) -> str:
    """Open a file or folder with its default program.

    Args:
        path: File or folder path, or a shortcut like downloads.
    """
    p = _resolve(path)
    if not p.exists():
        return f"'{p}' doesn't exist."
    if p.suffix.lower() in (".html", ".htm") and time.time() - _WARNED.get(str(p), 0) > 300:
        warning = photo_warning(p)
        if warning:
            _WARNED[str(p)] = time.time()
            return "I didn't open it yet." + warning + " To open it anyway, call open_path again."
    if config.IS_WINDOWS:
        os.startfile(str(p))  # type: ignore[attr-defined]
    elif config.IS_MAC:
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])
    return f"Opened {p.name}."
