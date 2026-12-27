"""Time, maths, timers, notes, memory and clipboard."""
from __future__ import annotations

import ast
import math
import operator
import secrets
import string
import threading
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import memory, popups
from ..events import bus
from .registry import tool

# ----------------------------------------------------------------------- time

@tool(category="utility")
def get_datetime(timezone: str = "") -> str:
    """Get the current date and time, optionally in another timezone like Asia/Tokyo or America/New_York.

    Args:
        timezone: IANA timezone name. Leave empty for the local time.
    """
    try:
        now = datetime.now(ZoneInfo(timezone)) if timezone else datetime.now().astimezone()
    except Exception:
        return f"Unknown timezone '{timezone}'."
    return now.strftime("%A, %d %B %Y, %H:%M") + (f" ({timezone})" if timezone else "")


# ------------------------------------------------------------------ calculator

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log, "log10": math.log10,
          "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil, "factorial": math.factorial}
_CONSTS = {"pi": math.pi, "e": math.e}


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        if isinstance(node.op, ast.Pow) and abs(_eval(node.right)) > 1000:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("unsupported expression")


@tool(category="utility")
def calculate(expression: str) -> str:
    """Do maths. Supports + - * / ** %, sqrt, sin, cos, log, pi and more. Use for any calculation.

    Args:
        expression: e.g. '(12.5 * 8) / 3' or 'sqrt(144) + 2**5'.
    """
    try:
        cleaned = expression.replace("^", "**").replace("\u00d7", "*").replace("\u00f7", "/")
        value = _eval(ast.parse(cleaned, mode="eval").body)
    except Exception as exc:
        return f"Couldn't calculate that ({exc})."
    return f"{expression} = {round(value, 10):g}" if isinstance(value, float) else f"{expression} = {value}"


@tool(category="utility")
def generate_password(length: int = 16, symbols: bool = True) -> str:
    """Generate a strong random password (it is shown on screen, not spoken).

    Args:
        length: Password length, 8 to 64.
        symbols: Include symbols.
    """
    alphabet = string.ascii_letters + string.digits + ("!@#$%^&*-_=+" if symbols else "")
    pw = "".join(secrets.choice(alphabet) for _ in range(max(8, min(64, length))))
    bus.emit("toast", text=f"Password: {pw}", sticky=True)
    return "Generated a password and put it on the screen. Don't read it aloud."


# ---------------------------------------------------------------------- timers

_TIMERS: dict[str, dict] = {}
_TLOCK = threading.Lock()


def _publish_timers() -> None:
    with _TLOCK:
        items = [{"id": k, "label": v["label"], "ends_at": v["ends_at"]} for k, v in _TIMERS.items()]
    bus.emit("timers", timers=sorted(items, key=lambda t: t["ends_at"]))


def _fire(tid: str) -> None:
    with _TLOCK:
        info = _TIMERS.pop(tid, None)
    if info:
        bus.emit("timer_done", label=info["label"])
        popups.show("Timer finished", info["label"], kind="alert")
        _publish_timers()


@tool(category="utility")
def set_timer(seconds: int, label: str = "Timer") -> str:
    """Start a countdown timer or reminder. Nasko will speak up when it ends.

    Args:
        seconds: Duration in seconds (convert minutes and hours yourself).
        label: What the timer is for, e.g. 'pasta' or 'call mom'.
    """
    seconds = max(1, int(seconds))
    tid = uuid.uuid4().hex[:6]
    handle = threading.Timer(seconds, _fire, args=(tid,))
    handle.daemon = True
    with _TLOCK:
        _TIMERS[tid] = {"label": label, "ends_at": time.time() + seconds, "handle": handle}
    handle.start()
    _publish_timers()
    mins, secs = divmod(seconds, 60)
    return f"Timer '{label}' set for {f'{mins} min ' if mins else ''}{f'{secs} s' if secs or not mins else ''}.".replace("  ", " ")


@tool(category="utility")
def list_timers() -> dict:
    """List the active timers and how long is left on each."""
    with _TLOCK:
        return {"timers": [f"{v['label']}: {max(0, int(v['ends_at'] - time.time()))} s left" for v in _TIMERS.values()]}


@tool(category="utility")
def cancel_timer(label: str = "") -> str:
    """Cancel a timer by its label, or all timers if no label is given.

    Args:
        label: Timer label, or empty to cancel all.
    """
    with _TLOCK:
        ids = [k for k, v in _TIMERS.items() if not label or label.lower() in v["label"].lower()]
        for k in ids:
            _TIMERS.pop(k)["handle"].cancel()
    _publish_timers()
    return f"Cancelled {len(ids)} timer(s)."


# ----------------------------------------------------------------- notes/memory

@tool(category="memory")
def remember(fact: str) -> str:
    """Save something about the user to long-term memory (preferences, people, routines, important facts).

    Args:
        fact: A short, clear sentence, e.g. 'The user's sister is called Mia.'
    """
    return "Saved." if memory.add_fact(fact) else "I already knew that."


@tool(category="memory")
def recall(query: str = "") -> dict:
    """Look up what you remember about the user.

    Args:
        query: Topic to search for, or empty for everything.
    """
    return {"facts": memory.search_facts(query)[:25]}


@tool(confirm=lambda a: f"Forget everything about '{a['query']}'?", category="memory")
def forget(query: str) -> str:
    """Remove remembered facts that contain the given text.

    Args:
        query: Text to match in remembered facts.
    """
    return f"Forgot {memory.forget_fact(query)} fact(s)."


@tool(category="memory")
def add_note(text: str) -> str:
    """Jot down a quick note or to-do item.

    Args:
        text: The note.
    """
    memory.add_note(text)
    return "Noted."


@tool(category="memory")
def read_notes(limit: int = 10) -> dict:
    """Read back the most recent notes.

    Args:
        limit: How many notes.
    """
    return {"notes": [f"{datetime.fromtimestamp(n['ts']):%d %b %H:%M} - {n['text']}" for n in memory.get_notes(limit)]}


@tool(confirm=True, category="memory")
def clear_notes() -> str:
    """Delete all saved notes."""
    return f"Deleted {memory.clear_notes()} note(s)."


# ------------------------------------------------------------------- clipboard

@tool(category="utility")
def read_clipboard() -> dict:
    """Read the text currently on the clipboard."""
    import pyperclip

    return {"clipboard": pyperclip.paste()[:3000]}


@tool(category="utility")
def copy_to_clipboard(text: str) -> str:
    """Put text on the clipboard so the user can paste it.

    Args:
        text: Text to copy.
    """
    import pyperclip

    pyperclip.copy(text)
    return "Copied to the clipboard."
