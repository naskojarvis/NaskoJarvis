"""The last ten minutes of the screen, only in memory, so "what was that error a minute ago?" can be answered.

It only runs while watching is on (the red sign), skips the same things as watching does, never writes a picture to disk and forgets everything older
than ten minutes. Pictures leave this PC only when the user asks about them.
"""
from __future__ import annotations

import threading
import time
from collections import deque

from . import guard, light, proactive, screenwatch

KEEP, EVERY = 600, 6
_frames: deque = deque(maxlen=110)          # (time, jpeg, window title)
_state: dict = {"thread": None}
_lock = threading.Lock()


def boot() -> None:
    if not _state["thread"]:
        _state["thread"] = threading.Thread(target=_loop, daemon=True)
        _state["thread"].start()


def clear() -> None:
    with _lock:
        _frames.clear()


def frames() -> list[tuple[float, bytes, str]]:
    with _lock:
        while _frames and time.time() - _frames[0][0] > KEEP:
            _frames.popleft()
        return list(_frames)


def step(last: bytes) -> bytes:
    """One look. Returns the small grey copy for comparing."""
    frames()                                # forgets what is too old
    if not screenwatch.is_on():
        clear()
        return b""
    if proactive.idle_seconds() > 120 or screenwatch.private(True):
        return last
    title = guard.active_window()["title"]
    if guard.is_own_window(title):
        return last
    jpeg, tiny = screenwatch.grab(True)
    if screenwatch.private(True):           # it changed while the picture was taken
        return last
    if screenwatch.difference(tiny, last) > 1.2:
        with _lock:
            _frames.append((time.time(), jpeg, title[:120]))
        return tiny
    return last


def _loop() -> None:
    last = b""
    while True:
        began = time.time()
        try:
            last = step(last)
        except Exception:
            pass
        time.sleep(max(1.0, (EVERY * 2.5 if light.on() or guard.fullscreen_app() else EVERY) - (time.time() - began)))


def choose(minutes: float, n: int = 14) -> list[tuple[float, bytes, str]]:
    """A handful of pictures from the last minutes, the newest ones closer together."""
    rows = [f for f in frames() if time.time() - f[0] <= minutes * 60]
    if len(rows) <= n:
        return rows
    late = rows[-n // 2:]
    early = rows[:len(rows) - len(late)]
    step_ = len(early) / (n - len(late))
    return [early[int(i * step_)] for i in range(n - len(late))] + late
