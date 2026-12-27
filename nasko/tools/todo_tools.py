"""To-do list, and removing single notes."""
from __future__ import annotations

import time

from .. import growth, memory
from ..events import bus
from ..store import JsonList
from .registry import tool

TODOS = JsonList("todos.json")


def _changed(what: str) -> None:
    bus.emit("data_changed", what=what)


def finish(todo: dict) -> None:
    TODOS.update(todo["id"], done=True)
    growth.add(10, todo["text"])


def _match(items: list[dict], query: str) -> list[dict]:
    q = query.lower().strip()
    exact = [i for i in items if i["id"] == q or i["text"].lower() == q]
    return exact or ([i for i in items if q in i["text"].lower()] if q else [])


@tool(category="todo")
def add_todo(text: str, due: str = "") -> str:
    """Add something to the to-do list.

    Args:
        text: What needs doing.
        due: Optional due date 'YYYY-MM-DD'.
    """
    TODOS.add({"text": text.strip(), "due": due.strip(), "done": False, "ts": time.time()})
    _changed("todos")
    return f"Added to your to-do list: {text.strip()}"


@tool(category="todo")
def list_todos(include_done: bool = False) -> dict:
    """Read the to-do list.

    Args:
        include_done: Also show finished items.
    """
    return {"todos": [{k: t[k] for k in ("id", "text", "due", "done")} for t in TODOS.all() if include_done or not t["done"]]}


@tool(category="todo")
def complete_todo(item: str) -> str:
    """Tick off a to-do.

    Args:
        item: Its id, or words from it.
    """
    hits = _match([t for t in TODOS.all() if not t["done"]], item)
    if len(hits) != 1:
        return "Nothing open matches that." if not hits else "Which one? " + "; ".join(t["text"] for t in hits[:6])
    finish(hits[0])
    _changed("todos")
    return f"Ticked off: {hits[0]['text']}"


@tool(category="memory")
def delete_note(text: str) -> str:
    """Delete one saved note (not all of them).

    Args:
        text: Words from the note.
    """
    notes = memory.get_notes(10_000)
    q = text.lower().strip()
    hits = [n for n in notes if q and q in n["text"].lower()]
    if len(hits) != 1:
        return "No note matches that." if not hits else "Which one? " + "; ".join(n["text"][:60] for n in hits[:6])
    memory.remove_note(hits[0]["ts"])
    _changed("notes")
    return f"Deleted the note: {hits[0]['text'][:80]}"
