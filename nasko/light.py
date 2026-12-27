"""Light mode: while a game is in front, Nasko makes himself small. Fewer screen pictures, no screen memory, lower priority, and unused memory goes back to the PC."""
from __future__ import annotations

import os
import re
import threading
import time

from . import config, guard
from .events import bus

GAMES = re.compile(r"minecraft|roblox|javaw\.exe|fortnite|valorant|cs2|gta|steam_app|unity|unreal|league of legends|rocketleague|celeste|terraria|stardew|among us|geometry ?dash|hollow|forza|fifa|eafc|osu!?|-win64-shipping\.exe", re.I)
_state: dict = {"on": False, "since": 0.0, "freed": 0}


def on() -> bool:
    return bool(_state["on"])


def game_in_front() -> bool:
    w = guard.active_window()
    if guard.is_own_window(w["title"]) or w["app"] in ("chrome.exe", "msedge.exe", "firefox.exe", "vlc.exe", "robloxstudiobeta.exe"):
        return False
    return bool(GAMES.search(f"{w['title']} {w['app']}")) or guard.fullscreen_app()


def boot() -> None:
    threading.Thread(target=_loop, daemon=True).start()


def _loop() -> None:
    streak = 0
    while True:
        time.sleep(4)
        try:
            game = config.LIGHT_MODE and game_in_front()
        except Exception:
            continue
        streak = streak + 1 if game != on() else 0
        if streak >= 3:                     # a quick look at another window doesn't count
            streak = 0
            switch(game)


def switch(to: bool) -> None:
    _state.update(on=to, since=time.time())
    try:
        import psutil

        me = psutil.Process()
        mine = [me, *me.children(recursive=True)]
        before = sum(p.memory_info().rss for p in mine)
        if config.IS_WINDOWS:
            for p in mine:
                try:
                    p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if to else psutil.NORMAL_PRIORITY_CLASS)
                    if to and p.pid != os.getpid():
                        _shrink(p.pid)
                except psutil.Error:
                    continue
            if to:
                import gc

                gc.collect()
                _shrink(os.getpid())
            time.sleep(1)
            _state["freed"] = max(0, before - sum(p.memory_info().rss for p in mine if p.is_running())) if to else 0
    except Exception:
        pass
    bus.emit("light", on=to, freed_mb=round(_state["freed"] / 2**20))


def _shrink(pid: int) -> None:
    """Hand back memory that isn't being used at the moment."""
    import ctypes

    k, ps = ctypes.windll.kernel32, ctypes.windll.psapi  # type: ignore[attr-defined]
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x0100 | 0x0400, False, pid)
    if h:
        ps.EmptyWorkingSet(ctypes.c_void_p(h))
        k.CloseHandle(ctypes.c_void_p(h))


def pause_factor() -> int:
    """How many times rarer pictures of the screen are taken."""
    return 3 if on() else 1


def status() -> dict:
    return {"on": on(), "freed_mb": round(_state["freed"] / 2**20), "enabled": config.LIGHT_MODE}
