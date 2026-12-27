"""Desktop wallpaper and bulk file renaming."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .. import config, undo
from ..secrets_guard import is_secret_path
from .file_tools import _resolve
from .registry import tool


@tool(category="system", timeout=30)
def set_wallpaper(path: str) -> str:
    """Set the desktop wallpaper to an image.

    Args:
        path: The image file.
    """
    img = _resolve(path)
    if not img.is_file():
        return f"No image at '{img}'."
    if img.suffix.lower() not in (".jpg", ".jpeg", ".png", ".bmp"):
        return "Use a .jpg, .png or .bmp image."
    try:
        if config.IS_WINDOWS:
            import ctypes

            ctypes.windll.user32.SystemParametersInfoW(20, 0, str(img), 3)  # type: ignore[attr-defined]
        elif config.IS_MAC:
            subprocess.run(["osascript", "-e",
                            f'tell application "System Events" to set picture of every desktop to "{img}"'], check=True)
        else:
            subprocess.run(["gsettings", "set", "org.gnome.desktop.background", "picture-uri", f"file://{img}"], check=True)
    except Exception as exc:
        return f"Couldn't change the wallpaper: {exc}"
    return f"Wallpaper set to {img.name}."


def _rename_plan(folder: Path, find: str, replace: str) -> list[tuple[Path, Path]]:
    plan = []
    for f in sorted(folder.iterdir()):
        if f.is_file() and find in f.name and not is_secret_path(f):
            dest = f.with_name(f.name.replace(find, replace))
            if dest != f and not dest.exists():
                plan.append((f, dest))
    return plan


@tool(confirm=lambda a: f"Rename files in {_resolve(a['folder'])}: '{a['find']}' -> '{a.get('replace', '')}'?",
      category="files", timeout=60)
def bulk_rename(folder: str, find: str, replace: str = "") -> str:
    """Rename many files in a folder at once by replacing part of their names.

    Args:
        folder: The folder.
        find: The text in the file names to replace.
        replace: What to replace it with (empty to remove it).
    """
    d = _resolve(folder)
    if not d.is_dir():
        return f"'{d}' is not a folder."
    if not find:
        return "Tell me what part of the names to replace."
    plan = _rename_plan(d, find, replace)
    if not plan:
        return f"No files in {d.name} have '{find}' in their name (or the targets already exist)."
    for src, dest in plan:
        src.rename(dest)
    undo.record_moves(plan, f"rename in {d.name}")
    return f"Renamed {len(plan)} file(s). Example: {plan[0][0].name} -> {plan[0][1].name}"
