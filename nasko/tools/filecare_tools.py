"""Tidy up files: duplicates, big files, sorting, backups, encryption, search and bulk edits."""
from __future__ import annotations

import difflib
import hashlib
import os
import secrets
import shutil
import string
import time
import zipfile
from pathlib import Path

from .. import config, guard, popups, undo
from ..secrets_guard import is_secret_path
from .common import SKIP_DIRS, need_file, need_folder, stamp, target, walk
from .file_tools import _fmt_size, _resolve
from .phone_tools import free_path
from .registry import tool

KINDS = {
    "Pictures": {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".heic", ".svg", ".psd"},
    "Videos": {".mp4", ".mov", ".mkv", ".webm", ".avi", ".wmv", ".m4v"},
    "Music": {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"},
    "Documents": {".pdf", ".doc", ".docx", ".odt", ".txt", ".rtf", ".md", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".epub"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".iso"},
    "Programs": {".exe", ".msi", ".bat", ".cmd", ".apk", ".jar"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".cs", ".cpp", ".c", ".lua", ".sql", ".xml", ".yml"},
    "3D models": {".glb", ".gltf", ".fbx", ".obj", ".stl", ".blend", ".mtl", ".rbxm", ".rbxmx", ".rbxl"},
}
_PARTIAL = {".crdownload", ".part", ".tmp", ".download"}


def _digest(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


@tool(category="files", timeout=180)
def find_duplicates(folder: str = "downloads") -> dict:
    """Find files with identical content in a folder. Only lists them, never deletes.

    Args:
        folder: Folder to check, with its subfolders.
    """
    by_size: dict[int, list[Path]] = {}
    for p in walk(need_folder(folder), 60):
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size:
            by_size.setdefault(size, []).append(p)
    groups, wasted = [], 0
    for size, files in sorted(by_size.items(), reverse=True):
        if len(files) < 2:
            continue
        same: dict[str, list[Path]] = {}
        for p in files:
            try:
                same.setdefault(_digest(p), []).append(p)
            except OSError:
                pass
        for g in same.values():
            if len(g) > 1:
                wasted += size * (len(g) - 1)
                groups.append({"size": _fmt_size(size), "files": [str(x) for x in g[:6]]})
    return {"groups": groups[:20], "duplicate_sets": len(groups), "could_free": _fmt_size(wasted)}


@tool(category="files", timeout=90)
def biggest_files(folder: str = "~", limit: int = 15) -> dict:
    """Show the largest files in a folder and its subfolders.

    Args:
        folder: Where to look.
        limit: How many.
    """
    found = []
    for p in walk(need_folder(folder), 60):
        try:
            found.append((p.stat().st_size, str(p)))
        except OSError:
            pass
    return {"files": [f"{_fmt_size(s)}  {p}" for s, p in sorted(found, reverse=True)[:max(1, min(50, limit))]]}


def _loose(folder: Path) -> list[Path]:
    return [f for f in folder.iterdir() if f.is_file() and not f.name.startswith(".") and f.name.lower() != "desktop.ini"
            and f.suffix.lower() not in _PARTIAL and not is_secret_path(f)]


def _organize_plan(folder: Path, by: str) -> list[tuple[Path, Path]]:
    plan = []
    for f in _loose(folder):
        if by == "month":
            sub = time.strftime("%Y-%m", time.localtime(f.stat().st_mtime))
        else:
            sub = next((k for k, exts in KINDS.items() if f.suffix.lower() in exts), "Other")
        plan.append((f, folder / sub / f.name))
    return plan


def _check_tidy(folder: Path) -> Path:
    home = Path.home().resolve()
    if folder in (home, Path(folder.anchor)) or folder in home.parents or folder == config.ROOT or config.ROOT in folder.parents:
        raise PermissionError("I only tidy folders like Downloads or Desktop, not your home folder, a drive or my own files.")
    if any(part.lower() in SKIP_DIRS for part in folder.parts):
        raise PermissionError("That's a system or program folder, so I won't touch it.")
    return folder


def _move_all(plan: list[tuple[Path, Path]], label: str) -> int:
    done = []
    for src, dest in plan:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest = free_path(dest.parent, dest.name)
        try:
            shutil.move(str(src), str(dest))
            done.append((src, dest))
        except OSError:
            pass        # open in another program: leave it
    undo.record_moves(done, label)
    return len(done)


@tool(confirm=lambda a: f"Sort {len(_loose(_check_tidy(need_folder(a.get('folder') or 'downloads'))))} files in "
                        f"{need_folder(a.get('folder') or 'downloads')} into subfolders? (Can be undone.)", category="files", timeout=180)
def organize_folder(folder: str = "downloads", by: str = "type") -> str:
    """Tidy or clean up a folder: sort the loose files of a messy folder into subfolders (Pictures, Documents, Programs...). One undo puts it all back.

    Args:
        folder: The folder to tidy.
        by: type or month.
    """
    f = _check_tidy(need_folder(folder))
    n = _move_all(_organize_plan(f, by.lower()), f"put {f.name} back how it was")
    return f"Sorted {n} files in {f.name}. Say 'undo' to put them back."


def _old_files(folder: Path, days: int) -> list[Path]:
    limit = time.time() - max(1, days) * 86400
    return [f for f in _loose(folder) if f.stat().st_mtime < limit]


@tool(confirm=lambda a: f"Move {len(_old_files(_check_tidy(need_folder(a.get('folder') or 'downloads')), int(a.get('days') or 30)))} files older "
                        f"than {a.get('days') or 30} days into an 'Old files' folder?", category="files", timeout=180)
def clean_downloads(days: int = 30, folder: str = "downloads") -> str:
    """Move old files out of the way into an 'Old files' subfolder. Nothing is deleted.

    Args:
        days: Files not changed for this many days.
        folder: Which folder.
    """
    f = _check_tidy(need_folder(folder))
    n = _move_all([(p, f / "Old files" / p.name) for p in _old_files(f, days)], f"bring old files back to {f.name}")
    return f"Moved {n} old files to {f.name}/Old files."


@tool(category="files", timeout=600)
def backup_folder(folder: str, destination: str = "") -> str:
    """Zip a folder into a dated backup file.

    Args:
        folder: What to back up.
        destination: Folder for the backup, default Documents/Nasko Backups.
    """
    src = need_folder(folder)
    dest = _resolve(destination) if destination else Path.home() / "Documents" / "Nasko Backups"
    if dest == src or src in dest.parents:
        return "The backup can't go inside the folder being backed up."
    dest.mkdir(parents=True, exist_ok=True)
    out, n = free_path(dest, f"{src.name or 'drive'}_{stamp()}.zip"), 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        for p in walk(src, 540, skip_hidden=False):
            try:
                z.write(p, p.relative_to(src))
                n += 1
            except OSError:
                pass
    undo.record("create", out)
    return f"Backed up {n} files to {out} ({_fmt_size(out.stat().st_size)}). Build folders like node_modules are left out."


# ------------------------------------------------------------------ encryption (the password never goes to the AI)

@tool(category="files", timeout=300)
def encrypt_file(path: str) -> str:
    """Make a password-protected copy (AES zip) of a file. Nasko makes a strong password and shows it only on screen, so
    you never see or hear it. The original stays.

    Args:
        path: File to protect.
    """
    import pyzipper

    src = need_file(path)
    dest = free_path(src.parent, src.name + ".zip")
    chars = string.ascii_letters + string.digits
    password = "-".join("".join(secrets.choice(chars) for _ in range(5)) for _ in range(4))
    with pyzipper.AESZipFile(dest, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES) as z:
        z.setpassword(password.encode())
        z.write(src, src.name)
    undo.record("create", dest)
    popups.show("Password for " + dest.name, f"{password}\n\nWrite it down now. Without it the file can't be opened, and I don't keep a copy.")
    return f"Made {dest.name}. The password is on the user's screen only. The original file is still there."


@tool(category="files", timeout=300)
def decrypt_file(path: str) -> str:
    """Open a password-protected zip. The user copies the password to the clipboard first; you never see it.

    Args:
        path: The protected zip.
    """
    import pyperclip
    import pyzipper

    src = need_file(path, {".zip"})
    folder = free_path(src.parent, src.stem + "_unlocked")
    with pyzipper.AESZipFile(src) as z:
        for info in z.infolist():
            if not (folder / info.filename).resolve().is_relative_to(folder.resolve()):
                return "That zip has unsafe paths in it, so I didn't open it."
        z.setpassword(pyperclip.paste().strip().encode())
        try:
            z.extractall(folder)
        except RuntimeError:
            shutil.rmtree(folder, ignore_errors=True)
            return "Wrong password. Ask the user to copy the password to the clipboard, then try again."
    return f"Unlocked into {folder}."


# ------------------------------------------------------------------ finding things

def _drives() -> list[Path]:
    if not config.IS_WINDOWS:
        return [Path("/")]
    return [Path(f"{c}:\\") for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]


@tool(category="files", timeout=60)
def find_file(name: str, limit: int = 15) -> dict:
    """Search the whole PC for a file or folder by name (your own folders first, then every drive).

    Args:
        name: Part of the name, e.g. 'cv' or 'budget.xlsx'.
        limit: How many results.
    """
    q, hits, seen = name.lower().strip(), [], set()
    if not q:
        return {"error": "What's the name?"}
    end = time.time() + 40
    for root in [Path.home(), *_drives()]:
        for base, dirs, files in os.walk(root, onerror=lambda e: None):
            if base in seen or time.time() > end or len(hits) >= limit:
                dirs[:] = []
                continue
            seen.add(base)
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            hits += [str(Path(base) / n) for n in [*dirs, *files] if q in n.lower() and not is_secret_path(Path(base) / n)]
    return {"found": hits[:limit], "complete": time.time() < end}


@tool(category="files", timeout=60)
def recent_work(hours: int = 24, limit: int = 15) -> dict:
    """What the user was working on: files changed lately in their own folders.

    Args:
        hours: How far back.
        limit: How many files.
    """
    since, found = time.time() - hours * 3600, []
    for name in ("Desktop", "Documents", "Downloads", "DEV", "source", "Projects", "Pictures", "Videos"):
        folder = Path.home() / name
        if folder.is_dir():
            for p in walk(folder, 6):
                try:
                    t = p.stat().st_mtime
                except OSError:
                    continue
                if t > since:
                    found.append((t, p))
    return {"files": [f"{time.strftime('%d %b %H:%M', time.localtime(t))}  {p}" for t, p in sorted(found, reverse=True)[:limit]]}


# ------------------------------------------------------------------ editing many files

_TEXT = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".java", ".cs", ".c", ".cpp", ".h", ".lua",
         ".xml", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".sql", ".php", ".rb", ".go", ".rs", ".kt", ".properties", ".srt", ".log"}


def _replace_hits(folder: Path, find: str, pattern: str) -> list[Path]:
    if not find:
        return []
    if folder == config.ROOT or config.ROOT in folder.parents or folder in config.ROOT.parents:
        raise PermissionError("My own program files are in there, so I won't bulk-edit that folder.")
    hits = []
    for p in walk(folder, 30):
        if p.suffix.lower() in _TEXT and p.match(pattern or "*") and not guard.risky_write(p.with_suffix(".txt")):
            try:
                if p.stat().st_size < 5_000_000 and find in p.read_bytes().decode("utf-8"):
                    hits.append(p)
            except (OSError, UnicodeDecodeError):
                pass
    return hits


def _replace_question(a: dict) -> str:
    hits = _replace_hits(need_folder(a["folder"]), a["find"], a.get("pattern", ""))
    names = "\n".join(p.name for p in hits[:8])
    return f"Replace '{a['find'][:80]}' with '{a['replace'][:80]}' in {len(hits)} files?\n{names}\n(Can be undone.)"


@tool(confirm=_replace_question, category="files", timeout=120)
def find_replace_in_files(folder: str, find: str, replace: str, pattern: str = "") -> str:
    """Replace text in every matching text or code file of a folder. One undo restores them all.

    Args:
        folder: The folder, with subfolders.
        find: Exact text to find.
        replace: Text to put instead.
        pattern: Only some files, e.g. '*.html'.
    """
    hits = _replace_hits(need_folder(folder), find, pattern)
    if not hits:
        return "That text isn't in any text file there."
    undo.record_edits(hits, f"text replacement in {folder}")
    total = 0
    for p in hits:
        text = p.read_bytes().decode("utf-8")
        total += text.count(find)
        p.write_bytes(text.replace(find, replace).encode("utf-8"))
    return f"Replaced {total} places in {len(hits)} files."


@tool(confirm=lambda a: f"Change the lines of {need_file(a['path'])}? ({a.get('action') or 'both'}, can be undone)", category="files")
def sort_and_dedupe(path: str, action: str = "both") -> str:
    """Sort the lines of a text file and/or remove repeated lines.

    Args:
        path: Text file.
        action: sort, dedupe or both.
    """
    p = need_file(path)
    lines = p.read_text(encoding="utf-8").splitlines()
    before = len(lines)
    if action in ("dedupe", "both"):
        lines = list(dict.fromkeys(lines))
    if action in ("sort", "both"):
        lines.sort(key=str.lower)
    undo.before_write(p)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"{p.name}: {before} lines before, {len(lines)} now."


@tool(category="files", timeout=90)
def compare_files(first: str, second: str) -> dict:
    """Show what's different between two files or two folders.

    Args:
        first: First file or folder.
        second: Second file or folder.
    """
    a, b = _resolve(first), _resolve(second)
    if a.is_dir() and b.is_dir():
        left, right = ({str(p.relative_to(r)): p for p in walk(r, 20)} for r in (a, b))
        changed = [n for n in left.keys() & right.keys() if left[n].stat().st_size != right[n].stat().st_size or _digest(left[n]) != _digest(right[n])]
        return {"only_in_first": sorted(left.keys() - right.keys())[:40], "only_in_second": sorted(right.keys() - left.keys())[:40],
                "different": sorted(changed)[:40]}
    from .doc_tools import _extract

    a, b = need_file(first), need_file(second)
    diff = list(difflib.unified_diff(_extract(a).splitlines(), _extract(b).splitlines(), a.name, b.name, lineterm="", n=1))
    return {"same": not diff, "diff": "\n".join(diff)[:5500]}
