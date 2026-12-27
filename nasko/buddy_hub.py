"""Connects the desktop buddy (a separate small process, nasko/buddy.py) to the rest of Nasko."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import signal
import subprocess
import sys
import time
import uuid

from . import config, popups
from .events import bus

log = logging.getLogger("nasko.buddy")
_STATES = {"offline": "asleep", "standby": "asleep", "connecting": "thinking"}


class Hub:
    def __init__(self) -> None:
        self._conns: set = set()
        self._key = ""          # only the character this server started may stay; one left over from an earlier run is sent away
        self._pending: dict[str, asyncio.Future] = {}
        self._proc: subprocess.Popen | None = None
        self.state = "asleep"
        self.focus = False

    # ---------------------------------------------------------------- process

    def connected(self) -> bool:
        return bool(self._conns)

    def launch(self) -> bool:
        """Start the character unless he's already there."""
        if self._proc and self._proc.poll() is None:
            return False
        self.dismiss()
        self._key = uuid.uuid4().hex
        logfile = (config.DATA_DIR / "buddy.log").open("w", encoding="utf-8")
        self._proc = subprocess.Popen([sys.executable, "-m", "nasko.buddy"], cwd=str(config.ROOT), stdin=subprocess.DEVNULL,
                                      env={**os.environ, "NASKO_BUDDY_KEY": self._key},
                                      stdout=logfile, stderr=logfile, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True

    def dismiss(self) -> None:
        self.send({"type": "quit"})

    # ---------------------------------------------------------------- server -> buddy

    def send(self, msg: dict) -> None:
        """Safe from any thread."""
        loop = bus._loop
        if self._conns and loop:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._broadcast(msg)))

    async def _broadcast(self, msg: dict) -> None:
        for ws in list(self._conns):
            with contextlib.suppress(Exception):
                await ws.send_text(json.dumps(msg, default=str))

    def set_state(self, state: str) -> None:
        self.state = _STATES.get(state, state)
        self.send({"type": "state", "state": self.state})

    def from_session(self, m: dict) -> None:
        """Everything a voice session tells its window, boiled down for the character."""
        kind = m.get("type")
        if kind == "status" and m["state"] == "offline":
            self.set_state("offline")
        elif kind == "transcript" and m.get("role") == "nasko":
            self.send({"type": "speech", "text": m["text"]})
        elif kind in ("turn_end", "interrupted", "confirm_close"):
            self.send({"type": kind, "id": m.get("id")})
        elif kind == "confirm":
            self.send({"type": "confirm", "id": m["id"], "text": m["text"]})
        elif kind == "tool" and m.get("status") == "running":
            self.send({"type": "tool", "name": str(m.get("name", "")).replace("_", " ")})
        elif kind == "error":
            self.send({"type": "bubble", "text": m.get("text", ""), "mood": "error"})

    async def on_bus(self, e: dict) -> None:
        kind = e["type"]
        if kind == "tool" and e.get("status") == "running":
            self.send({"type": "tool", "name": e["name"].replace("_", " ")})
        elif kind == "nudge":
            self.send({"type": "bubble", "text": e["text"], "mood": "happy" if e.get("kind") == "happy" else "alert"})
        elif kind == "buddy_say":
            self.send({"type": "bubble", "text": e["text"], "mood": "listening"})
        elif kind == "task_done":
            self.send({"type": "bubble", "text": ("Done: " if e["ok"] else "That failed: ") + str(e["result"])[:260], "mood": "happy" if e["ok"] else "error"})
        elif kind in ("alert", "reminder", "timer_done"):
            text = e.get("text") or f"Timer finished: {e.get('label', '')}"
            self.send({"type": "bubble", "text": (f"{e['title']}: " if e.get("title") else "") + text[:260], "mood": "alert"})
        elif kind == "focus":
            self.focus = e["on"]
            self.send({"type": "focus", "on": e["on"], "until": e.get("until", 0)})
        elif kind == "timers":              # he holds up a sign with the time left
            self.send({"type": "sign", "until": min((t["ends_at"] for t in e["timers"]), default=0)})
        elif kind == "watching":
            self.send({"type": "watching", "on": e["on"]})
        elif kind == "overlay":
            self.send({"type": "stats", "text": e["text"]})
        elif kind == "caption":
            self.send({"type": "caption", "text": e["text"], "seconds": e.get("seconds", 8)})
        elif kind == "build":               # he hammers away while something is being made
            self.send({"type": "bubble", "text": f"{e['title']}: {e['text']}", "mood": "happy" if e["done"] and e["ok"] else "tool", "seconds": 8})
        elif kind == "level":
            self.send({"type": "level", "text": e["text"]})

    async def ask(self, question: str, timeout: float) -> bool:
        """A yes/no from the user through his speech bubble. Silence means no."""
        cid = uuid.uuid4().hex[:8]
        fut = self._pending[cid] = asyncio.get_running_loop().create_future()
        popups.waiting(cid, True)
        self.send({"type": "confirm", "id": cid, "text": question})
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return False
        finally:
            self._pending.pop(cid, None)
            popups.waiting(cid, False)
            self.send({"type": "confirm_close", "id": cid})

    # ---------------------------------------------------------------- buddy -> server

    async def serve(self, ws, key: str = "") -> None:
        if self._key and key != self._key:
            with contextlib.suppress(Exception):
                await ws.send_text(json.dumps({"type": "quit"}))
                await asyncio.wait_for(ws.receive_text(), 5)        # stay until he has read it and closed
            return
        from . import screenwatch

        self._conns.add(ws)
        try:
            await ws.send_text(json.dumps({"type": "hello", "user": config.USER_NAME, "size": config.BUDDY_SIZE, "state": self.state, "focus": self.focus, "live": screenwatch.is_on()}))
            while True:
                await self._handle(json.loads(await ws.receive_text()))
        except Exception:       # closed, or sent nonsense: either way he's gone
            pass
        finally:
            self._conns.discard(ws)

    async def _handle(self, m: dict) -> None:
        from . import desktop

        kind, sessions = m.get("type"), popups.SESSIONS
        if kind == "confirm_reply":
            fut = self._pending.get(str(m.get("id")))
            if fut and not fut.done():
                fut.set_result(m.get("ok") is True)
            for s in sessions:
                s.confirmer.reply(str(m.get("id")), m.get("ok") is True)
        elif kind == "toggle":
            if sessions:
                await sessions[-1].send_json({"type": "buddy_toggle"})
            else:
                desktop.open_main(wake=True)
        elif kind == "open":
            desktop.open_main()
        elif kind == "app":
            desktop.open_app(str(m.get("app", "")))
        elif kind == "tool" and m.get("name") in ("watch_screen", "clip_that"):     # from his right-click menu
            asyncio.ensure_future(self._menu_tool(m["name"]))
        elif kind == "menu_pick":
            from . import magic

            asyncio.get_running_loop().run_in_executor(None, magic.picked, str(m.get("id")), str(m.get("choice")))
        elif kind == "quit_app":
            self.dismiss()
            asyncio.get_running_loop().call_later(0.4, signal.raise_signal, signal.SIGINT)
        elif kind == "text" and str(m.get("text", "")).strip():
            asyncio.ensure_future(self._typed(str(m["text"])[:2000]))

    async def _menu_tool(self, name: str) -> None:
        from . import screenwatch
        from .tools import run_tool

        args = {"action": "stop" if screenwatch.is_on() else "start"} if name == "watch_screen" else {}
        res = await run_tool(name, args, popups.ask_user)
        self.send({"type": "bubble", "text": str(res.get("result") or res.get("error"))[:260], "mood": "error" if "error" in res else "happy"})

    async def _typed(self, text: str) -> None:
        """The user typed to the character: the live session answers out loud, or the text brain in his bubble."""
        from . import chat, instant, memory

        awake = next((s for s in reversed(popups.SESSIONS) if s.bridge), None)
        if awake and not instant.parse(text):
            memory.log_turn("user", text, src="buddy")
            await awake.announce(text)
            return
        self.send({"type": "state", "state": "thinking"})
        try:
            answer, _ = await chat.answer(text, popups.ask_user, "buddy", short=True)
        except Exception as exc:
            log.warning("buddy chat: %s", exc)
            answer = "I couldn't do that. " + str(exc)[:120]
        self.send({"type": "state", "state": self.state})
        self.send({"type": "bubble", "text": answer[:600], "mood": "speaking", "seconds": min(40, 5 + len(answer) / 14), "ts": time.time()})


hub = Hub()
