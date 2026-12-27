"""Where Nasko plays: on the user's screen with their keyboard, or in a hidden browser of his own that disturbs nobody."""
from __future__ import annotations

import io
import queue
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

from . import gameinput as gi, guard, playmate as pm, popups, screenwatch


class Screen:
    """The game in front, on the user's own screen."""

    own = False

    def __init__(self) -> None:
        self.home = guard.active_window()
        self.game = pm.game_name(self.home)
        self.hands: gi.Hands | None = None

    def __enter__(self) -> "Screen":
        self.hands = gi.Hands(pm.STOP_KEY).__enter__()
        return self

    def __exit__(self, *a) -> None:
        if self.hands:
            self.hands.__exit__(*a)
        gi.release_all()

    def stopped(self) -> bool:
        return bool(self.hands and self.hands.stop.is_set())

    def here(self) -> bool:
        w = guard.active_window()
        return w["app"] == self.home["app"] and (w["app"] != "" or w["title"] == self.home["title"])

    def blocked(self) -> str:
        """Why his hands have to rest right now."""
        if self.hands and self.hands.busy(1.8):
            return "you are playing"
        if not self.here():
            return "another window is in front"
        return "a question is open" if popups.confirmation_open() else ""

    def forbidden(self) -> str:
        return gi.online_game()

    def private(self) -> bool:
        return screenwatch.private()

    def picture(self):
        return pm._picture()

    def tiny(self) -> bytes:
        from PIL import ImageGrab

        box = screenwatch._front_box()
        if box:                                 # the middle of the game, without the edges where clocks and bars move
            l, t, r, b = box
            box = (l + (r - l) // 6, t + (b - t) // 6, r - (r - l) // 6, b - (b - t) // 6)
        return ImageGrab.grab(bbox=box).resize((40, 24)).convert("L").tobytes()

    def key(self, name: str, down: bool) -> None:
        gi.key(name, down)

    def act(self, a: dict, check, box, scale: float) -> None:
        pm.perform_open(a, check, box, scale)

    def let_go(self) -> None:
        gi.release_all()

    def flow(self, on: bool) -> None:
        """The user's games don't wait for him."""


_NAMES = {"space": " ", "enter": "Enter", "tab": "Tab", "esc": "Escape", "escape": "Escape", "shift": "Shift", "ctrl": "Control", "control": "Control", "up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft",
          "right": "ArrowRight", "backspace": "Backspace", "home": "Home", "end": "End", "pageup": "PageUp", "pagedown": "PageDown"}


class Browser:
    """A hidden browser with one page. It plays games Nasko built himself, or a page the user names, and never leaves that site."""

    own = True

    def __init__(self, target: str | Path, name: str = "", size: tuple[int, int] = (960, 600)) -> None:
        self.target = str(target) if str(target).startswith(("http://", "https://")) else Path(target).resolve().as_uri()
        self.game, self.size = name or "a game in my browser", size
        self.errors: list[str] = []
        self._jobs: queue.Queue = queue.Queue()
        self._ready, self._gone, self._why = threading.Event(), threading.Event(), ""
        self._down: set[str] = set()
        self._runs = True

    def __enter__(self) -> "Browser":
        threading.Thread(target=self._life, daemon=True).start()
        if not self._ready.wait(60) or self._why:
            raise RuntimeError(self._why or "My browser didn't open.")
        return self

    def __exit__(self, *a) -> None:
        self._gone.set()
        self._jobs.put(None)

    def _life(self) -> None:
        """Playwright belongs to the thread that started it, so everything happens in here."""
        from playwright.sync_api import sync_playwright

        from .webtest import browser

        try:
            with sync_playwright() as pw:
                chrome = browser(pw)
                try:
                    page = chrome.new_page(viewport={"width": self.size[0], "height": self.size[1]})
                    home = urlparse(self.target).hostname
                    page.clock.install()
                    page.route("**/*", lambda r: r.abort() if guard.is_own_server(r.request.url) or (r.request.is_navigation_request() and r.request.frame == page.main_frame and urlparse(r.request.url).hostname != home) else r.continue_())
                    page.on("pageerror", lambda e: self.errors.append(str(e)[:240]))
                    page.on("dialog", lambda d: d.accept())
                    page.context.on("page", lambda p: p.close() if p != page else None)
                    page.goto(self.target, timeout=30_000, wait_until="load")
                    page.wait_for_timeout(500)
                    self._ready.set()
                    while not self._gone.is_set():
                        job = self._jobs.get()
                        if job is None:
                            break
                        fn, box = job
                        try:
                            box["out"] = fn(page)
                        except Exception as exc:
                            box["bad"] = exc
                        box["done"].set()
                finally:
                    chrome.close()
        except Exception as exc:
            self._why = str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__
            self._ready.set()
        self._gone.set()

    def ask(self, fn, seconds: float = 15):
        if self._gone.is_set():
            raise RuntimeError("My browser is closed.")
        box: dict = {"done": threading.Event()}
        self._jobs.put((fn, box))
        if not box["done"].wait(seconds):
            raise RuntimeError("My browser doesn't answer.")
        if "bad" in box:
            raise box["bad"]
        return box.get("out")

    # the same things the screen can do

    def stopped(self) -> bool:
        return self._gone.is_set()

    def here(self) -> bool:
        return True

    def blocked(self) -> str:
        return ""

    def forbidden(self) -> str:
        return ""

    def private(self) -> bool:
        return False

    def picture(self):
        return self.ask(lambda p: p.screenshot(type="jpeg", quality=72)), self.size, (0, 0, *self.size), 1.0

    def tiny(self) -> bytes:
        from PIL import Image

        img = Image.open(io.BytesIO(self.ask(lambda p: p.screenshot(type="jpeg", quality=40))))
        w, h = img.size
        return img.crop((w // 6, h // 6, w - w // 6, h - h // 6)).resize((40, 24)).convert("L").tobytes()

    def key(self, name: str, down: bool) -> None:
        k = _NAMES.get(name, name)
        (self._down.add if down else self._down.discard)(name)
        self.ask(lambda p: p.keyboard.down(k) if down else p.keyboard.up(k))

    def act(self, a: dict, check, box, scale: float) -> None:
        def rest(seconds: float) -> None:
            end = time.time() + seconds
            while time.time() < end:
                check()
                time.sleep(0.03)

        check()
        if a["do"] == "click":
            x, y = max(0, min(self.size[0] - 1, a["x"])), max(0, min(self.size[1] - 1, a["y"]))
            self.ask(lambda p: p.mouse.click(x, y, delay=50))
        elif a["do"] == "mouse":
            self.ask(lambda p: p.mouse.down(button=a["button"]))
            try:
                rest(a["hold"])
            finally:
                self.ask(lambda p: p.mouse.up(button=a["button"]))
        elif a["do"] == "wheel":
            self.ask(lambda p: p.mouse.wheel(0, -120 * a["n"]))
        elif a["do"] == "turn":
            x, y = self.size[0] / 2, self.size[1] / 2
            self.ask(lambda p: (p.mouse.move(x, y), p.mouse.move(max(0, min(self.size[0], x + a["x"])), max(0, min(self.size[1], y + a["y"])), steps=6)))
        else:
            rest(a["hold"])

    def flow(self, on: bool) -> None:
        """Let the game's clock run, or stop it while he thinks."""
        if on == self._runs:
            return
        self._runs = on
        self.ask(lambda p: p.clock.resume() if on else p.clock.pause_at(p.evaluate("Date.now()") / 1000 + 0.03))

    def let_go(self) -> None:
        for k in list(self._down):
            try:
                self.key(k, False)
            except Exception:
                self._down.discard(k)
