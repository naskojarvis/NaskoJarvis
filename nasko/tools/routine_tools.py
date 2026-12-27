"""Routines, the daily briefing, and multi-step tasks."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

from .. import config, memory
from .registry import REGISTRY, run_tool, tool
from . import system_tools, util_tools, web_tools

_FILE = config.DATA_DIR / "routines.json"

_DEFAULTS = {
    "work mode": {"description": "Open the work apps and play focus music.", "steps": [
        {"tool": "set_volume", "args": {"level": 25}},
        {"tool": "open_app", "args": {"name": "vscode"}},
        {"tool": "open_app", "args": {"name": "chrome"}},
        {"tool": "play_youtube", "args": {"query": "lofi hip hop focus music"}}]},
    "movie night": {"description": "Dim the room and set the volume.", "steps": [
        {"tool": "set_volume", "args": {"level": 55}},
        {"tool": "show_desktop", "args": {}}]},
    "goodnight": {"description": "Turn everything quiet and lock the PC.", "steps": [
        {"tool": "set_volume", "args": {"level": 0}},
        {"tool": "power_action", "args": {"action": "lock"}}]},
}


def _load() -> dict:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _FILE.write_text(json.dumps(_DEFAULTS, indent=2), encoding="utf-8")
        return dict(_DEFAULTS)


@tool(category="routines")
def list_routines() -> dict:
    """List the saved routines (named sequences of actions)."""
    return {"routines": [f"{n}: {r.get('description', '')}" for n, r in _load().items()]}


@tool(category="routines", timeout=180)
async def run_routine(name: str) -> dict:
    """Run a saved routine by name, e.g. 'work mode' or 'goodnight'.

    Args:
        name: Routine name.
    """
    routines = _load()
    key = name.lower().strip()
    match = key if key in routines else next((n for n in routines if key in n or n in key), None)
    if not match:
        return {"error": f"No routine called '{name}'. Known: {', '.join(routines)}"}
    log = []
    for step in routines[match]["steps"]:
        if "wait" in step:
            await asyncio.sleep(min(30, float(step["wait"])))
            continue
        if step.get("tool") == "run_routine":
            continue  # no loops
        res = await run_tool(step["tool"], step.get("args", {}))
        log.append(f"{step['tool']}: {str(res.get('error') or next(iter(res.values()), 'ok'))[:80]}")
    return {"routine": match, "steps_run": len(log), "log": log}


@tool(category="routines")
def save_routine(name: str, steps_json: str, description: str = "") -> str:
    """Create or replace a routine. steps_json is a JSON list like
    [{"tool":"open_app","args":{"name":"chrome"}},{"wait":2},{"tool":"set_volume","args":{"level":30}}].

    Args:
        name: Routine name.
        steps_json: JSON list of steps, each with a tool name and args (or a wait in seconds).
        description: One-line description.
    """
    steps = json.loads(steps_json)
    bad = [s.get("tool") for s in steps if "tool" in s and s["tool"] not in REGISTRY]
    if bad:
        return f"Unknown tools in steps: {bad}"
    routines = _load()
    routines[name.lower().strip()] = {"description": description, "steps": steps}
    _FILE.write_text(json.dumps(routines, indent=2), encoding="utf-8")
    return f"Routine '{name}' saved with {len(steps)} steps."


@tool(confirm=lambda a: f"Delete the routine '{a['name']}'?", category="routines")
def delete_routine(name: str) -> str:
    """Delete a saved routine.

    Args:
        name: Routine name.
    """
    routines = _load()
    if routines.pop(name.lower().strip(), None) is None:
        return "No such routine."
    _FILE.write_text(json.dumps(routines, indent=2), encoding="utf-8")
    return "Deleted."


@tool(category="routines", timeout=90)
async def daily_briefing() -> dict:
    """Gather everything for a 'good morning' briefing: time, weather, news, calendar, email count, timers, notes, battery."""
    async def safe(fn, *a):
        try:
            return await asyncio.to_thread(fn, *a)
        except Exception as exc:
            return {"unavailable": str(exc)[:100]}

    from . import calendar_tools, gmail_tools

    weather, news, agenda, mail, sysinfo = await asyncio.gather(
        safe(web_tools.get_weather, ""), safe(web_tools.news_search, "top headlines today", 4),
        safe(calendar_tools.calendar_agenda, 1), safe(gmail_tools.gmail_unread, 5), safe(system_tools.system_info))
    return {
        "now": datetime.now().strftime("%A %d %B, %H:%M"),
        "weather": weather, "headlines": news, "calendar_today": agenda, "unread_email": mail,
        "timers": util_tools.list_timers(), "recent_notes": [n["text"] for n in memory.get_notes(3)],
        "battery": {k: v for k, v in sysinfo.items() if "battery" in k or k == "charging"} if isinstance(sysinfo, dict) else {},
        "hint": "Summarise in 4-5 spoken sentences. Skip anything marked unavailable.",
    }
