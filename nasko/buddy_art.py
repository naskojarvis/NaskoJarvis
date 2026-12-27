"""Little Nasko, drawn pixel by pixel in the black and grey of the Jarvis window: a small robot with a glossy visor and a turning chest ring.

draw(body=..., ...) returns a W x H RGBA picture. `body` is what he is doing (stand, walk, climb, ceiling, sit...), the face, outfit and props are
added on top, so he can listen, talk or think while he hangs from the ceiling. The desktop program scales it up without smoothing.
"""
from __future__ import annotations

import math

from PIL import Image

W, H = 48, 56
FEET = 52                       # the row his boots stand on
SEAT = 45                       # sitting: the row he sits on, legs dangle below it
GRIP = 2                        # hanging: the row his hands hold
WALL = 45                       # climbing: the column that touches the wall (to his right)
ICE, AMBER, CORAL = "#e4e9f1", "#ffb65c", "#ff6f63"
MOODS = {"asleep": "#6d7482", "idle": ICE, "listening": "#ffffff", "speaking": ICE, "thinking": AMBER, "muted": "#878e9c", "error": CORAL,
         "alert": AMBER, "happy": "#ffffff"}
HILITE, SHELL, MID, SHADE = "#6a707e", "#3d414c", "#2b2e37", "#1d1f26"
JOINT, GLOVE, GLOVE_D, BOOT, SOLE = "#565c69", "#a9b0bd", "#7d8491", "#33363f", "#8790a1"
VISOR, SHINE, RIM = "#07080b", "#2a2e39", "#9aa2b1"          # RIM: the light outline that keeps him visible on dark windows

OUTFITS = ("none", "santa", "headset", "cap", "crown", "wizard", "graduate", "shades", "bowtie", "scarf", "cape")


def season() -> str:
    """The outfit for this time of the year."""
    import time

    day = time.localtime()
    return "santa" if (day.tm_mon, day.tm_mday) >= (12, 1) or (day.tm_mon, day.tm_mday) <= (1, 6) else "none"


def _rgb(c: str) -> tuple[int, int, int]:
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def _mix(a: str, b: str, t: float) -> str:
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(_rgb(a), _rgb(b)))


class _Grid:
    def __init__(self) -> None:
        self.img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.px = self.img.load()

    def box(self, x0: float, y0: float, x1: float, y1: float, c: str) -> None:
        rgb = (*_rgb(c), 255)
        for y in range(max(0, round(y0)), min(H - 1, round(y1)) + 1):
            for x in range(max(0, round(x0)), min(W - 1, round(x1)) + 1):
                self.px[x, y] = rgb

    def dots(self, x: float, y: float, rows: list[str], c) -> None:
        """c is one colour, or {letter: colour}."""
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                colour = c.get(ch) if isinstance(c, dict) else (c if ch not in ". " else None)
                if colour:
                    self.box(x + i, y + j, x + i, y + j, colour)

    def limb(self, x0: float, y0: float, x1: float, y1: float, c: str = JOINT, thick: int = 3) -> None:
        n = max(1, round(max(abs(x1 - x0), abs(y1 - y0))))
        for i in range(n + 1):
            x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
            self.box(x, y, x + thick - 1, y + thick - 1, c)

    def outline(self, colour: str) -> None:
        solid = {(x, y) for y in range(H) for x in range(W) if self.px[x, y][3]}
        for x, y in solid:
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if (nx, ny) not in solid and 0 <= nx < W and 0 <= ny < H:
                    self.px[nx, ny] = (*_rgb(colour), 255)


EYES = {"open": ["###", "###", "###", "###"], "blink": ["...", "...", "...", "###"], "happy": [".##.", "#..#"], "wide": [".##.", "####", "####", "####", ".##."],
        "closed": ["####"], "flat": ["####", ".##."], "x": ["#..#", ".##.", ".##.", "#..#"], "wink": ["###", "###", "###", "###"]}
MOUTHS = {1: ["####"], 2: ["####", ".##."], 3: [".##.", "####", ".##."]}
Z = ["#####", "...#.", "..#..", ".#...", "#####"]
HEART = [".#.#.", "#####", ".###.", "..#.."]
FONT = {"0": "###|#.#|#.#|#.#|###", "1": ".#.|##.|.#.|.#.|###", "2": "###|..#|###|#..|###", "3": "###|..#|.##|..#|###", "4": "#.#|#.#|###|..#|..#",
        "5": "###|#..|###|..#|###", "6": "###|#..|###|#.#|###", "7": "###|..#|..#|.#.|.#.", "8": "###|#.#|###|#.#|###", "9": "###|#.#|###|..#|###",
        ":": ".|#|.|#|.", "-": "...|...|###|...|...", "+": "...|.#.|###|.#.|...", "°": "##|##|..|..|..", "C": "###|#..|#..|#..|###", "!": "#|#|#|.|#",
        "L": "#..|#..|#..|#..|###", "V": "#.#|#.#|#.#|#.#|.#.", "O": "###|#.#|#.#|#.#|###", "K": "#.#|#.#|##.|#.#|#.#", "H": "#.#|#.#|###|#.#|#.#",
        "I": "#|#|#|#|#", "%": "#.#|..#|.#.|#..|#.#", " ": ".|.|.|.|."}


def _hat(g: _Grid, name: str, x: int, y: int, tick: int) -> None:
    """x is the middle of the head, y its top row."""
    if name == "santa":
        r, d, w = "#c9302c", "#8f1f1d", "#f3f5f9"
        k = (tick // 8) % 2
        for i, (a, b) in enumerate(((-2, 5), (-4, 7), (-6, 8), (-7, 9), (-8, 9))):
            g.box(x + a, y - 6 + i, x + b, y - 6 + i, r)
        g.box(x - 11, y - 1, x + 10, y + 1, w)
        g.box(x + 6, y - 5, x + 12, y - 3, d)
        g.box(x + 11, y - 4, x + 14, y + k, d)
        g.box(x + 12, y + 1 + k, x + 16, y + 4 + k, w)
    elif name in ("headset", "music"):
        g.box(x - 9, y - 2, x + 9, y - 1, SOLE)
        g.box(x - 12, y - 1, x - 9, y + 1, SOLE)
        g.box(x + 9, y - 1, x + 12, y + 1, SOLE)
        for side in (-15, 12):
            g.box(x + side, y + 3, x + side + 3, y + 10, BOOT)
            g.box(x + side + (0 if side < 0 else 3), y + 5, x + side + (0 if side < 0 else 3), y + 8, ICE if (tick // 10) % 2 else SOLE)
        if name == "headset":
            g.limb(x - 13, y + 11, x - 8, y + 14, SOLE, 1)
            g.box(x - 8, y + 13, x - 6, y + 14, CORAL)
    elif name == "cap":
        g.box(x - 8, y - 4, x + 8, y - 4, "#4a4f5b")
        g.box(x - 10, y - 3, x + 10, y + 1, "#4a4f5b")
        g.box(x - 2, y - 5, x + 2, y - 5, ICE)
        g.box(x + 4, y + 1, x + 18, y + 2, SHADE)
        g.dots(x - 3, y - 3, ["#...#", "##..#", "#.#.#", "#..##"], ICE)
    elif name == "crown":
        c = {"y": "#ffd257", "d": "#c9952e", "r": CORAL}
        g.dots(x - 8, y - 6, ["y...y....y...y.."[:16], "yy..yy..yy..yy.."[:16], "yyyyyyyyyyyyyy..", "yyyryyyryyyryy..", "dddddddddddddd.."], c)
    elif name == "wizard":
        c, d = "#4b4f86", "#33365f"
        for i in range(9):
            g.box(x - i + 1 - (i < 3), y - 10 + i, x + i - 1 + (i > 5), y - 10 + i, c if i % 4 else d)
        g.box(x - 13, y - 1, x + 13, y, d)
        g.box(x - 8, y - 2, x + 8, y - 2, ICE)
        g.dots(x - 2, y - 6, [".#.", "###", ".#."], "#ffd257")
    elif name == "graduate":
        g.box(x - 7, y - 2, x + 7, y + 1, SHADE)
        for i, a in enumerate((5, 10, 14, 10, 5)):
            g.box(x - a, y - 7 + i, x + a, y - 7 + i, "#4a4f5b" if i < 3 else MID)
        g.box(x + 11, y - 4, x + 11, y + 2, "#ffd257")
        g.box(x + 10, y + 3, x + 12, y + 5, "#ffd257")


def draw(body: str = "stand", mood: str = "idle", eyes: str = "open", look: tuple[int, int] = (0, 0), mouth: int = 0, phase: float = 0.0, arms: str = "",
         prop: str = "", outfit: str = "none", tick: int = 0, text: str = "", live: bool = False) -> Image.Image:
    """body: stand, walk, climb (wall on his right), ceiling, sit, sleep, crouch, jump, fall, hang (picked up), dance, stretch, juggle, read, pushup.
    phase: 0..1, how far through one stride or swing. arms: wave, up, type or point, over the body's own arms.
    prop: laptop, zzz, dots, bang, hearts, waves, sign (shows `text`, up to 5 letters)."""
    g = _Grid()
    glow = MOODS.get(mood, MOODS["idle"])
    dim, pale = _mix(glow, "#101116", 0.55), _mix(glow, "#ffffff", 0.5)
    s, c = math.sin(phase * 2 * math.pi), math.cos(phase * 2 * math.pi)
    breathe = 1 if (tick // 12) % 2 and body in ("stand", "sit") else 0
    hx, top, turn = 24, 18 + breathe, 0                  # middle of the head, its top row, how far the face is turned
    hands: list[tuple[float, float]] = []
    boots: list[tuple[float, float]] = []
    folded = False

    # ---------------------------------------------------------------- where everything is
    if body == "walk":
        top += round(abs(s) * -1.4 + 1)
        turn = 2
        boots = [(19 + s * 5, FEET - max(0, c) * 3), (27 - s * 5, FEET - max(0, -c) * 3)]
        hands = [(12 - s * 4, 43 - abs(s) * 2), (36 + s * 4, 43 - abs(s) * 2)]
    elif body == "climb":
        hx, top, turn = 25, 19 + round(abs(s)), 3
        hands = [(WALL - 4, 17 + s * 5), (WALL - 4, 30 - s * 5)]
        boots = [(WALL - 4, 47 - s * 3), (WALL - 5, 52 + s * 3)]
    elif body == "ceiling":
        sway = round(s * 2)
        hx, top = 24 + sway, 15
        hands = [(8 + s * 4, GRIP + max(0, c) * 3), (37 + s * 4, GRIP + max(0, -c) * 3)]
        boots = [(19 - sway, 49 + max(0, s)), (27 - sway, 49 + max(0, -s))]
    elif body in ("sit", "sleep"):
        top = 21 + breathe + (1 if body == "sleep" and (tick // 16) % 2 else 0)
        kick = round(math.sin(tick / 7) * 1.6) if body == "sit" else 0
        boots = [(18, FEET + kick), (28, FEET - kick)] if body == "sit" else [(13, SEAT), (33, SEAT)]
        hands = [(12, 43), (36, 43)]
    elif body == "crouch":
        top, boots, hands = 24, [(17, FEET), (30, FEET)], [(11, 46), (37, 46)]
    elif body == "jump":
        top, boots, hands = 14, [(18, 45), (29, 48)], [(9, 19), (39, 19)]
    elif body == "fall":
        k = (tick // 2) % 2
        top, boots, hands = 17, [(16 - k, 47 + k), (31 + k, 48 - k)], [(7, 18 + 3 * k), (41, 21 - 3 * k)]
    elif body == "hang":                    # held by the scruff: everything dangles
        sway = round(math.sin(tick / 5) * 2)
        top, boots, hands = 14, [(20 + sway, 49), (27 + sway, 50)], [(11 + sway, 41), (37 + sway, 41)]
    elif body == "dance":
        hop = abs(s)
        hx, top = 24 + round(c * 2), 19 - round(hop * 2)
        boots = [(18 - max(0, s) * 3, FEET - max(0, s) * 4), (29 + max(0, -s) * 3, FEET - max(0, -s) * 4)]
        hands = [(9, 26 - s * 10), (39, 26 + s * 10)]
    elif body == "stretch":
        top = 17 - round(max(0, s) * 1)
        boots, hands = [(19, FEET), (28, FEET)], [(16, 10 + max(0, -s) * 8), (32, 10 + max(0, -s) * 8)]
    elif body == "juggle":
        boots, hands = [(18, FEET), (29, FEET)], [(9, 38 + s * 2), (39, 38 - s * 2)]
    elif body == "pushup":
        dip = round((1 + s) * 2)
        hx, top, turn = 33, 29 + dip, 3
        boots, hands = [(6, FEET), (9, FEET)], [(28, FEET - 1), (39, FEET - 1)]
    elif body == "read":
        boots, hands, folded = [(18, FEET), (29, FEET)], [(16, 42), (32, 42)], True
    else:
        boots, hands = [(19, FEET), (28, FEET)], [(12, 43), (36, 43)]

    chest = top + 16                        # first row of the body
    bx = hx if body != "pushup" else 23
    if arms == "wave":
        k = (tick // 3) % 2
        hands[1] = (40 + k * 2, top + 2)
    elif arms == "up":
        k = (tick // 3) % 2
        hands = [(8, top + 1 - k), (40, top + k)]
    elif arms == "type":
        k = (tick // 2) % 2
        hands = [(16, chest + 8 + k), (32, chest + 9 - k)]
    elif arms == "point":
        hands[1] = (42, chest + 1)

    # ---------------------------------------------------------------- behind him
    if outfit == "cape":
        flap = round(math.sin(tick / 4) * 2) if body in ("walk", "jump", "fall", "climb") else 0
        for i in range(17):
            g.box(bx - 8 - i // 4 - (i * flap) // 12, chest + i - 1, bx + 7 + i // 4 - (i * flap) // 12, chest + i - 1, "#7d1f22" if i % 6 else "#5f1719")

    # ---------------------------------------------------------------- legs
    hips = [(bx - 5, chest + 8), (bx + 2, chest + 8)] if body != "pushup" else [(12, chest + 6), (14, chest + 7)]
    for (x0, y0), (x, y) in zip(hips, boots):
        g.limb(x0, y0, x - 1, y - 4)
        if body == "climb":
            g.box(x, y - 3, x + 4, y + 1, BOOT)
            g.box(x + 4, y - 3, x + 4, y + 1, SOLE)
        else:
            g.box(x - 3, y - 3, x + 3, y - 1, BOOT)
            g.box(x - 3 - (body == "sleep"), y, x + 3 + (turn > 0), y, SOLE)

    # ---------------------------------------------------------------- body with the chest ring
    if body == "pushup":
        g.limb(14, chest + 2, 30, chest - 2, MID, 7)
        g.limb(14, chest + 1, 30, chest - 3, SHELL, 2)
    else:
        g.box(bx - 7, chest, bx + 6, chest + 8, MID)
        g.box(bx - 6, chest + 9, bx + 5, chest + 9, SHADE)
        g.box(bx - 7, chest, bx - 6, chest + 7, SHELL)
        g.box(bx + 5, chest + 1, bx + 6, chest + 8, SHADE)
        rx, ry = bx - 1 + (turn > 0), chest + 4
        ring = ((0, -3), (1, -3), (2, -2), (3, -1), (3, 0), (3, 1), (2, 2), (1, 3), (0, 3), (-1, 3), (-2, 2), (-3, 1), (-3, 0), (-3, -1), (-2, -2), (-1, -3))
        spin = tick // (1 if mood in ("thinking", "speaking") else 3)
        for i, (dx, dy) in enumerate(ring):         # turns like the dial in the main window
            g.box(rx + dx, ry + dy, rx + dx, ry + dy, glow if (i + spin) % 8 < 4 else dim)
        g.box(rx - 1, ry - 1, rx + 1, ry + 1, pale if (tick // 6) % 5 else "#ffffff")

    # ---------------------------------------------------------------- arms
    def arm(x0: float, y0: float, x: float, y: float) -> None:
        g.limb(x0, y0, x - 1, y - 1)
        g.box(x - 2, y - 2, x + 1, y + 1, GLOVE)
        g.box(x - 2, y + 1, x + 1, y + 1, GLOVE_D)

    shoulders = [(bx - 9, chest + 1), (bx + 7, chest + 1)] if body != "pushup" else [(28, chest + 1), (33, chest + 1)]
    front = arms == "type" or folded                 # these hands go over the prop, later
    far_first = body == "climb"
    if not front:
        for (x0, y0), (x, y) in zip(shoulders, hands):
            if far_first and x0 < bx:
                x0 += 6                               # the far arm reaches across him
            arm(x0, y0, x, y)

    # ---------------------------------------------------------------- antenna and head
    if outfit in ("none", "shades", "bowtie", "scarf", "cape"):
        lean = round(-turn / 2) if body in ("walk", "climb") else 0
        beat = 1 if (tick // 6) % 2 and mood in ("listening", "speaking") else 0
        g.box(hx, top - 4, hx, top - 1, JOINT)
        g.dots(hx - 2 + lean, top - 8 - beat, [".###.", "#####", "#####", ".###."], glow if mood != "idle" or (tick // 10) % 3 else dim)
    for i, inset in enumerate((5, 3, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 4)):
        g.box(hx - 12 + inset, top + i, hx + 11 - inset, top + i, SHELL if i < 9 else MID if i < 13 else SHADE)
    g.box(hx - 7, top + 1, hx + 2, top + 1, HILITE)               # light from the top left
    g.box(hx - 9, top + 2, hx - 8, top + 2, HILITE)
    g.box(hx - 11, top + 4, hx - 11, top + 7, HILITE)
    g.box(hx + 9, top + 4, hx + 11, top + 11, MID)
    for side in (-1, 1):                                          # ear discs
        x = hx + (-15 if side < 0 else 12)
        g.box(x, top + 4, x + 2, top + 10, JOINT)
        g.box(x + 1, top + 6, x + 1, top + 8, glow)

    # ---------------------------------------------------------------- visor and face
    for i, inset in enumerate((2, 1, 0, 0, 0, 0, 0, 0, 1, 2)):
        g.box(hx - 10 + inset + turn, top + 3 + i, hx + 9 - inset + (turn > 0), top + 3 + i, VISOR)
    g.box(hx - 7 + turn, top + 4, hx - 2 + turn, top + 4, SHINE)
    g.box(hx - 8 + turn, top + 5, hx - 7 + turn, top + 5, SHINE)
    lx, ly = max(-2, min(2, look[0])), max(-1, min(1, look[1]))
    face = hx + turn
    for n, x in enumerate((face - 7, face + 3)):
        shape = EYES["closed" if eyes == "wink" and n else eyes]
        y = top + (5 if len(shape) > 3 else 7) + ly
        g.dots(x + lx + (0 if len(shape[0]) == 4 else 0), y, shape, pale if mood != "asleep" else glow)
        if eyes in ("open", "wide"):
            g.box(x + lx + len(shape[0]) - 1, y + len(shape) - 1, x + lx + len(shape[0]) - 1, y + len(shape) - 1, dim)
    if mouth in MOUTHS:
        g.dots(face - 2 + lx, top + 10 + ly - (mouth == 3), MOUTHS[mouth], glow)
    if outfit == "shades":
        g.box(face - 9, top + 5, face + 8, top + 6, SOLE)
        for x in (face - 8, face + 2):
            g.box(x, top + 6, x + 6, top + 9, SOLE)
            g.box(x + 1, top + 7, x + 5, top + 8, "#15161b")
            g.box(x + 1, top + 7, x + 2, top + 7, ICE)
    _hat(g, outfit, hx, top, tick)

    # ---------------------------------------------------------------- neckwear
    if outfit == "scarf" and body != "pushup":
        f = (tick // 3) % 2 if body in ("walk", "fall", "jump") else 0
        g.box(bx - 8, chest - 1, bx + 7, chest + 1, "#8790a1")
        g.box(bx - 11 - 3 * f, chest + f, bx - 7, chest + 2 + f, "#6a707e")
        g.box(bx - 12 - 3 * f, chest + 2 - f, bx - 10, chest + 5 - f, "#6a707e")
    elif outfit == "bowtie" and body != "pushup":
        g.dots(bx - 4, chest - 1, ["##..##", "######", "##..##"], CORAL)

    # ---------------------------------------------------------------- things in his hands
    if prop == "laptop":
        g.box(bx - 9, chest + 2, bx + 8, chest + 10, "#454a56")
        g.box(bx - 8, chest + 3, bx + 7, chest + 9, "#2b2e37")
        g.box(bx - 1, chest + 5, bx, chest + 6, glow)
    if body == "read":
        g.box(bx - 9, chest + 3, bx + 8, chest + 9, "#8790a1")
        g.box(bx - 8, chest + 3, bx - 1, chest + 8, ICE)
        g.box(bx + 1, chest + 3, bx + 7, chest + 8, ICE)
        flip = (tick // 40) % 2
        for i in range(3):
            g.box(bx - 7, chest + 4 + i * 2, bx - 3 - (i == flip), chest + 4 + i * 2, "#878e9c")
            g.box(bx + 2, chest + 4 + i * 2, bx + 6 - (i == 1 + flip), chest + 4 + i * 2, "#878e9c")
    if front:
        for (x0, y0), (x, y) in zip(shoulders, hands):
            arm(x0, y0, x, y)
    if body == "juggle":
        for i in range(3):
            p = (phase + i / 3) % 1
            g.box(9 + 30 * p, 33 - 29 * math.sin(math.pi * p), 11 + 30 * p, 35 - 29 * math.sin(math.pi * p), (ICE, AMBER, "#8790a1")[i])
    if prop == "sign" and text:
        letters = [FONT.get(ch, FONT["-"]).split("|") for ch in text.upper()[:5]]
        w = sum(len(ltr[0]) + 1 for ltr in letters) + 3
        x0 = min(W - w - 1, 30)
        g.box(x0, 1, x0 + w - 1, 9, "#17181d")
        g.box(x0, 1, x0 + w - 1, 1, SOLE)
        g.box(x0, 9, x0 + w - 1, 9, SOLE)
        x = x0 + 2
        for ltr in letters:
            g.dots(x, 3, ltr, glow)
            x += len(ltr[0]) + 1
        g.limb(min(W - 5, x0 + w // 2), 10, hands[1][0], hands[1][1] - 3, SOLE, 1)

    g.outline(RIM if body != "sleep" else "#6a707e")

    # ---------------------------------------------------------------- signs that float around him get no outline
    t = tick // 5
    if prop == "zzz":
        k = t % 8
        g.dots(35 + k // 3, top - 2 - k, Z, "#c3c9d6")
        if k > 3:
            g.dots(41, top + 5 - k, ["###", ".#.", "###"], "#878e9c")
    elif prop == "dots":
        for i in range(3):
            up = 2 if t % 3 == i else 0
            g.box(36 + i * 4, top - 4 - up, 37 + i * 4, top - 3 - up, glow if up else dim)
    elif prop == "bang":
        g.box(40, top - 9 + t % 2, 42, top - 4 + t % 2, glow)
        g.box(40, top - 2 + t % 2, 42, top + t % 2, glow)
    elif prop == "hearts":
        for i, x in enumerate((1, 41)):
            g.dots(x, top - 2 - (t + i * 2) % 6, HEART, ICE if i else "#a9b0bd")
    elif prop == "waves":
        for i in range(1 + t % 3):
            for x in (hx - 17 - i * 2, hx + 17 + i * 2):
                g.box(x, top + 5 - i, x, top + 9 + i, _mix(ICE, "#3d414c", i * 0.3))
    if live:                                    # he can see your screen right now
        g.box(1, 2, 7, 6, "#1d1f26")
        g.box(3, 3, 5, 5, CORAL if (tick // 8) % 2 else "#7a3531")
    return g.img


def sheet(scale: int = 4, bg: str = "#1b1d26", cols: int = 9) -> Image.Image:
    """All the poses in one picture, for checking the design."""
    poses = [dict(), dict(eyes="blink"), dict(mood="listening", prop="waves", tick=10), dict(mood="speaking", mouth=3), dict(mood="speaking", mouth=2, arms="wave"),
             dict(mood="thinking", prop="dots", look=(1, -1), tick=5), dict(mood="thinking", prop="laptop", arms="type", look=(0, 1)),
             dict(body="sleep", mood="asleep", eyes="closed", prop="zzz", tick=25), dict(mood="happy", eyes="happy", arms="up", prop="hearts", mouth=1),
             *[dict(body="walk", phase=i / 4) for i in range(4)], *[dict(body="climb", phase=i / 4, look=(1, -1)) for i in range(3)],
             *[dict(body="ceiling", phase=i / 4) for i in range(2)],
             dict(body="sit"), dict(body="crouch"), dict(body="jump", eyes="happy", mouth=2), dict(body="fall", eyes="wide", mouth=3), dict(body="hang", eyes="wide", mouth=3),
             dict(body="dance", phase=.25, eyes="happy", mouth=2), dict(body="stretch", phase=.25, eyes="closed"), dict(body="juggle", phase=.2, look=(0, -1)), dict(body="read", look=(0, 1)),
             dict(body="pushup", phase=.1, eyes="flat"), dict(mood="alert", eyes="wide", prop="bang"), dict(mood="error", eyes="x"), dict(prop="sign", text="24:59", arms="wave"),
             *[dict(outfit=o) for o in OUTFITS[1:]], dict(body="climb", outfit="santa", mood="speaking", mouth=2), dict(body="ceiling", outfit="cape", mood="listening", prop="waves"),
             dict(outfit="headset", prop="laptop", arms="type", live=True, tick=8)]
    out = Image.new("RGB", (W * scale * cols, H * scale * -(-len(poses) // cols)), bg)
    for i, p in enumerate(poses):
        im = draw(**p).resize((W * scale, H * scale), Image.NEAREST)
        out.paste(im, (i % cols * W * scale, i // cols * H * scale), im)
    return out
