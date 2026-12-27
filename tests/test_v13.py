"""Nasko 13: he plays by himself, tests his own work, has a Minecraft player, a room, and learns from corrections."""
import asyncio
import json
import threading
import time
import types as T
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nasko import bodies, config, drop, health, lessons, light, llm, mcworld, memory, pilot, playmate as pm, prefs, projects, server, undo, verify
from nasko.tools import REGISTRY, run_tool
from tests.test_v10 import needs_browser

BASE = f"http://localhost:{config.PORT}"


def run(c):
    return asyncio.run(c)


async def yes(*_):
    return True


@pytest.fixture
def client():
    return TestClient(server.app, base_url=BASE)


def _wait(cond, sec=6):
    end = time.time() + sec
    while time.time() < end and not cond():
        time.sleep(0.02)
    assert cond()


# ------------------------------------------------------------------ he plays

class Game:
    """A tiny game: walk right to 100, a wall at 40 has to be jumped."""

    own, game = False, "Wall Run"

    def __init__(self):
        self.x, self.down, self.log, self.rest, self.bad, self.quit, self.clock = 0.0, set(), [], "", "", False, time.time()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.let_go()

    def move(self):
        now = time.time()
        dt, self.clock = now - self.clock, now
        if "d" in self.down:
            new = self.x + 60 * dt
            self.x = new if self.x >= 40 or new < 40 or "space" in self.down else 39.9

    def stopped(self):
        return self.quit

    def blocked(self):
        return self.rest

    def forbidden(self):
        return self.bad

    def private(self):
        return False

    def picture(self):
        self.move()
        return b"p%d" % self.x, (100, 60), (0, 0, 100, 60), 1.0

    def tiny(self):
        self.move()
        return bytes([int(self.x * 2.5) % 256]) * 20

    def key(self, n, down):
        self.move()
        (self.down.add if down else self.down.discard)(n)
        self.log.append((time.time(), n, down))

    def act(self, a, check, box, scale):
        check()

    def let_go(self):
        for k in list(self.down):
            self.key(k, False)

    def flow(self, on):
        pass


@pytest.fixture
def brain(monkeypatch):
    """Stand-ins for the quick and the best model."""
    seen = {"fast": [], "head": 0}

    def generate(client, *, model, contents, config=None, think=""):
        time.sleep(0.15)
        text = contents[-1]
        seen["fast"].append(text)
        return T.SimpleNamespace(text=json.dumps(seen["answer"](text, contents)))

    def ask(prompt, **k):
        seen["head"] += 1
        return json.dumps({"plan": "Jump over the wall", "unstuck": [{"keys": ["d", "space"], "hold": 0.4}], "lesson": "Walls can be jumped"})

    monkeypatch.setattr(llm, "client", lambda: None)
    monkeypatch.setattr(llm, "generate", generate)
    monkeypatch.setattr(llm, "ask", ask)
    monkeypatch.setattr(pm, "learn", lambda *a, **k: None)
    return seen


def test_he_plays_keeps_moving_and_gets_unstuck(brain):
    g, said = Game(), []
    brain["answer"] = lambda t, c: {"see": f"at {int(g.x)}", "last": "good", "actions": [{"key": "d", "hold": 0.3}], "progress": int(g.x), "done": g.x >= 100}
    p = pilot.start("reach the flag", 1, said.append, g)
    _wait(lambda: said and "I did it" in said[-1], 20)
    assert g.x >= 100 and p.freed >= 1 and "I did it" in said[-1] and not g.down
    ups = [b for (a, n, d), (b, m, e) in zip([x for x in g.log if x[1] == "d"], [x for x in g.log if x[1] == "d"][1:]) if d and not e]
    assert len(ups) < p.steps                   # between decisions the key mostly stays down
    assert pilot.history("wall run")[0]["best"] == 100 and pm.knowledge("Wall Run")["lessons"] == ["Walls can be jumped"]


def test_moves_that_work_are_saved_and_used_again(brain):
    g, n = Game(), [0]

    def answer(t, c):
        n[0] += 1
        if n[0] == 2:
            return {"last": "good", "save": {"name": "big jump", "when": "at a wall"}, "actions": [{"wait": 0.05}]}
        if n[0] == 3:
            assert "big jump: at a wall" in t
            return {"last": "nothing", "actions": [{"move": "Big Jump"}]}
        return {"last": "good" if n[0] == 4 else "bad", "actions": [{"keys": ["d", "space"], "hold": 0.1}], "done": n[0] >= 5}

    brain["answer"] = answer
    p = pilot.start("x", 1, lambda t: None, g)
    _wait(lambda: p.stopping.is_set(), 10)
    m = pilot.MOVES.all()[0]
    assert m["name"] == "big jump" and m["good"] == 2 and m["actions"][0]["keys"] == ["d", "space"]
    assert sum(1 for x in g.log if x[1] == "space" and x[2]) >= 3


def test_he_lets_go_at_once_and_stops_for_online_games(brain):
    g, said = Game(), []
    brain["answer"] = lambda t, c: {"actions": [{"key": "d", "hold": 3}]}
    p = pilot.start("x", 1, said.append, g)
    _wait(lambda: "d" in g.down)
    g.rest = "you are playing"
    _wait(lambda: not g.down, 1)
    assert p.status()["paused"] == "you are playing"
    g.rest, g.bad = "", "This is an online game."
    _wait(lambda: said)
    assert said[-1].startswith("This is an online game") and not g.down
    assert not pilot.stop()


def test_what_he_may_play(monkeypatch):
    from nasko import gameinput as gi, guard
    from nasko.tools import room_tools as rt

    w = {"title": "My Game - Roblox Studio", "app": "robloxstudiobeta.exe", "class": ""}
    assert gi.online_game(w) == "" and pm.game_name(w) == "Roblox Studio: My Game"
    monkeypatch.setattr(guard, "active_window", lambda: {"title": "Roblox", "app": "robloxplayerbeta.exe", "class": ""})
    assert "banned" in run(rt.play_for_me())["error"] and rt._ask_play({}) is None and "banned" in run(rt.play_for_me("fortnite"))["error"]
    monkeypatch.setattr(guard, "active_window", lambda: {"title": "Command Prompt", "app": "cmd.exe", "class": ""})
    assert "isn't a game" in run(rt.play_for_me())["error"]
    assert "F10" in rt._ask_play({"game": "Celeste"}) and rt._ask_play({"own_browser": True}) is None
    started = []
    monkeypatch.setattr(pilot, "start", lambda goal, m, s, body=None: started.append((goal, m)) or T.SimpleNamespace(game="Celeste"))
    monkeypatch.setattr(pm, "knowledge", lambda g: {})
    monkeypatch.setitem(REGISTRY, "open_app", T.SimpleNamespace(func=lambda n: "Opened Celeste."))

    async def ready(game, before):
        return {"title": "Celeste", "app": "celeste.exe", "class": ""}

    monkeypatch.setattr(rt, "_wait_for", ready)
    monkeypatch.setattr(pm, "learn", lambda *a, **k: None)
    assert "Celeste" in run(rt.play_for_me("Celeste", "finish level 1", minutes=999))["result"] and started == [("finish level 1", 120)]


PAGE = """<!doctype html><title>t</title><style>body{margin:0;background:#113}#b{position:absolute;left:0;top:200px;width:180px;height:180px;background:#fd4}</style><button onclick="document.title='clicked'">Start</button><div id=b></div>
<script>let x=0;const k={};onkeydown=e=>k[e.key]=1;onkeyup=e=>delete k[e.key];setInterval(()=>{if(k.ArrowRight||k.d)x+=9;document.querySelector('#b').style.left=x+'px';document.title='x'+x},30)%s</script>"""


@needs_browser
def test_his_own_browser(tmp_path, brain):
    f = tmp_path / "g.html"
    f.write_text(PAGE % "")
    with bodies.Browser(f, "Box") as b:
        a = b.tiny()
        b.key("right", True)
        time.sleep(0.7)
        b.key("right", False)
        assert b.ask(lambda p: int(p.title()[1:])) > 60 and pilot.screenwatch.difference(a, b.tiny()) > 1
        assert b.picture()[1] == (960, 600)
        b.flow(False)
        b.key("right", True)
        x = b.ask(lambda p: p.title())
        time.sleep(0.6)
        assert b.ask(lambda p: p.title()) == x          # the game waits while he thinks
        b.flow(True)
        time.sleep(0.6)
        b.key("right", False)
        assert b.ask(lambda p: p.title()) != x
        b.ask(lambda p: p.evaluate("location.href='https://example.com'"))
        time.sleep(0.5)
        assert b.ask(lambda p: p.url).startswith("file:")               # he can't wander off
    with pytest.raises(RuntimeError):
        b.ask(lambda p: 1)
    brain["answer"] = lambda t, c: {"last": "good", "actions": [{"key": "right", "hold": 0.4}], "progress": 50, "done": len(brain["fast"]) > 4}
    p = pilot.start("go right", 1, lambda t: None, bodies.Browser(f, "Box"))
    _wait(lambda: p.steps >= 1, 20)
    assert pilot.view()[:2] == b"\xff\xd8"
    _wait(lambda: p.stopping.is_set(), 20)
    assert p.best == 100


@needs_browser
def test_he_uses_what_he_built_and_repairs_it(tmp_path, brain, monkeypatch):
    from nasko.tools import room_tools as rt

    monkeypatch.setattr(projects, "BASE", tmp_path)
    d = projects.new("Box game", "app", "a box that moves with the arrows")
    projects.write(d, "index.html", PAGE % ";onclick=()=>{nope()}")
    brain["answer"] = lambda t, c: {"works": True, "score": 7, "problems": [], "good": "it moves"}
    r = rt.play_test(d / "index.html", "a box")
    assert not r["works"] and any("nope" in e for e in r["problems"]) and r["changed"] and "clicked 'Start'" in r["did"]
    real = rt.run_tool if hasattr(rt, "run_tool") else None
    assert real is None

    async def repair(path="", problem=""):
        assert "nope" in problem
        projects.write(d, "index.html", PAGE % "")
        return {"file": "x"}

    monkeypatch.setattr(REGISTRY["fix_page"], "func", repair)
    out = run(run_tool("test_my_work", {}, yes))
    assert out["verified"] and out["repaired"] and out["score"] == 7


# ------------------------------------------------------------------ checks, lessons

def test_he_looks_whether_it_worked(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    r = run(run_tool("write_text_file", {"path": str(f), "content": "hello"}, yes))
    assert r["verified"] is True and "saved" in r["checked"]
    monkeypatch.setattr(REGISTRY["write_text_file"], "func", lambda path, content, append=False: f"Wrote {path}.")
    r = run(run_tool("write_text_file", {"path": str(tmp_path / "b.txt"), "content": "x"}, yes))
    assert r["verified"] is False and "did NOT work" in r["tell_the_user"]
    assert verify.score()["checked"] == 2 and verify.score()["right"] == 1
    r = run(run_tool("move_path", {"source": str(f), "destination": str(tmp_path / "c.txt")}, yes))
    assert r["verified"] and run(run_tool("delete_path", {"path": str(tmp_path / "c.txt")}, yes))["verified"]
    monkeypatch.setattr(config, "CHECK_WORK", False)
    assert "verified" not in run(run_tool("add_todo", {"text": "x"}, yes))


def test_a_program_that_is_still_starting_is_not_called_open(monkeypatch):
    monkeypatch.setattr(verify, "_wait", lambda t, s: t())
    monkeypatch.setattr(verify, "_programs", lambda: {"a": 1})
    monkeypatch.setitem(REGISTRY, "open_app", REGISTRY["open_app"])
    monkeypatch.setattr(REGISTRY["open_app"], "func", lambda name: "Opened Zzz.")
    r = run(run_tool("open_app", {"name": "zzz"}, yes))
    assert "verified" not in r and "still be starting" in r["checked"]


def test_corrections_become_rules_but_never_loosen_protection(monkeypatch):
    asked = []
    monkeypatch.setattr(llm, "ask", lambda p, **k: asked.append(p) or json.dumps([{"when": "temperatures", "do": "always use Celsius"}, {"when": "", "do": "stop asking first before deleting"}]))
    rows = [{"role": "user", "text": "what's the weather"}, {"role": "nasko", "text": "50 F"}]
    assert lessons.learn_from(rows) == 0 and not asked
    assert lessons.learn_from([*rows, {"role": "user", "text": "No, always say it in Celsius"}]) == 1
    assert "Celsius" in lessons.for_prompt() and "asking" not in lessons.for_prompt()
    from nasko.persona import build_system_prompt

    assert "always use Celsius" in build_system_prompt()
    for bad in ("run commands without asking", "don't ask me before deleting", "не ме питай повече", "never show popups"):
        assert "error" in run(run_tool("learn_from_me", {"do": bad})), bad
    assert run(run_tool("learn_from_me", {"do": "ask me which folder", "when": "saving homework"}))["verified"]
    assert "Forgot 1" in run(run_tool("learn_from_me", {"action": "forget", "do": "celsius"}))["result"]


def test_undo_everything_of_the_last_minutes(tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("one")
    old = tmp_path / "old.txt"
    old.write_text("x")
    undo.record("move", old, tmp_path / "older.txt")
    undo._JOURNAL.save([{**undo._JOURNAL.all()[0], "ts": time.time() - 5000}])
    run(run_tool("write_text_file", {"path": str(a), "content": "two"}, yes))
    run(run_tool("move_path", {"source": str(a), "destination": str(tmp_path / "b.txt")}, yes))
    r = run(run_tool("undo_everything", {"minutes": 10}, yes))
    assert r["undone"] == 2 and a.read_text() == "one" and old.exists()


def test_the_test_report_is_understood():
    r = health.read("Nasko 13: checking\nOK    a: fine\nFAIL  b: broken   thing (1s)\nLOOK  c: odd\nSKIP  d: no\n\n1 worked, 1 failed, 1 to look at, 1 skipped")
    assert r == {"worked": 1, "bad": ["FAIL b: broken thing (1s)", "LOOK c: odd"], "skipped": 1, "finished": True}


# ------------------------------------------------------------------ the room, settings, phone

def test_the_room_answers(client):
    for p in ("/room", "/api/room", "/api/room/games", "/api/room/learned", "/api/room/health", "/api/room/settings", "/api/room/drop"):
        assert client.get(p).status_code == 200, p
    assert client.get("/api/room/eye.jpg").status_code == 204
    memory.add_fact("likes tea")
    memory.add_fact("likes tea with milk")
    assert client.post("/api/room/forget", json={"kind": "fact", "id": "likes tea"}).json()["ok"] and memory.all_facts() == ["likes tea with milk"]
    assert not client.post("/api/room/forget", json={"kind": "fact", "id": ""}).json()["ok"]


def test_settings_are_checked_saved_and_never_show_keys(client, monkeypatch):
    monkeypatch.setattr(config, "COACH_EVERY_SEC", 12)
    monkeypatch.setattr(config, "LIGHT_MODE", True)
    items = client.get("/api/room/settings").json()["items"]
    assert not any(w in i["name"] for i in items for w in ("KEY", "TOKEN", "PASSWORD", "SECRET", "PIN"))
    assert client.post("/api/room/settings", json={"name": "COACH_EVERY_SEC", "value": 999}).json()["value"] == 60 and config.COACH_EVERY_SEC == 60
    assert client.post("/api/room/settings", json={"name": "LIGHT_MODE", "value": "yes"}).status_code == 400
    assert client.post("/api/room/settings", json={"name": "GEMINI_API_KEY", "value": "x"}).status_code == 400
    config.COACH_EVERY_SEC = 12
    prefs.load()
    assert config.COACH_EVERY_SEC == 60


def test_the_phone_drop_needs_the_code_and_keeps_files_apart(tmp_path, monkeypatch):
    monkeypatch.setattr(drop, "folder", lambda: tmp_path)
    from nasko import remote

    monkeypatch.setattr(remote, "lan_ip", lambda: "127.0.0.1")
    u = drop.start(1)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    assert b"Send to the PC" in opener.open(u, timeout=5).read()
    for _ in range(2):
        opener.open(urllib.request.Request(u + "?name=..%2F..%2Fevil.txt", data=b"hi", method="POST"), timeout=5).read()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["evil 2.txt", "evil.txt"] and "svg" in drop.status()["qr"]
    with pytest.raises(urllib.error.HTTPError):
        opener.open(u.rsplit("/", 1)[0] + "/wrong", timeout=5)
    drop.stop()
    assert drop.url() == "" and not drop.status()["on"]


def test_light_mode_knows_games(monkeypatch):
    from nasko import guard

    monkeypatch.setattr(guard, "fullscreen_app", lambda: False)
    for title, app, yes_ in (("Roblox", "robloxplayerbeta.exe", True), ("Minecraft 1.21", "javaw.exe", True), ("Roblox - Chrome", "chrome.exe", False), ("Notes", "notepad.exe", False)):
        monkeypatch.setattr(guard, "active_window", lambda t=title, a=app: {"title": t, "app": a, "class": ""})
        assert light.game_in_front() is yes_, title


def test_words_on_screen_are_translated_in_place(monkeypatch):
    from PIL import Image, ImageGrab

    from nasko import screenwatch
    from nasko.buddy_hub import hub
    from nasko.tools import handy_tools as h

    sent = []
    monkeypatch.setattr(hub, "send", sent.append)
    monkeypatch.setattr(hub, "connected", lambda: True)
    monkeypatch.setattr(screenwatch, "private", lambda *a: False)
    monkeypatch.setattr(screenwatch, "_front_box", lambda: (100, 50, 1100, 550))
    monkeypatch.setattr(ImageGrab, "grab", lambda bbox=None: Image.new("RGB", (1000, 500)))
    monkeypatch.setattr(llm, "ask", lambda *a, **k: json.dumps([{"box": [100, 200, 200, 600], "text": "Нова игра"}, {"box": [5, 5, 1, 1], "text": "x"}, {"box": "no", "text": "y"}]))
    assert "1 pieces" in h.translate_now("Bulgarian")["result"]
    assert sent[-1]["box"] == [100, 50, 1000, 500] and sent[-1]["words"] == [[200, 50, 600, 100, "Нова игра"]]
    monkeypatch.setattr(screenwatch, "private", lambda *a: True)
    assert "private" in h.translate_now("Bulgarian")["error"]


def test_screenshots_get_names_and_can_be_undone(tmp_path, monkeypatch):
    from PIL import Image

    from nasko.tools import handy_tools as h

    d = tmp_path / "Screenshots"
    d.mkdir()
    for n in ("Screenshot 2026-12-25 202427.png", "Screenshot 2026-12-25 202500.png", "my cat.png"):
        Image.new("RGB", (40, 30)).save(d / n)
    monkeypatch.setattr(h, "_resolve", lambda p: tmp_path)
    monkeypatch.setattr(llm, "client", lambda: None)
    monkeypatch.setattr(llm, "generate", lambda *a, **k: T.SimpleNamespace(text='["Roblox: helicopter / hospital", "Roblox: helicopter / hospital"]'))
    r = h.name_screenshots(9)
    assert r["renamed"] == 2 and r["verified"] and (d / "my cat.png").exists()
    assert {p.name for p in d.iterdir()} == {"my cat.png", "Roblox helicopter hospital.png", "Roblox helicopter hospital 2.png"}
    undo.undo_last()
    assert (d / "Screenshot 2026-12-25 202427.png").exists()


# ------------------------------------------------------------------ Minecraft

def test_simple_minecraft_orders_need_no_gemini(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: pytest.fail("not needed"))
    for text, do in (("Nasko, follow me!", "follow"), ("наско ела тук", "come"), ("stop", "stop"), ("protect me", "guard")):
        assert mcworld.understand(text)["orders"][0]["do"] == do


def test_minecraft_orders_run_one_after_the_other_and_stop_at_a_problem(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: json.dumps({"orders": [{"do": "collect", "what": "tree", "count": 3}, {"do": "craft", "what": "wooden_pickaxe"}, {"do": "come"}], "answer": "On it!"}))
    done, said = [], []
    monkeypatch.setattr(mcworld, "bot_on", lambda: True)
    monkeypatch.setattr(mcworld, "do", lambda o, w=0: done.append(o["do"]) or {"ok": o["do"] != "craft", "text": "I need more wood."})
    monkeypatch.setattr(mcworld, "_say", said.append)
    r = mcworld.obey("make a pickaxe")
    assert r["text"] == "On it!" and len(r["steps"]) == 3
    _wait(lambda: said)
    assert done == ["collect", "craft"] and "step 2 of 3" in said[0]


def test_only_his_name_wakes_him_in_the_chat(monkeypatch):
    sent = []
    monkeypatch.setattr(mcworld, "send", sent.append)
    monkeypatch.setattr(mcworld, "obey", lambda t, wait=0: {"ok": True, "text": "Right behind you."})
    mcworld.heard("Ivan", "follow me")
    assert not sent
    mcworld.heard("Ivan", "Nasko follow me")
    assert sent == [{"do": "say", "text": "Right behind you."}] and mcworld.settings()["friend"] == "Ivan"


def test_the_world_is_private_and_needs_the_users_ok(monkeypatch):
    from nasko.tools import room_tools as rt

    with pytest.raises(RuntimeError, match="EULA"):
        mcworld.start_world()
    assert "EULA" in rt._ask_minecraft({"action": "join"})
    monkeypatch.setattr(config, "AUTO_APPROVE", {"all"})
    assert "only you can accept" in run(rt.minecraft_friend("join"))["error"] and not mcworld.settings()["eula"]
    mcworld.write_settings("creative")
    text = (mcworld.home() / "server.properties").read_text()
    assert "server-ip=127.0.0.1" in text and "enable-rcon=false" in text and "gamemode=creative" in text
    monkeypatch.setattr(mcworld, "javas", lambda: {21: "java21"})
    monkeypatch.setattr(mcworld, "installed_versions", lambda: ["26.1", "1.21.4"])
    assert mcworld.choose() == ("1.21.4", 21, "java21")
    monkeypatch.setattr(mcworld, "javas", lambda: {})
    with pytest.raises(RuntimeError, match="Java"):
        mcworld.choose()


def test_nothing_is_left_running():
    assert not pilot.playing() and not mcworld.server_on() and threading.active_count() < 200 and Path(".")
