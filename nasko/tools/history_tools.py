"""Remember old chats: search what was said before, and recap recent conversations."""
from __future__ import annotations

from .. import memory
from .registry import tool


@tool(category="memory")
def search_past_chats(query: str, limit: int = 6, days: int = 0) -> dict:
    """Search everything you and the user ever said to each other. Use it when they say 'remember when...',
    'what did I tell you about...', 'what did we decide...', or ask about an earlier conversation.

    Args:
        query: Words to look for, e.g. 'trip to Varna' or 'dentist'.
        limit: Max matches to return.
        days: Only look at the last N days (0 = all time).
    """
    hits = memory.search_history(query, limit=max(1, min(15, limit)), days=days or None)
    if not hits:
        return {"matches": [], "note": f"Nothing in my chat history matches '{query}'."}
    return {"matches": [{"when": h["when"], "conversation": h["lines"]} for h in hits]}


@tool(category="memory")
def recent_chats(hours: float = 24, summaries_only: bool = False) -> dict:
    """Recap what was talked about recently: summaries of earlier conversations plus the latest lines.

    Args:
        hours: How far back to look for raw lines.
        summaries_only: Return only the short summaries.
    """
    out: dict = {"summaries": memory.recent_summaries(8)}
    if not summaries_only:
        rows = memory.turns_since(max(0.1, hours))[-30:]
        out["lines"] = [f"[{memory.when(r['ts'])}] {r['role']}: {r['text'][:240]}" for r in rows]
    return out


@tool(confirm=lambda a: "Erase ALL saved chat history and summaries? This can't be undone.", category="memory")
def forget_chat_history() -> str:
    """Erase the whole saved chat history and its summaries (facts and notes are kept)."""
    return f"Erased {memory.clear_history()} saved chat lines."
