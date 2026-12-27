"""Nasko looks after himself: his Gemini usage, and repairing tools that failed."""
from __future__ import annotations

import inspect
import json
import re
import sys
import time

from .. import config, llm, problems, usage
from .common import quiet
from .registry import REGISTRY, tool


@tool(category="app")
def gemini_usage() -> dict:
    """How much Nasko used Gemini today and this week, per model, and whether a limit was hit."""
    rows, out = usage.today(), []
    for m, r in rows.items():
        out.append(f"{m}: {r['calls']} requests, {(r['in'] + r['out']) / 1000:.0f}k tokens" + (f", limit reached at {time.strftime('%H:%M', time.localtime(r['limit_at']))}" if r.get("limit") else ""))
    return {"today": out or ["nothing yet"], "requests_per_day": usage.history(7), "note": "Google doesn't tell me how much of the free limit is left. The exact limits are in AI Studio."}


def _package(error: str) -> str:
    m = re.search(r"No module named '([\w.]+)'", error)
    if not m:
        return ""
    known = {"PIL": "pillow", "cv2": "", "bs4": "beautifulsoup4", "docx": "python-docx", "pymupdf": "pymupdf", "google": "google-genai", "zxingcpp": "zxing-cpp", "win32api": "pywin32"}
    name = m[1].split(".")[0]
    want = known.get(name, name)
    ours = "\n".join((config.ROOT / f).read_text(encoding="utf-8") for f in ("requirements.txt", "requirements-extra.txt")).lower()
    return want if want and re.search(rf"^{re.escape(want.lower())}\b", ours, re.M) else ""         # only what Nasko's own lists name


def _last(name: str) -> dict | None:
    return next((p for p in reversed(problems.LOG.all()) if not name or name.lower().replace(" ", "_") in p["tool"]), None)


def _ask_fix(a: dict) -> str | None:
    if a.get("action") != "fix":
        return None
    p = _last(a.get("name", ""))
    pkg = _package(p["error"]) if p else ""
    return f"Install the missing library '{pkg}' for Nasko?" if pkg else None


@tool(confirm=_ask_fix, category="app", timeout=300)
def self_repair(action: str = "list", name: str = "") -> dict:
    """When one of Nasko's tools failed: what went wrong, why, and what helps.

    Args:
        action: list (recent problems), explain, fix or clear.
        name: The tool, or empty for the last problem.
    """
    if action == "clear":
        problems.LOG.save([])
        return {"result": "Cleared."}
    if action == "list":
        return {"problems": [f"{time.strftime('%d %b %H:%M', time.localtime(p['ts']))} {p['tool']}: {p['error'][:160]}" for p in problems.LOG.all()[-12:]] or ["No problems. Everything worked."]}
    p = _last(name)
    if not p:
        return {"result": "I have no problem saved for that."}
    pkg = _package(p["error"])
    if action == "fix" and pkg:
        res = quiet([sys.executable, "-m", "pip", "install", "--only-binary", ":all:", pkg], 280)
        return {"result": f"Installed {pkg}. Restart me and try again."} if not res.returncode else {"error": (res.stderr.strip().splitlines() or ["pip failed"])[-1][:200]}
    t, code = REGISTRY.get(p["tool"]), ""
    if t:
        try:
            code = inspect.getsource(t.func)[:6000]
        except (OSError, TypeError):
            pass
    raw = llm.ask("A tool of a voice assistant failed. Explain it for a non-programmer. JSON: {\"cause\": \"one sentence\", \"try_this\": [\"step the user can do\"], \"bug_in_the_code\": true or false, "
                  f"\"code_fix\": \"short, only if it is a bug\"}}\n\nTool: {p['tool']}\nArguments: {p['args']}\nError: {p['error']}\nWhere: {p['where']}\nSystem: {config.SYSTEM}\n\nCode:\n{code}", json_mode=True)
    try:
        out = json.loads(raw)
    except ValueError:
        out = {"cause": raw[:400]}
    if t and t.category == "my own tools" and out.get("bug_in_the_code"):
        out["next"] = f"It's one of my own tools. Offer to improve it: make_tool with name '{p['tool']}' and this fix as 'change'."
    elif pkg:
        out["next"] = f"The library {pkg} is missing. Offer self_repair with action 'fix'."
    return {"tool": p["tool"], "error": p["error"], **out}
