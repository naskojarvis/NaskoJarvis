"""Small helpers shared by the file, image, PDF and media tools."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from .. import config, guard, undo
from ..secrets_guard import is_secret_path
from .file_tools import _resolve

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff"}
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "$recycle.bin", "system volume information", "appdata",
             "windows", "program files", "program files (x86)", "programdata", ".cache", ".gradle", ".m2"}


def need_file(path: str, kinds: set[str] | None = None) -> Path:
    p = _resolve(path)
    if not p.is_file():
        raise FileNotFoundError(f"No file at '{p}'. Use find_file to look for it.")
    if is_secret_path(p):
        raise PermissionError("That file holds Nasko's private data.")
    if kinds and p.suffix.lower() not in kinds:
        raise ValueError(f"{p.name} is the wrong kind of file for this ({', '.join(sorted(kinds))}).")
    return p


def need_folder(path: str) -> Path:
    p = _resolve(path)
    if not p.is_dir():
        raise FileNotFoundError(f"'{p}' is not a folder.")
    return p


def target(src: Path, output: str, tag: str, ext: str = "") -> Path:
    """Where a result goes: `output` if given, else a new unused name beside the source."""
    if output:
        dest = _resolve(output)
        if dest.is_dir():
            dest = dest / f"{src.stem}_{tag}{ext or src.suffix}"
    else:
        from .phone_tools import free_path

        dest = free_path(src.parent, f"{src.stem}_{tag}{ext or src.suffix}")
    if is_secret_path(dest):
        raise PermissionError("That location is private to Nasko.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    undo.before_write(dest)
    return dest


def ask_output(a: dict) -> str | None:
    """confirm= for tools with an `output` argument: only ask when something would be replaced or could run."""
    if not str(a.get("output") or "").strip():
        return None
    p = _resolve(a["output"])
    if guard.risky_write(p):
        return f"Create a file that can run code?\n{p}"
    return f"Overwrite {p}?" if p.is_file() else None


def save_dir(name: str) -> Path:
    base = Path.home() / (name if name in ("Videos", "Music") else "Pictures") / "Nasko"
    base.mkdir(parents=True, exist_ok=True)
    return base


def stamp() -> str:
    return time.strftime("%Y-%m-%d_%H-%M-%S")


def ffmpeg() -> str:
    """ffmpeg from PATH, or the copy that comes with imageio-ffmpeg."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RuntimeError("ffmpeg isn't installed. Run: pip install imageio-ffmpeg")


def quiet(cmd: list[str], timeout: int = 60, cwd: str | None = None, **kw) -> subprocess.CompletedProcess:
    """Run a program without a console window flashing up."""
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=cwd,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **kw)


def run_ffmpeg(args: list[str], dest: Path, timeout: int = 900, cwd: str | None = None) -> Path:
    res = quiet([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *args, str(dest)], timeout, cwd)
    if res.returncode or not dest.exists():
        raise RuntimeError("ffmpeg: " + (res.stderr.strip().splitlines() or ["unknown error"])[-1][:200])
    return dest


def walk(root: Path, seconds: float = 20, skip_hidden: bool = True):
    """Files under root, skipping system and build folders, for at most `seconds`."""
    end = time.time() + seconds
    for base, dirs, files in os.walk(root, onerror=lambda e: None):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not (skip_hidden and d.startswith("."))]
        if time.time() > end:
            return
        for f in files:
            p = Path(base) / f
            if not is_secret_path(p):
                yield p


def open_file(p: Path) -> None:
    if config.IS_WINDOWS:
        os.startfile(str(p))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if config.IS_MAC else "xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def free_target(p: Path) -> Path:
    """The same path, or 'name (2).ext' if that's taken."""
    from .phone_tools import free_path

    return free_path(p.parent, p.name)
