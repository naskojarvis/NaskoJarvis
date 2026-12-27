"""Coding helpers: open a file or project in your editor, and run a project."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .. import config, guard
from .file_tools import _resolve
from .registry import tool

# command-line launchers for common editors, best first
_EDITORS = (("code", "VS Code"), ("cursor", "Cursor"), ("subl", "Sublime Text"),
            ("pycharm", "PyCharm"), ("idea", "IntelliJ"), ("webstorm", "WebStorm"), ("gedit", "Text Editor"))


def _editor() -> tuple[str, str] | None:
    for cmd, name in _EDITORS:
        if shutil.which(cmd):
            return cmd, name
    return None


@tool(category="code")
def open_in_editor(path: str = ".") -> str:
    """Open a file or project folder in the code editor (VS Code, Cursor, Sublime, PyCharm...).

    Args:
        path: File or folder to open. Default is the current folder.
    """
    p = _resolve(path)
    if not p.exists():
        return f"'{p}' doesn't exist."
    ed = _editor()
    if ed:
        subprocess.Popen([ed[0], str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=not config.IS_WINDOWS)
        return f"Opened {p.name} in {ed[1]}."
    # no editor on PATH: fall back to the OS default
    if config.IS_WINDOWS:
        import os

        os.startfile(str(p))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if config.IS_MAC else "xdg-open", str(p)])
    return f"No code editor found on PATH, so I opened {p.name} with its default program."


def _detect_run(folder: Path) -> list[str] | None:
    """Guess how to start a project from the files it contains."""
    names = {c.name for c in folder.iterdir()} if folder.is_dir() else set()
    if "package.json" in names:
        import json

        scripts = json.loads((folder / "package.json").read_text(encoding="utf-8")).get("scripts", {})
        for key in ("dev", "start", "serve"):
            if key in scripts:
                return ["npm", "run", key] if key != "start" else ["npm", "start"]
    for main in ("main.py", "app.py", "manage.py", "__main__.py"):
        if main in names:
            return ["python", main]
    if "Cargo.toml" in names:
        return ["cargo", "run"]
    if "go.mod" in names:
        return ["go", "run", "."]
    return None


@tool(confirm=lambda a: f"Run the project in {_resolve(a.get('path', '.'))}?", category="code", timeout=40)
def run_project(path: str = ".") -> dict:
    """Start a project (npm dev/start, python main.py, cargo run, go run) in its own window/process. Figures out how
    from the project files. For a one-off script use run_python or run_command.

    Args:
        path: The project folder.
    """
    folder = _resolve(path)
    if not folder.is_dir():
        return {"error": f"'{folder}' is not a folder."}
    cmd = _detect_run(folder)
    if not cmd:
        return {"error": "I couldn't tell how to start this project (no package.json, main.py, Cargo.toml or go.mod)."}
    if not shutil.which(cmd[0]):
        return {"error": f"'{cmd[0]}' isn't installed or isn't on PATH."}
    if config.IS_WINDOWS:
        subprocess.Popen(["cmd", "/c", "start", "", "cmd", "/k", *cmd], cwd=str(folder))
    else:
        term = next((t for t in ("x-terminal-emulator", "gnome-terminal", "konsole") if shutil.which(t)), None)
        if config.IS_MAC:
            subprocess.Popen(["open", "-a", "Terminal", str(folder)])
        elif term:
            subprocess.Popen([term, "--", *cmd], cwd=str(folder))
        else:
            subprocess.Popen(cmd, cwd=str(folder), start_new_session=True)
    return {"started": " ".join(cmd), "folder": str(folder)}
