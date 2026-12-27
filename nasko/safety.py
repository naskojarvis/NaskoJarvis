"""Asks the user (in the UI) before Nasko does something risky."""
from __future__ import annotations

import asyncio
import uuid
from typing import Awaitable, Callable

from . import popups

SendJson = Callable[[dict], Awaitable[None]]


class Confirmer:
    def __init__(self, send_json: SendJson) -> None:
        self._send = send_json
        self._pending: dict[str, asyncio.Future] = {}

    async def ask(self, text: str, timeout: float = 45.0) -> bool:
        cid = uuid.uuid4().hex[:8]
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[cid] = fut
        popups.waiting(cid, True)
        await self._send({"type": "confirm", "id": cid, "text": text, "timeout": int(timeout)})
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return False
        finally:
            await self._send({"type": "confirm_close", "id": cid})
            self._pending.pop(cid, None)
            popups.waiting(cid, False)

    def reply(self, cid: str, ok: bool) -> None:
        fut = self._pending.get(cid)
        if fut and not fut.done():
            fut.set_result(bool(ok))

    def deny_all(self) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_result(False)
