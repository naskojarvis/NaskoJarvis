"""Asks the browser for a webcam photo and waits for it."""
from __future__ import annotations

import asyncio
import base64
import uuid

from .events import bus

_pending: dict[str, asyncio.Future] = {}


async def capture(timeout: float = 20.0) -> bytes:
    rid = uuid.uuid4().hex[:8]
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    _pending[rid] = fut
    bus.emit("camera_request", id=rid)
    try:
        return await asyncio.wait_for(fut, timeout)
    except asyncio.TimeoutError:
        raise RuntimeError("The camera didn't respond. Is the Nasko window open and the camera allowed?")
    finally:
        _pending.pop(rid, None)


def deliver(rid: str, data_url: str) -> None:
    fut = _pending.get(rid)
    if not fut or fut.done():
        return
    if not data_url:
        fut.set_exception(RuntimeError("The browser couldn't open the camera (blocked or in use)."))
        return
    fut.set_result(base64.b64decode(data_url.split(",", 1)[-1]))
