"""Experience points: small rewards for finishing things. Little Nasko celebrates every new level."""
from __future__ import annotations

import time

from .events import bus
from .store import JsonList

LOG = JsonList("xp.json", keep=5000)
TOTAL = JsonList("xp_total.json", keep=1)
TITLES = ("Rookie", "Apprentice", "Operator", "Specialist", "Expert", "Veteran", "Master", "Architect", "Legend")


def total() -> int:
    return int((TOTAL.all() or [{}])[-1].get("xp", 0))


def level(xp: int) -> int:
    """Level 2 needs 50 points, 3 needs 150, 4 needs 300..."""
    n = 1
    while xp >= 25 * n * (n + 1):
        n += 1
    return n


def title(n: int) -> str:
    return TITLES[min(len(TITLES) - 1, (n - 1) // 2)]


def add(points: int, why: str) -> int:
    before = total()
    after = before + points
    TOTAL.save([{"id": "t", "xp": after}])
    LOG.add({"xp": points, "why": why[:120], "ts": time.time()})
    if level(after) > level(before):
        n = level(after)
        bus.emit("level", level=n, text=f"Level {n}: {title(n)}! {after} points.")
    return after


def status() -> dict:
    xp = total()
    n = level(xp)
    days = {time.strftime("%Y-%m-%d", time.localtime(e["ts"])) for e in LOG.all()}
    streak, t = 0, time.time()
    if time.strftime("%Y-%m-%d", time.localtime(t)) not in days:
        t -= 86400                          # today isn't over yet
    while time.strftime("%Y-%m-%d", time.localtime(t)) in days:
        streak, t = streak + 1, t - 86400
    return {"level": n, "title": title(n), "points": xp, "to_next_level": 25 * n * (n + 1) - xp, "day_streak": streak}
