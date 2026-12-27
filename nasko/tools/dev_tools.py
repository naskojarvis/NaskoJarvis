"""Git and SQL for coding work."""
from __future__ import annotations

import re
import shlex
import shutil
import sqlite3
import subprocess
from pathlib import Path

from .. import config
from .file_tools import _resolve
from .registry import tool

_GIT_OK = {"status", "log", "diff", "branch", "add", "commit", "pull", "push", "fetch", "clone",
           "checkout", "switch", "stash", "remote", "show", "tag", "init", "restore", "merge", "rebase"}
_GIT_READ = {"status", "log", "diff", "show", "add", "fetch"}
# options that make git run other programs or write files elsewhere
_GIT_BLOCKED = ("--upload-pack", "--receive-pack", "--exec", "-x", "--ext-diff", "--textconv", "--output", "-c", "--config", "-u", "--template", "ext::")


def _git_question(a: dict) -> str | None:
    parts = str(a.get("args", "")).split()
    quiet = bool(parts) and (parts[0] in _GIT_READ or parts in (["branch"], ["remote", "-v"], ["tag"], ["stash", "list"]))
    return None if quiet else f"Run 'git {a.get('args')}' in {_resolve(a.get('path') or '.')}?"


@tool(confirm=_git_question, category="code", timeout=180)
def git_cmd(args: str, path: str = ".") -> dict:
    """Run a git command in a repo (status, log, diff, add, commit, pull, push, clone, branch, checkout, stash...).

    Args:
        args: The git arguments, e.g. 'status', 'commit -m "fix typo"', 'checkout -b dev'.
        path: The repository folder (or where to clone into).
    """
    if not shutil.which("git"):
        return {"error": "git isn't installed or isn't on PATH."}
    parts = shlex.split(args)
    if not parts or parts[0] not in _GIT_OK:
        return {"error": f"I only run these git commands: {', '.join(sorted(_GIT_OK))}."}
    bad = [p for p in parts[1:] if any(p == b or p.startswith(b + "=") for b in _GIT_BLOCKED) or "ext::" in p]
    if bad and not (parts[0] == "push" and bad == ["-u"]) and not (parts[0] == "switch" and bad == ["-c"]):
        return {"error": f"I don't use the git option {bad[0]}."}
    folder = _resolve(path)
    res = subprocess.run(["git", "-c", "core.fsmonitor=false", *parts], cwd=str(folder), capture_output=True, text=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = (res.stdout + res.stderr).strip()
    return {"ok": res.returncode == 0, "output": out[:4000] or "(done, no output)"}


def _is_write_sql(query: str) -> bool:
    words = re.findall(r"[a-z]+", query.lower())
    return not words or words[0] not in ("select", "with", "explain", "pragma") or (words[0] == "with" and bool({"insert", "update", "delete", "replace"} & set(words)))


@tool(confirm=lambda a: (f"Run a write query on {a['database']}?\n{a['query'][:200]}" if _is_write_sql(a.get("query", "")) else None),
      category="code", timeout=60)
def run_sql(database: str, query: str) -> dict:
    """Query a SQLite database file (.db/.sqlite). Reads need no confirmation; writes ask first.

    Args:
        database: Path to the .db / .sqlite file.
        query: One SQL statement.
    """
    db = _resolve(database)
    if not db.is_file():
        return {"error": f"No database at '{db}'."}
    try:
        con = sqlite3.connect(db.as_uri() + ("" if _is_write_sql(query) else "?mode=ro"), uri=True)      # reads can't change anything
        con.row_factory = sqlite3.Row
        cur = con.execute(query)
        if _is_write_sql(query):
            con.commit()
            return {"ok": True, "rows_changed": cur.rowcount}
        rows = [dict(r) for r in cur.fetchmany(100)]
        return {"columns": [d[0] for d in cur.description or []], "rows": rows, "shown": len(rows)}
    except sqlite3.Error as exc:
        return {"error": f"SQL error: {exc}"}
    finally:
        try:
            con.close()
        except Exception:
            pass
