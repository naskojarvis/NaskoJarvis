"""Tiny thread-safe event bus so background threads (timers) can reach the UI."""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

Handler = Callable[[dict], Awaitable[None]]


class EventBus:
    def __init__(self) -> None:
        self._subs: set[Handler] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, handler: Handler) -> Callable[[], None]:
        self._subs.add(handler)
        return lambda: self._subs.discard(handler)

    def emit(self, type_: str, **data: Any) -> None:
        """Safe to call from any thread."""
        if not self._loop:
            return
        event = {"type": type_, **data}
        try:
            self._loop.call_soon_threadsafe(self._dispatch, event)
        except RuntimeError:
            pass  # loop already closed (shutdown): a dropped UI event is harmless

    def _dispatch(self, event: dict) -> None:
        for handler in list(self._subs):
            asyncio.ensure_future(handler(event))


bus = EventBus()
