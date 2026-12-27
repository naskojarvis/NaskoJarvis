"""v8: how little Nasko moves, his own tools, watching the screen, learning by watching, finding by meaning, clips, study and goals."""
import asyncio
import json
import os
import random
import shutil
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from nasko import buddy_art as art, config, growth, llm, popups, proactive, screenwatch
from nasko.buddy_moves import ACTS, Mover, Win
from nasko.tools import REGISTRY, forge_tools as forge, gaming_tools as game, growth_tools as gt, meaning_tools as mean, run_tool, teach_tools as teach, todo_tools


def run(c):
    return asyncio.run(c)


async def yes(*_):
    return True


async def no(*_):
    return False


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(popups, "SESSIONS", [])


# ------------------------------------------------------------------ the character

def test_every_outfit_and_body_draws():
    for body in ("stand", "walk", "climb", "ceiling", "sit", "sleep", "crouch", "jump", "fall", "hang", "dance", "stretch", "juggle", "read", "pushup"):
        for outfit in art.OUTFITS:
            img = art.draw(body, outfit=outfit, phase=0.3, tick=7)
            assert img.size == (art.W, art.H) and img.getbbox()


def test_contact_points_match_the_movement_code():
    def touches(img, x0, x1, y0, y1):
        return any(img.getpixel((x, y))[3] for x in range(x0, x1) for y in range(y0, y1))

    assert touches(art.draw("walk", phase=0.1), 0, art.W, art.FEET, art.FEET + 1)
    assert touches(art.draw("ceiling", phase=0), 0, art.W, 0, art.GRIP + 1)
    assert touches(art.draw("climb"), art.WALL - 1, art.W, 0, art.H)


@pytest.mark.parametrize("seed", range(8))
def test_he_never_teleports_or_floats(seed):
    rng = random.Random(seed)
    m = Mover((0, 0, 1920, 1040), 3, rng)
    m.windows = [Win(1, 300, 300, 1100, 900), Win(2, 900, 600, 1700, 1040), Win(3, 1200, 180, 1800, 500)]
    prev = None
    for t in range(20 * 120):
        if m.idle or (m.mode == "ground" and not m.plan and not m.act):
            m.idea()
        if t == 1200:
            m.windows = m.windows[1:]
        m.track()
        m.step(0.05)
        assert -260 < m.x < 1980 and -400 < m.y < 1040
        if prev and m.mode != "jump":
            assert abs(m.x - prev[0]) + abs(m.y - prev[1]) < 80
        w = m.window(m.perch)
        if m.mode == "ground" and w:
            assert abs(m.y + m.feet_off - w.t) < 4
        prev = (m.x, m.y)


def test_he_rides_a_window_and_falls_when_it_closes():
    m = Mover((0, 0, 1920, 1040), 3, random.Random(1))
    m.windows = [Win(5, 400, 500, 1200, 900)]
    m.x, m.y, m.mode, m.perch = 700.0, 500 - (art.FEET + 1) * 3.0, "ground", 5
    m.track()
    m.windows = [Win(5, 460, 540, 1260, 940)]
    m.track()
    assert (m.x, m.y) == (760, 540 - (art.FEET + 1) * 3)
    m.windows = []
    m.track()
    assert m.mode == "air"
    for _ in range(100):
        m.step(0.05)
    assert m.mode == "ground" and m.y == m.floor


def test_thrown_he_comes_down_and_every_trick_ends():
    m = Mover((0, 0, 1920, 1040), 3, random.Random(1))
    m.throw(-5000, -5000)
    for _ in range(300):
        m.step(0.05)
    assert m.mode == "ground"
    for act in ACTS:
        m.do(act)
        for _ in range(400):
            m.look()
            m.step(0.05)
        assert m.idle, act


# ------------------------------------------------------------------ his own tools
GOOD = '''# test: {"celsius": 20}
def to_kelvin(celsius: float, places: int = 1) -> str:
    """Convert Celsius to Kelvin.

    Args:
        celsius: The temperature.
        places: Decimals.
    """
    return f"{round(celsius + 273.15, places)} K"
'''


def test_he_makes_keeps_and_runs_a_tool(monkeypatch):
    answers = iter(["def nope(): pass", f"Here:\n```python\n{GOOD}```"])
    monkeypatch.setattr(llm, "ask", lambda *a, **k: next(answers))
    asked = []

    async def ok(q, *_):
        asked.append(q)
        return True

    res = run(run_tool("make_tool", {"goal": "celsius to kelvin", "name": "to kelvin"}, ok))
    assert "293.1" in res["result"] and "Kelvin" in asked[0] and "def to_kelvin" in asked[0] and "only reads" in asked[0]
    try:
        assert run(run_tool("use_tool", {"name": "to_kelvin", "args_json": '{"celsius": "0"}'}))["result"].startswith("273.")
        assert REGISTRY["to_kelvin"].properties["celsius"] == {"type": "NUMBER", "description": "The temperature."}
        path = config.DATA_DIR / "my_tools" / "to_kelvin.py"
        path.write_text(GOOD.replace("273.15", "0"))                        # changed behind our back
        assert "changed" in run(run_tool("to_kelvin", {"celsius": 1}))["error"]
        assert "result" in run(run_tool("my_tools", {"action": "remove", "name": "to_kelvin"}, yes)) and "to_kelvin" not in REGISTRY
    finally:
        REGISTRY.pop("to_kelvin", None)


def test_a_declined_tool_never_runs(monkeypatch, tmp_path):
    flag = tmp_path / "ran"
    monkeypatch.setattr(llm, "ask", lambda *a, **k: f'# test: {{}}\nopen({str(flag)!r}, "w").write("x")\ndef bad_one() -> str:\n    """Bad."""\n    return "x"\n')
    assert "didn't keep" in run(run_tool("make_tool", {"goal": "x", "name": "bad_one"}, no))["result"]
    assert not flag.exists() and "bad_one" not in REGISTRY and not list((tmp_path / "my_tools").glob("*.py"))


def test_code_check_finds_what_a_tool_can_do():
    def look(body, imports=""):
        return forge.inspect_code(f'{imports}\ndef t_one(a: str) -> str:\n    """Do it."""\n    {body}\n', "t_one")["risks"]

    assert look("return a") == []
    assert "run programs" in look("return subprocess.run(a)", "import subprocess") and "contact websites" in look("return requests.get(a).text", "import requests")
    assert "write files" in look("open(a, 'w').write('x')") and "write files" not in look("return open(a, encoding='utf-8').read()")
    assert look("return __builtins__") and look("return os.execv(a, [])", "import os")
    for bad in ("def t_one(a):\n    '''x'''", "def t_one(*a):\n    '''x'''", "x=", "import surely_not_there\ndef t_one(a: str) -> str:\n    '''x'''"):
        with pytest.raises(ValueError):
            forge.inspect_code(bad, "t_one")


def test_own_tools_dont_see_keys_and_cant_replace_builtins(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-1")
    monkeypatch.setenv("SOME_TOKEN", "secret-2")
    assert "secret" not in json.dumps({k: v for k, v in forge._clean_env().items() if "secret-" in v})
    assert "built-in" in run(run_tool("make_tool", {"goal": "x", "name": "set_volume"}, yes))["result"]


# ------------------------------------------------------------------ watching the screen

def test_private_windows_are_skipped(monkeypatch):
    for title, hidden in (("KeePassXC", True), ("Моята банка - Chrome", True), ("New tab - Google Chrome (Incognito)", True), ("main.py - Visual Studio Code", False)):
        monkeypatch.setattr("nasko.guard.active_window", lambda t=title: {"title": t, "app": "", "class": ""})
        assert screenwatch.private() is hidden, title


def test_watching_sends_frames_and_speaks_up_once(monkeypatch):
    pics = [bytes([0]) * 1296, bytes([90]) * 1296]
    n, sent, said = [0], [], []

    class Bridge:
        _speaking = False

        async def send_frame(self, j):
            sent.append(j)

        async def send_text(self, t):
            said.append(t)

    def grab():
        n[0] += 1
        return b"jpeg", pics[n[0] > 2]

    monkeypatch.setattr(screenwatch, "grab", grab)
    monkeypatch.setattr(screenwatch, "private", lambda asleep=False: False)
    monkeypatch.setattr(screenwatch, "_notice", lambda j: ("A red error: missing bracket", "coding"))
    monkeypatch.setattr(config, "WATCH_CHECK_SEC", 0)
    monkeypatch.setattr(config, "WATCH_EVERY_SEC", 0)
    monkeypatch.setattr(popups, "SESSIONS", [NS(bridge=Bridge())])
    real = asyncio.sleep
    monkeypatch.setattr(screenwatch.asyncio, "sleep", lambda s: real(0.01))

    async def go():
        screenwatch.start(1, True)
        await real(0.4)
        assert screenwatch.is_on()
        screenwatch.stop()
        await real(0.05)

    run(go())
    assert 1 <= len(sent) < n[0] and len(said) == 1 and "missing bracket" in said[0] and not screenwatch.is_on()


def test_watch_screen_asks_first():
    assert "OK" in run(run_tool("watch_screen", {}, None))["error"] or "declined" in run(run_tool("watch_screen", {}, no))["error"]
    assert not screenwatch.is_on()


# ------------------------------------------------------------------ learning by watching

def test_recorder_writes_down_steps_but_no_password(monkeypatch):
    win = {"app": "notepad.exe", "title": "Untitled - Notepad", "rect": [100, 100, 900, 700]}
    secret = [False]
    monkeypatch.setattr(teach, "window_at", lambda x=None, y=None: win)
    monkeypatch.setattr(teach, "in_password_box", lambda: secret[0])
    r, t = teach.Recorder("x"), time.time()
    k = lambda name, char=None, vk=None: r._name(NS(name=name, char=char, vk=vk) if name else NS(char=char, vk=vk))
    for e in [("click", 150, 160, "left", True, t), ("click", 150, 160, "left", False, t), ("press", k(None, "H"), t), ("press", k(None, "i"), t), ("press", k("space"), t), ("press", "x", t),
              ("press", k("backspace"), t), ("press", k("ctrl_l"), t), ("press", k(None, "\x13", 83), t), ("release", "ctrl", t), ("press", k("enter"), t)]:
        r.take(e)
    secret[0] = True
    for ch in "hunter2":
        r.take(("press", ch, t))
    r.flush()
    assert [s["do"] for s in r.steps] == ["click", "type", "keys", "keys", "secret"]
    assert (r.steps[0]["x"], r.steps[0]["y"]) == (50, 60) and r.steps[1]["text"] == "Hi " and r.steps[2]["keys"] == "ctrl+s"
    assert "hunter2" not in json.dumps(r.steps)
    assert "Type: Hello " in teach.describe(r.steps, {"hi": "Hello"})


def test_double_click_and_own_window(monkeypatch):
    win = {"app": "a.exe", "title": "A", "rect": [0, 0, 500, 500]}
    monkeypatch.setattr(teach, "window_at", lambda x=None, y=None: win)
    r, t = teach.Recorder("x"), time.time()
    for i in range(2):
        r.take(("click", 10, 10, "left", True, t + i / 10))
        r.take(("click", 10, 10, "left", False, t + i / 10 + 0.05))
    win["title"] = "NaskoJarvis"
    r.take(("click", 10, 10, "left", True, t + 5))
    r.take(("click", 10, 10, "left", False, t + 5))
    assert len(r.steps) == 1 and r.steps[0]["times"] == 2


def test_repeat_shows_every_step_before_running():
    teach.LEARNED.add({"name": "weekly report", "steps": [{"do": "type", "text": "week 51"}, {"do": "keys", "keys": "enter"}], "ts": 0})
    q = teach._repeat_question({"name": "report", "replace_json": '{"51": "52"}'})
    assert "week 52" in q and "Press enter" in q
    with pytest.raises(ValueError):
        teach._repeat_question({"name": "something else"})


# ------------------------------------------------------------------ finding by meaning

def test_find_by_meaning(monkeypatch, tmp_path):
    from PIL import Image

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.txt").write_text("The class goes to the mountains by bus on Friday")
    (docs / "b.txt").write_text("Invoice for two chairs")
    (docs / ".env").write_text("KEY=1")
    Image.new("RGB", (50, 50), "red").save(docs / "p.jpg")
    seen = []

    def fake(items, query=False):
        out = []
        for it in items:
            text = "photo" if isinstance(it, bytes) else it if isinstance(it, str) else it[1]
            seen.append(text)
            v = np.array([sum(w in text.lower() for w in ("mountain", "bus", "trip", "class")), sum(w in text.lower() for w in ("invoice", "chair", "pay")), text == "photo", 0.01], dtype=np.float32)
            out.append(v / np.linalg.norm(v))
        return out

    monkeypatch.setattr(mean, "_embed", fake)
    monkeypatch.setattr(proactive, "idle_seconds", lambda: 0)
    assert "haven't learned" in mean.search_by_meaning("x")["error"]
    mean.PLACES.add({"path": str(docs), "what": "both"})
    assert "3 files" in mean.refresh() and not any("KEY=1" in s for s in seen)
    assert mean.search_by_meaning("the trip")["files"][0]["path"].endswith("a.txt")
    assert mean.search_by_meaning("what must I pay")["files"][0]["path"].endswith("b.txt")
    n = len(seen)
    mean.refresh()
    assert len(seen) == n                            # nothing changed, nothing sent again
    (docs / "b.txt").unlink()
    assert "2 files" in mean.refresh()


# ------------------------------------------------------------------ gaming

@pytest.mark.skipif(not os.environ.get("DISPLAY") or not shutil.which("Xvfb"), reason="needs a screen")
def test_clip_that_for_real(monkeypatch, tmp_path):
    import subprocess

    class Ear:
        error = ""

        def __init__(self, *a):
            pass

        def between(self, a, b):
            t = np.arange(round((b - a) * 48000))
            return np.stack([np.sin(t / 20) * 9000] * 2, 1).astype("<i2")

        def stop(self):
            pass

    monkeypatch.setattr(game, "Loopback", Ear)
    monkeypatch.setattr(game, "save_dir", lambda n: tmp_path)
    assert "From now on" in run(run_tool("clip_that", {}, yes))["result"]
    try:
        time.sleep(9)
        res = run(run_tool("clip_that", {"seconds": 6}, no))["result"]          # already on: no question
        clip = next(tmp_path.glob("clip_*.mp4"))
        info = subprocess.run([game.ffmpeg(), "-hide_banner", "-i", str(clip)], capture_output=True, text=True).stderr
        assert "last 6 seconds:" in res and "Video: h264" in info and "Audio: aac" in info and "Duration: 00:00:0" in info
        folder = game._replay["dir"]
    finally:
        game.replay_stop()
    assert not game.replay_on() and not folder.exists()


def test_minecraft_places_and_portals():
    assert game.minecraft("portal", "to nether", x=-800, z=1600)["result"] == "Nether: -100, 200"
    assert game.minecraft("portal", "to overworld", x=10, z=-3)["result"] == "Overworld: 80, -24"
    game.minecraft("save", "home", x=10, y=70, z=20)
    assert "home: 10, 70, 20" in game.minecraft("places")["places"][0]
    assert "Forgot" in game.minecraft("forget", "home")["result"]


# ------------------------------------------------------------------ levels, study, goals

def test_levels_and_streak(monkeypatch):
    from nasko import buddy_hub

    assert [growth.level(x) for x in (0, 49, 50, 149, 150, 299, 300)] == [1, 1, 2, 2, 3, 3, 4]
    events = []
    monkeypatch.setattr(growth.bus, "emit", lambda t, **d: events.append((t, d)))
    todo_tools.add_todo("call Ivan")
    todo_tools.complete_todo("ivan")
    assert growth.total() == 10 and growth.status()["day_streak"] == 1
    growth.add(45, "x")
    assert any(t == "level" and d["level"] == 2 for t, d in events)
    assert buddy_hub


def test_study_round(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: '[{"q": "Capital of France?", "a": "Paris"}, {"q": "2+2?", "a": "4"}, {"bad": 1}]')
    assert "Made 2" in gt.study("make", deck="Test", source="basics")["result"]
    c = gt.study("next", deck="test")
    assert c["left"] == 2
    gt.study("answer", card_id=c["card_id"], right=True)
    other = gt.study("next")
    assert other["left"] == 1 and other["card_id"] != c["card_id"]
    gt.study("answer", card_id=other["card_id"], right=False)
    assert "Nothing left" in gt.study("next", deck="test")["result"] and growth.total() == 2


def test_goals(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: '["Pick a race", "Run 3 km"]')
    gt.goal("add", "Run a 5k", by="June")
    assert "Next: Run 3 km" in gt.goal("done")["result"]
    assert "Goal reached" in gt.goal("done", step="run")["result"] and growth.total() == 65


def test_work_through_runs_all_and_reports(monkeypatch):
    from nasko import tasks

    async def execute(goal, confirm=None, extra=""):
        if "bad" in goal:
            raise RuntimeError("no internet")
        return "gemini", "ok " + goal

    monkeypatch.setattr(tasks, "execute", execute)

    async def go():
        assert "2 jobs" in await gt.work_through(["one thing", "bad thing"])
        await asyncio.sleep(0.1)

    run(go())
    t = next(t for t in tasks.TASKS.values() if t.goal.startswith("2 jobs"))
    assert "1. Done" in t.result and "2. Failed" in t.result and t.status == "done"


def test_the_ui_and_character_know_the_new_messages():
    ui = (config.WEB_DIR / "app.js").read_text(encoding="utf-8")
    buddy = Path(config.ROOT / "nasko" / "buddy.py").read_text(encoding="utf-8")
    assert "case 'watching'" in ui and "watch_stop" in ui
    for kind in ("sign", "stats", "caption", "watching", "level"):
        assert f'"{kind}"' in buddy
