"""How little Nasko gets around: walking, climbing the screen edges and your windows, hanging from the top, jumping, falling, being thrown.

No drawing and no window code in here, so it can be tested without a screen. `x, y` is the top left corner of his picture.
A plan is a list of steps such as ("walk", 400), ("climb", ...), ("sit", 8). When a window he is on moves he rides along; when it closes he falls.
"""
from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass

from . import buddy_art as art

ACTS = {"dance": 5.0, "stretch": 3.0, "juggle": 7.0, "read": 14.0, "pushup": 6.0, "wave": 2.0, "spin": 1.2, "hop": 1.0, "look": 3.0}


@dataclass
class Win:
    id: int
    l: int
    t: int
    r: int
    b: int


class Mover:
    def __init__(self, area: tuple[int, int, int, int], scale: int, rng: random.Random | None = None) -> None:
        self.area, self.scale, self.rng = area, scale, rng or random.Random()
        self.windows: list[Win] = []             # front to back
        self.x, self.y = float(area[2] - art.W * scale - 60), 0.0
        self.mode = "ground"                     # ground | wall | ceiling | air | jump
        self.perch = 0                           # id of the window he stands or climbs on, 0 = the screen itself
        self.side, self.facing = 1, 1
        self.vx = self.vy = self.phase = 0.0
        self.plan: deque = deque()
        self.act, self.act_left, self.sitting = "", 0.0, False
        self.rot = self.spin = 0.0
        self.squash = 0.0                        # seconds left of the landing squeeze
        self.arc: dict | None = None
        self.y = self.floor

    # ------------------------------------------------------------------ geometry

    @property
    def w(self) -> int:
        return art.W * self.scale

    @property
    def feet_off(self) -> int:
        """From the top of his picture to what he stands (or sits) on."""
        return ((art.SEAT if self.sitting else art.FEET) + 1) * self.scale

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def floor(self) -> float:
        return self.area[3] - (art.FEET + 1) * self.scale

    def window(self, wid: int) -> Win | None:
        return next((w for w in self.windows if w.id == wid), None)

    def covered(self, win: Win, x: float, y: float) -> bool:
        """Is that point of `win` hidden behind a window in front of it?"""
        for w in self.windows:
            if w.id == win.id:
                return False
            if w.l - 2 <= x <= w.r + 2 and w.t - 2 <= y <= w.b + 2:
                return True
        return False

    def ledge(self, win: Win) -> tuple[float, float] | None:
        """The widest visible stretch of a window's top edge where he fits, or None."""
        half = 14 * self.scale
        if win.t < self.area[1] + 40 * self.scale or win.t > self.area[3] - 20 * self.scale:
            return None                          # no room above it (maximised), or nearly off the bottom
        left, right = max(win.l, self.area[0]) + half, min(win.r, self.area[2]) - half
        best, start, x = None, None, left
        while x <= right + 1:
            if self.covered(win, x, win.t):
                start = None
            else:
                start = x if start is None else start
                if best is None or x - start > best[1] - best[0]:
                    best = (start, x)
            x += 6 * self.scale
        return best if best and best[1] - best[0] >= 12 * self.scale else None

    # ------------------------------------------------------------------ plans

    @property
    def idle(self) -> bool:
        return self.mode == "ground" and not self.plan and not self.act

    @property
    def aloft(self) -> bool:
        return self.mode in ("air", "jump")

    def stop(self) -> None:
        """Drop everything and stand where he is (or cling on)."""
        self.plan.clear()
        self.act, self.act_left = "", 0.0
        self.stand()

    def stand(self) -> None:
        if self.sitting:
            self.sitting = False
            self.y -= (art.FEET - art.SEAT) * self.scale

    def do(self, act: str, seconds: float = 0) -> None:
        self.stand()
        if self.mode in ("wall", "ceiling"):
            if act == "wave":
                return
            self.plan.clear()
            self.let_go()
            self.plan.append(("act", act, seconds or ACTS.get(act, 3)))
            return
        self.plan.clear()
        self.act, self.act_left = act, seconds or ACTS.get(act, 3)

    def let_go(self) -> None:
        self.mode, self.perch, self.vy, self.vx = "air", 0, 0.0, 0.0

    def idea(self) -> str:
        """Pick something to do. Returns its name."""
        r = self.rng
        kinds = ["stroll"] * 3 + ["edge"] * 3 + ["window"] * 5 + ["act"] * 3
        kind = r.choice(kinds)
        if self.perch:
            kind = r.choice(["along", "along", "sit", "sit", "act", "down", "down"])
        if kind == "window" and self.go_window():
            return kind
        if kind in ("edge", "window"):
            self.go_edge()
            return "edge"
        if kind == "act":
            self.do(r.choice([a for a in ACTS if a not in ("hop",)]))
        elif kind == "sit":
            self.plan.append(("sit", r.uniform(8, 25)))
        elif kind == "down":
            self.go_down()
        elif kind == "along":
            win = self.window(self.perch)
            span = self.ledge(win) if win else None
            if span:
                self.plan.append(("walk", r.uniform(*span)))
                if r.random() < 0.5:
                    self.plan.append(("sit", r.uniform(8, 20)))
            else:
                self.go_down()
        else:
            self.plan.append(("walk", r.uniform(self.area[0] + self.w / 2, self.area[2] - self.w / 2)))
        return kind

    def go_edge(self) -> None:
        """Up the side of the screen, maybe along the top, and down again."""
        r, (left, top, right, bottom) = self.rng, self.area
        if self.perch:
            self.go_down()
        side = 1 if self.cx > (left + right) / 2 else -1
        edge = right if side > 0 else left
        self.plan.append(("walk", edge - side * 20 * self.scale))
        if r.random() < 0.55:
            self.plan.append(("climb", side, 0, top))
            far = r.uniform(0.15, 0.6) * (right - left)
            self.plan.append(("ceiling", self._clamp(edge - side * far)))
            self.plan.append(("hang", r.uniform(1, 4)))
        else:
            self.plan.append(("climb", side, 0, bottom - r.uniform(0.35, 0.75) * (bottom - top)))
            self.plan.append(("hang", r.uniform(2, 6)))
        self.plan.append(("drop",))

    def go_window(self, win: Win | None = None) -> bool:
        """Get on top of a window: jump if it's low enough, else climb up its side."""
        spots = [(w, s) for w in ([win] if win else self.windows) for s in [self.ledge(w)] if s and w.id != self.perch]
        if not spots:
            return False
        w, span = self.rng.choice(spots[:3])
        if self.perch:
            self.go_down()
        reach = 75 * self.scale
        if self.area[3] - w.t <= reach:
            land = self.rng.uniform(*span)
            start = self._clamp(land + self.rng.choice((-1, 1)) * 22 * self.scale)
            self.plan.extend([("walk", start), ("jump", land, w.t, w.id)])
        else:
            sides = [s for s in (1, -1) if self._side_free(w, s)]
            if not sides:
                return False
            side = min(sides, key=lambda s: abs((w.l if s > 0 else w.r) - self.cx))
            edge = w.l if side > 0 else w.r
            self.plan.append(("walk", edge - side * 20 * self.scale))
            if self.area[3] - w.b > 10 * self.scale:
                self.plan.append(("grab", side, w.id))
            self.plan.append(("climb", side, w.id, w.t))
        self.plan.append(("sit", self.rng.uniform(10, 30)) if self.rng.random() < 0.7 else ("walk", self.rng.uniform(*span)))
        return True

    def _side_free(self, w: Win, side: int) -> bool:
        edge = w.l if side > 0 else w.r
        room = edge - self.area[0] if side > 0 else self.area[2] - edge
        probes = [w.t + (min(w.b, self.area[3]) - w.t) * k / 6 for k in range(7)]
        return room > 42 * self.scale and not any(self.covered(w, edge, y) for y in probes)

    def go_down(self) -> None:
        self.stand()
        land = self._clamp(self.cx + self.rng.choice((-1, 1)) * self.rng.uniform(40, 90) * self.scale)
        self.plan.append(("jump", land, self.area[3], 0))

    def _clamp(self, cx: float) -> float:
        return min(max(cx, self.area[0] + 15 * self.scale), self.area[2] - 15 * self.scale)

    # ------------------------------------------------------------------ being picked up

    def throw(self, vx: float, vy: float) -> None:
        cap = 900 * self.scale / 3
        self.stop()
        self.mode, self.perch = "air", 0
        self.vx, self.vy = max(-cap, min(cap, vx)), max(-cap * 1.2, min(cap, vy))

    # ------------------------------------------------------------------ time passes

    def track(self) -> None:
        """Follow the window he is on. Call this after `windows` was refreshed; `last` is where it was before."""
        if not self.perch or self.mode == "jump":
            return
        win, old = self.window(self.perch), getattr(self, "_seen", None)
        if win is None:
            self.plan.clear()
            self.stand()
            self.act = ""
            self.let_go()
            return
        if old and old.id == win.id:
            dx = (win.r - old.r) if self.mode == "wall" and self.side < 0 else (win.l - old.l)
            dy = win.t - old.t
            if abs(dx) + abs(dy) > 160 * self.scale:         # snapped or maximised: too fast to hold on
                self.plan.clear()
                self.stand()
                self.let_go()
                self._seen = None
                return
            self.x += dx
            self.y += dy
            if dx or dy:
                self.plan = deque(s for s in self.plan if s[0] not in ("walk", "climb"))
        self._seen = Win(**win.__dict__)
        if self.mode == "ground":
            foot = self.y + self.feet_off
            if abs(foot - win.t) < 3 * self.scale:
                self.y += win.t - foot
            if not win.l - 4 <= self.cx <= win.r + 4 or self.covered(win, self.cx, win.t) or win.t < self.area[1] + 20 * self.scale:
                self.plan.clear()
                self.act = ""
                self.stand()
                self.let_go()
        elif self.mode == "wall" and not win.t - 60 * self.scale <= self.y <= win.b:
            self.plan.clear()
            self.let_go()

    def step(self, dt: float, busy: bool = False) -> None:
        dt = min(dt, 0.1)
        self.squash = max(0.0, self.squash - dt)
        if self.mode == "air":
            self._fall(dt)
        elif self.mode == "jump":
            self._arc(dt)
        elif busy:
            pass                                 # talking or working: he holds still, wherever he is
        elif self.act:
            self.act_left -= dt
            self.phase = (self.phase + dt * {"dance": 1.1, "stretch": 0.4, "juggle": 0.9, "pushup": 0.8}.get(self.act, 1)) % 1
            self.spin = (1 - self.act_left / ACTS["spin"]) if self.act == "spin" else 0.0
            if self.act_left <= 0:
                self.act, self.spin = "", 0.0
        elif self.plan:
            if self._do(self.plan[0], dt) and self.plan:
                self.plan.popleft()
        if self.mode == "ground" and not self.perch:
            self.y = self.area[3] - self.feet_off
            self.x = min(max(self.x, self.area[0] - 6 * self.scale), self.area[2] - self.w + 6 * self.scale)

    def _toward(self, now: float, goal: float, speed: float, dt: float) -> tuple[float, bool]:
        step = speed * self.scale * dt
        self.phase = (self.phase + min(step, abs(goal - now)) / (16 * self.scale)) % 1
        return (goal, True) if abs(goal - now) <= step else (now + math.copysign(step, goal - now), False)

    def _do(self, s: tuple, dt: float) -> bool:
        kind = s[0]
        if kind == "walk":
            self.stand()
            self.facing = 1 if s[1] >= self.cx else -1
            cx, done = self._toward(self.cx, s[1], 24, dt)
            self.x = cx - self.w / 2
            return done
        if kind == "act":
            self.act, self.act_left = s[1], s[2]
            return True
        if kind in ("sit", "hang"):
            if kind == "sit" and not self.sitting:
                self.sitting = True
                self.y += (art.FEET - art.SEAT) * self.scale
            self.plan[0] = (kind, s[1] - dt)
            if s[1] <= dt:
                self.stand()
                return True
            return False
        if kind == "jump":
            self._leap(s[1] - self.w / 2, s[2] - (art.FEET + 1) * self.scale, "ground", s[3])
            return True
        if kind == "grab":                       # the window floats above the floor: jump up to its side
            win = self.window(s[2])
            if not win:
                self.plan.clear()
                return False
            self.side = s[1]
            self._leap(self._wall_x(s[1], win), min(win.b, self.area[3]) - (art.FEET + 6) * self.scale, "wall", win.id)
            return True
        if kind == "climb":
            _, side, wid, goal = s
            win = self.window(wid) if wid else None
            if wid and not win:
                self.plan.clear()
                return False
            self.mode, self.side, self.facing, self.perch = "wall", side, side, wid
            self._seen = Win(**win.__dict__) if win else None
            wall_x = self._wall_x(side, win)
            self.x += max(-3.0 * self.scale, min(3.0 * self.scale, wall_x - self.x))
            top = goal if not win else win.t - 14 * self.scale          # high enough to pull himself over the edge
            self.y, done = self._toward(self.y, top, 17, dt)
            if done and win:                                            # over the top
                self._leap(win.l + side * 0 + 16 * self.scale - self.w / 2 if side > 0 else win.r - 16 * self.scale - self.w / 2,
                           win.t - (art.FEET + 1) * self.scale, "ground", wid)
            return done
        if kind == "ceiling":
            self.mode = "ceiling"
            self.y = float(self.area[1])
            self.facing = 1 if s[1] >= self.cx else -1
            cx, done = self._toward(self.cx, s[1], 15, dt)
            self.x = cx - self.w / 2
            return done
        if kind == "drop":
            self.let_go()
            return True
        return True

    def _wall_x(self, side: int, win: Win | None) -> float:
        edge = (win.l if side > 0 else win.r) if win else (self.area[2] if side > 0 else self.area[0])
        return edge - (art.WALL + 2) * self.scale if side > 0 else edge - (art.W - art.WALL - 2) * self.scale

    def _leap(self, x: float, y: float, land: str, perch: int) -> None:
        self.stand()
        far = math.hypot(x - self.x, y - self.y)
        self.facing = self.facing if abs(x - self.x) < 2 else (1 if x > self.x else -1)
        flip = land == "ground" and far > 90 * self.scale and self.rng.random() < 0.6
        self.arc = {"x0": self.x, "y0": self.y, "x1": x, "y1": y, "t": -0.18, "len": max(0.45, min(1.1, 0.35 + far / (330 * self.scale))),
                    "up": 14 * self.scale + max(0.0, self.y - y) * 0.15 + far * 0.08, "land": land, "perch": perch, "flip": flip}
        self.mode, self.perch = "jump", perch if land == "wall" else 0

    def _arc(self, dt: float) -> None:
        a = self.arc
        assert a
        a["t"] += dt
        if a["t"] < 0:                           # crouching to push off
            return
        win = self.window(a["perch"]) if a["perch"] else None
        if a["perch"] and win and not a.get("seen"):
            a["seen"] = (win.l, win.t)
        if a["perch"] and (not win or (win.l, win.t) != a["seen"]):     # the target moved away in mid air
            self.let_go()
            self.rot = 0.0
            self.plan.clear()
            return
        k = min(1.0, a["t"] / a["len"])
        self.x = a["x0"] + (a["x1"] - a["x0"]) * k
        self.y = a["y0"] + (a["y1"] - a["y0"]) * k - math.sin(math.pi * k) * a["up"]
        self.rot = k * 360 if a["flip"] else 0.0
        if k >= 1:
            self.rot, self.mode, self.perch = 0.0, a["land"], a["perch"]
            self._seen = Win(**win.__dict__) if win else None
            self.squash = 0.22 if a["land"] == "ground" else 0.0

    def _fall(self, dt: float) -> None:
        self.stand()
        before = self.y + self.feet_off
        self.vy = min(self.vy + 330 * self.scale * dt, 420 * self.scale)
        self.x += self.vx * dt
        self.y += self.vy * dt
        left, right = self.area[0] - 6 * self.scale, self.area[2] - self.w + 6 * self.scale
        if not left <= self.x <= right:
            self.x, self.vx = min(max(self.x, left), right), -self.vx * 0.5
        foot = self.y + self.feet_off
        if self.vy > 0:
            for w in self.windows:                # land on a window that is in the way
                if before - 2 <= w.t <= foot and w.l < self.cx < w.r and w.t >= self.area[1] + 20 * self.scale and not self.covered(w, self.cx, w.t):
                    self.y, self.mode, self.perch, self.vx, self.vy = w.t - self.feet_off, "ground", w.id, 0.0, 0.0
                    self._seen, self.squash = Win(**w.__dict__), 0.22
                    return
        if foot >= self.area[3]:
            self.y = self.area[3] - self.feet_off
            if self.vy > 170 * self.scale:
                self.vy, self.vx, self.y = -self.vy * 0.3, self.vx * 0.6, self.y - 1
            else:
                self.mode, self.vx, self.vy, self.squash = "ground", 0.0, 0.0, 0.22

    # ------------------------------------------------------------------ what it looks like

    def look(self, busy: bool = False) -> dict:
        """body, phase, flip (facing left), rot (degrees) and stretch for the drawing."""
        out = {"body": "stand", "phase": self.phase, "flip": False, "rot": self.rot, "sx": 1.0, "sy": 1.0}
        doing = self.plan[0][0] if self.plan else ""
        if self.mode == "air":
            out["body"] = "fall"
        elif self.mode == "jump":
            a = self.arc or {"t": 1}
            out.update(body="crouch" if a["t"] < 0 else "jump", flip=self.facing < 0)
        elif self.mode == "wall":
            out.update(body="climb", flip=self.side < 0)
        elif self.mode == "ceiling":
            out.update(body="ceiling")
        elif self.squash > 0:
            out.update(body="crouch", sx=1.06, sy=0.93)
        elif self.sitting:
            out["body"] = "sit"
        elif self.act and not busy:
            out["body"] = {"wave": "stand", "spin": "stand", "hop": "jump", "look": "stand"}.get(self.act, self.act)
            if self.act == "spin":
                turn = math.cos(self.spin * 4 * math.pi)
                out.update(sx=max(0.12, abs(turn)), flip=turn < 0)
        elif doing == "walk" and not busy:
            out.update(body="walk", flip=self.facing < 0)
        return out
