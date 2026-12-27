"""Typed messages while Nasko isn't in a voice session: instant commands first, then the text brain."""
from __future__ import annotations

from typing import Awaitable, Callable

from . import brain, instant, memory

Confirm = Callable[[str], Awaitable[bool]]


async def answer(text: str, confirm: Confirm | None, src: str = "text", short: bool = False) -> tuple[str, bool]:
    """(answer, was it instant)"""
    memory.log_turn("user", text, src=src)
    quick = await instant.run(text, confirm)
    if quick:
        memory.log_turn("nasko", quick["text"], src=src)
        return quick["text"], True
    before = "\n".join(f"{r['role']}: {r['text'][:300]}" for r in memory.recent_turns(9)[:-1])
    extra = ("\n\nYou're chatting in writing now. Answer the user directly and naturally" + (" in 1-3 short sentences" if short else ", briefly unless they want detail") +
             f", in their language. Plain text.\nEarlier lines, for reference only:\n{before}")
    _, out = await brain.run_task(text, confirm, extra)
    memory.log_turn("nasko", out, src=src)
    return out, False
