"""Nasko 12: the media player, talking on without the live voice, keyboard, playing together, backups, the last minutes of the screen."""
import asyncio
import json
import subprocess
import time
import types as T
from pathlib import Path

import numpy as np
import pytest

from nasko import backup_voice, backups, config, gameinput, guard, instant, llm, magic, playmate, player as pl, recall, screenwatch
from nasko.tools.common import ffmpeg


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from nasko import server

    return TestClient(server.app, base_url=f"http://localhost:{config.PORT}")


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ models

def test_big_jobs_try_the_best_models_first():
    names = llm.models_for(config.TEXT_MODEL)
    assert names[:3] == ["gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash"] and len(set(names)) == len(names)
    assert llm.models_for(config.FAST_MODEL)[0] == config.FAST_MODEL


def _loud(seconds, level=6000):
    t = np.arange(int(16000 * seconds)) / 16000
    return (np.sin(t * 1500) * level).astype("<i2").tobytes()


def _chunks(raw, n=3200):
    return [raw[i:i + n] for i in range(0, len(raw), n)]


def test_the_simple_voice_hears_whole_sentences():
    ear, got = backup_voice.Ear(), []
    for c in _chunks(bytes(16000 * 2) + _loud(1.2) + bytes(32000 * 2)):
        if (s := ear.feed(c)):
            got.append(s)
    assert len(got) == 1 and 1.2 <= len(got[0]) / 32000 <= 3
    ear = backup_voice.Ear()                        # a click of the mouse is not a sentence
    assert not any(ear.feed(c) for c in _chunks(bytes(16000) + _loud(0.15) + bytes(64000)))


def test_the_simple_voice_answers_uses_tools_and_speaks(monkeypatch):
    from google.genai import types

    asked = []

    async def fake(gemini, *, model, contents, config=None, think=""):
        asked.append(contents)
        parts = [types.Part(function_call=types.FunctionCall(name="get_datetime", args={}))] if len(asked) == 1 else [types.Part(text="[heard: what time is it]\nIt is noon.")]
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=parts))])

    monkeypatch.setattr(llm, "agenerate", fake)
    monkeypatch.setattr(llm, "client", lambda: None)
    from nasko.video import voice

    monkeypatch.setattr(voice, "speak", lambda *a, **k: (np.ones(2400, "<i2"), "x"))

    async def go():
        s = backup_voice.BackupSession(types.LiveConnectConfig(system_instruction="hi", tools=[types.Tool(function_declarations=[{"name": "get_datetime", "description": "time", "behavior": "BLOCKING"}])]), "Charon")
        for c in _chunks(_loud(1.0) + bytes(64000)):
            await s.send_realtime_input(audio=types.Blob(data=c, mime_type="audio/pcm;rate=16000"))
        out = []
        while True:
            m = [m async for m in s.receive()][0]
            out.append(m)
            if m.tool_call:
                c = m.tool_call.function_calls[0]
                await s.send_tool_response(function_responses=[types.FunctionResponse(id="old", name="x", response={}), ][:1])       # a late answer to something else
                await s.send_tool_response(function_responses=[types.FunctionResponse(id=c.id, name=c.name, response={"result": "12:00"})])
            if m.server_content and m.server_content.turn_complete:
                return s, out

    s, out = run(go())
    assert any(m.server_content and m.server_content.input_transcription and m.server_content.input_transcription.text == "what time is it" for m in out)
    assert any(m.server_content and m.server_content.output_transcription and m.server_content.output_transcription.text == "It is noon." for m in out)
    assert any(m.data for m in out) and len(s.past) == 2
    assert asked[1][-1].parts[0].function_response.response == {"result": "12:00"}


def test_when_all_live_voices_are_over_the_limit_he_talks_on(monkeypatch):
    from nasko import live
    from nasko.live import LiveBridge

    monkeypatch.setattr(live, "_resting", {})
    tried, toasts = [], []

    class CM:
        async def __aenter__(self):
            raise RuntimeError("1011 None. You exceeded your current quota")

        async def __aexit__(self, *a):
            pass

    client = T.SimpleNamespace(aio=T.SimpleNamespace(live=T.SimpleNamespace(connect=lambda model, config: tried.append(model) or CM())))

    async def send(d):
        toasts.append(d)

    async def go():
        b = LiveBridge(send, send, T.SimpleNamespace(deny_all=lambda: None))
        for _ in range(2):
            async with b.open(client) as s:
                assert isinstance(s, backup_voice.BackupSession)
        return b

    b = run(go())
    assert b.model == backup_voice.NAME and len(tried) == len(set(tried)) >= 4         # each model is asked once, and not again right away
    assert any("simple voice" in d.get("text", "") for d in toasts)


# ------------------------------------------------------------------ player

PAGE = "<script>var ytInitialData = " + json.dumps({"a": [
    {"videoRenderer": {"videoId": "aaaaaaaaaaa", "title": {"runs": [{"text": "Blinding Lights (Karaoke)"}]}, "ownerText": {"runs": [{"text": "Sing"}]}, "lengthText": {"simpleText": "3:22"}, "viewCountText": {"simpleText": "9,000,000 views"}}},
    {"videoRenderer": {"videoId": "bbbbbbbbbbb", "title": {"runs": [{"text": "The Weeknd - Blinding Lights (Official Audio)"}]}, "ownerText": {"runs": [{"text": "TheWeekndVEVO"}]}, "lengthText": {"simpleText": "3:22"}, "viewCountText": {"simpleText": "900,000,000 views"}}},
    {"videoRenderer": {"videoId": "ccccccccccc", "title": {"runs": [{"text": "Blinding Lights 10 hours"}]}, "ownerText": {"runs": [{"text": "Loop"}]}, "lengthText": {"simpleText": "10:00:00"}}}]}) + ";</script>"


def test_the_original_song_is_found_first(monkeypatch):
    monkeypatch.setattr(pl.requests, "get", lambda url, **k: T.SimpleNamespace(text=PAGE, status_code=200))
    got = pl.youtube("the weeknd blinding lights")
    assert got[0]["src"] == "bbbbbbbbbbb" and got[0]["seconds"] == 202 and got[0]["picture"].startswith("https://i.ytimg.com/")
    monkeypatch.setattr(pl.requests, "get", lambda url, **k: T.SimpleNamespace(text=PAGE, status_code=401 if "bbbbb" in str(k.get("params")) else 200))
    assert all(t["src"] != "bbbbbbbbbbb" for t in pl.youtube("the weeknd blinding lights"))        # the owner doesn't allow it here


class Page:
    def __init__(self):
        self.sent, self.inbox = [], asyncio.Queue()

    async def send_text(self, t):
        self.sent.append(json.loads(t))

    async def receive_text(self):
        return json.dumps(await self.inbox.get())


@pytest.fixture
def music(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    p = pl.Player()
    p.endless = False
    p._loaded = True
    monkeypatch.setattr(pl, "player", p)
    monkeypatch.setattr(pl.desktop, "open_app", lambda n: None)
    return p


def test_a_queue_plays_through_and_survives_a_song_that_refuses(music, monkeypatch):
    monkeypatch.setattr(pl, "youtube", lambda q, video=False, n=5: [pl.track("youtube", f"{q[:5]}-one", q), pl.track("youtube", f"{q[:5]}-two", q)])

    async def go():
        page = Page()
        task = asyncio.create_task(music.serve(page))
        await asyncio.sleep(0.01)
        assert await music.start([pl.wish("Alpha", "A"), pl.wish("Beta", "B")])
        assert music.now["src"] == "A Alp-one" and page.sent[-1]["type"] in ("play", "state")
        await page.inbox.put({"type": "failed", "id": music.now["id"]})
        await asyncio.sleep(0.05)
        assert music.now["src"] == "A Alp-two"
        await page.inbox.put({"type": "ended", "id": music.now["id"]})
        await asyncio.sleep(0.1)
        assert music.now["title"] == "Beta" and music.playing
        assert "Paused" in await music.command("pause") and not music.playing
        await music.voice(True)
        assert page.sent[-1] == {"type": "volume", "volume": 80, "quiet": True}
        assert "liked" in await music.command("like") and pl.playlist("liked")[0]["title"] == "Beta"
        await music.command("previous")
        await page.inbox.put({"type": "ended", "id": "someone else"})       # old news is ignored
        await asyncio.sleep(0.02)
        assert music.at == 0
        await music.go(1)
        await music.go(1)
        assert not music.playing
        task.cancel()

    run(go())
    assert [t["title"] for t in pl.PLAYED.all()][:1] == ["Alpha"]


def test_the_newest_window_makes_the_sound(music):
    async def go():
        a, b = Page(), Page()
        ta = asyncio.create_task(music.serve(a))
        await asyncio.sleep(0.01)
        tb = asyncio.create_task(music.serve(b))
        await asyncio.sleep(0.01)
        assert a.sent[-1]["type"] == "elsewhere"
        await music.start([pl.track("radio", "http://x/y", "Radio")])
        assert any(m["type"] == "play" for m in b.sent) and not any(m["type"] == "play" for m in a.sent)
        ta.cancel(), tb.cancel()

    run(go())


def test_own_files_are_served_by_number_only(music, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from nasko import player_api

    app = FastAPI()
    app.include_router(player_api.router)
    old, player_api.player = player_api.player, music
    try:
        f, secret = tmp_path / "song.mp3", tmp_path / ".env"
        f.write_bytes(b"x" * 100)
        secret.write_text("KEY=1")
        music.queue = [pl.track("file", str(f), "song"), pl.track("file", str(secret), "env")]
        c = TestClient(app)
        r = c.get(f"/player/file/{music.queue[0]['id']}", headers={"Range": "bytes=0-9"})
        assert r.status_code == 206 and len(r.content) == 10
        assert c.get(f"/player/file/{music.queue[1]['id']}").status_code == 404 and c.get("/player/file/nope").status_code == 404
        assert "src" in music.outside(music.queue[0]) and str(tmp_path) not in music.outside(music.queue[0])["src"]
    finally:
        player_api.player = old


def test_playlists_have_no_doubles(music):
    t = pl.track("youtube", "abc", "Song")
    assert pl.keep("Gym", [t, ]) == 1 and pl.keep("gym", [t]) == 0 and pl.like(t) and not pl.like(t)


@pytest.mark.parametrize("said, tool, args", [
    ("play Blinding Lights", "play_song", {"what": "Blinding Lights"}), ("Nasko, play sad songs", "play_song", {"what": "sad songs", "kind": "mix"}),
    ("play radio nova", "play_song", {"what": "radio nova", "kind": "radio"}), ("пусни песента Високо", "play_song", {"what": "Високо"}),
    ("let's play a game", "play_game", {}), ("stop playing", "play_along", {"action": "stop"}), ("next song", "media_control", {"action": "next"}), ("pause", "media_control", {"action": "play_pause"})])
def test_music_and_games_need_no_gemini(said, tool, args):
    assert instant.parse(said) == (tool, args)


@pytest.mark.parametrize("said", ["play with me", "play it", "play chess", "play against me in pong", "play minecraft with me"])
def test_playing_together_is_not_a_song(said):
    assert (instant.parse(said) or ("", ""))[0] != "play_song"


def test_media_keys_go_to_his_own_player_first(music, monkeypatch):
    from nasko.tools import input_tools

    music.queue, music.at, music.playing, music.pages = [pl.track("radio", "http://x", "R")], 0, True, [Page()]
    assert run(input_tools.media_control("pause")) == "Paused."


# ------------------------------------------------------------------ keyboard

def test_shortcuts_are_checked():
    assert magic.tidy_combo("Control + Alt + M") == "ctrl+alt+m" and magic.tidy_combo("F9") == "f9"
    for bad in ("m", "shift+m", "ctrl+c", "alt+f4", "ctrl", config.MAGIC_KEY, config.HOTKEY, "a+b"):
        with pytest.raises(ValueError):
            magic.tidy_combo(bad)


def test_a_shortcut_fires_once_until_it_is_let_go(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    magic.HOTKEYS.add({"keys": "ctrl+alt+m", "do": "play my music"})
    ran = []
    monkeypatch.setattr(magic, "_run", lambda do: ran.append(do))
    k = lambda n: T.SimpleNamespace(name=n, char=None, vk=None)  # noqa: E731
    m = T.SimpleNamespace(name=None, char="m", vk=None)
    for _ in range(2):
        for x in (k("ctrl_l"), k("alt_l"), m, m, m):
            magic._press(x)
        for x in (m, k("alt_l"), k("ctrl_l")):
            magic._release(x)
    time.sleep(0.05)
    assert ran == ["play my music"] * 2


def test_the_menu_works_on_the_highlighted_text(monkeypatch):
    from nasko.buddy_hub import hub

    sent = []
    monkeypatch.setattr(hub, "send", sent.append)
    monkeypatch.setattr(llm, "ask", lambda p, **k: "Hello world")
    magic._menu.update(id="m1", text="helo wrld", window={}, answer="")
    magic.picked("other", "fix")
    assert not sent
    magic.picked("m1", "fix")
    assert sent[-1]["text"] == "Hello world" and ["put", "Put it in"] in sent[-1]["buttons"]
    magic.picked("m1", "explain")
    assert sent[-1]["buttons"] == [["copy", "Copy"]]


# ------------------------------------------------------------------ playing together

@pytest.mark.parametrize("title, app, off", [("Roblox", "RobloxPlayerBeta.exe", True), ("VALORANT", "valorant-win64-shipping.exe", True), ("Counter-Strike 2", "cs2.exe", True), ("Minecraft 1.21.4 - Singleplayer", "javaw.exe", False),
                                             ("Minecraft 1.21.4 - Multiplayer (3rd-party Server)", "javaw.exe", True), ("Minecraft 1.21.4 - Multiplayer (LAN)", "javaw.exe", False), ("Celeste", "celeste.exe", False)])
def test_his_hands_stay_off_online_games(title, app, off):
    assert bool(gameinput.online_game({"title": title, "app": app})) is off


def test_only_small_harmless_actions_get_through():
    got = playmate.clean([{"key": "w", "hold": 99}, {"key": "win"}, {"key": "t"}, {"key": "enter"}, {"keys": ["alt", "f4"]}, {"turn": [99999, 0]}, {"text": "/op me"}, {"mouse": "left"}, {"key": "rm -rf"}, "x"])
    assert got == [{"do": "keys", "keys": ["w"], "hold": 3}, {"do": "turn", "x": 2500, "y": 0, "hold": 0}, {"do": "mouse", "button": "left", "hold": 0.08}]
    assert sum(a["hold"] for a in playmate.clean([{"key": "w", "hold": 3}] * 6)) <= 9 and playmate.clean("w") == []


class NoHands:
    def __init__(self, *_):
        import threading

        self.stop, self.taken = threading.Event(), False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        gameinput.release_all()

    def busy(self, *_):
        return self.taken


@pytest.fixture
def game(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    w = {"title": "Celeste", "app": "celeste.exe", "class": ""}
    monkeypatch.setattr(guard, "active_window", lambda: dict(w))
    monkeypatch.setattr(gameinput, "Hands", NoHands)
    monkeypatch.setattr(playmate, "_picture", lambda: (b"j", (100, 60), (0, 0, 200, 120), 2.0))
    pressed = []
    monkeypatch.setattr(gameinput, "key", lambda n, d: pressed.append((n, d)))
    return w, pressed


def _wait(cond, sec=4):
    end = time.time() + sec
    while time.time() < end and not cond():
        time.sleep(0.02)
    assert cond()


def test_he_plays_learns_and_lets_go(game, monkeypatch):
    w, pressed = game
    said, asked = [], []

    def ask(prompt, **k):
        asked.append(prompt)
        return json.dumps({"see": "a gap", "actions": [{"key": "right", "hold": 0.03}, {"key": "win"}], "say": "Jumping!", "lesson": "Spikes kill at once", "done": len(asked) == 3})

    monkeypatch.setattr(llm, "ask", ask)
    playmate.begin("reach the top", "together", 1, said.append)
    _wait(lambda: not playmate.running())
    assert ("right", True) in pressed and not any(n == "win" for n, _ in pressed) and said[-1] == "Done: reach the top"
    assert playmate.knowledge("Celeste")["lessons"] == ["Spikes kill at once"] and "Spikes kill at once" in asked[-1]


def test_he_stops_when_the_game_turns_out_to_be_online(game, monkeypatch):
    w, pressed = game
    w["title"] = "Roblox"
    said = []
    monkeypatch.setattr(llm, "ask", lambda *a, **k: pytest.fail("no picture may be sent"))
    playmate.begin("win", "together", 1, said.append)
    _wait(lambda: not playmate.running())
    assert not pressed and "banned" in said[-1]


def test_coaching_never_presses_anything(game, monkeypatch):
    w, pressed = game
    w["title"] = "Roblox"
    said = []
    monkeypatch.setattr(config, "COACH_EVERY_SEC", 1)
    monkeypatch.setattr(playmate, "_show", lambda *a: None)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: json.dumps({"say": "Fuel is low!", "actions": [{"key": "w"}]}))
    playmate.begin("warn me about fuel", "coach", 1, said.append)
    _wait(lambda: said)
    playmate.stop()
    _wait(lambda: not playmate.running())
    assert said[0] == "Fuel is low!" and not pressed


def test_the_play_tool_refuses_online_games_and_asks_otherwise(monkeypatch):
    from nasko.tools import play_tools as pt

    monkeypatch.setattr(guard, "active_window", lambda: {"title": "Roblox", "app": "robloxplayerbeta.exe", "class": ""})
    r = run(pt.play_along("fly the helicopter"))
    assert "banned" in r["error"] and pt._may_play({"action": "start"}) is None
    monkeypatch.setattr(guard, "active_window", lambda: {"title": "Celeste", "app": "celeste.exe", "class": ""})
    assert "Celeste" in pt._may_play({"action": "start"}) and "F10" in pt._may_play({}) and pt._may_play({"mode": "coach"}) is None
    monkeypatch.setattr(guard, "active_window", lambda: {"title": "Roblox", "app": "robloxplayerbeta.exe", "class": ""})
    assert "banned" in pt.hold_keys("w", 1)["error"]


def test_a_shown_skill_is_repeated(game, monkeypatch):
    w, pressed = game
    r = playmate.Record.__new__(playmate.Record)
    r.name, r.home, r.game, r.began, r.events, r.down, r.box, r.listeners = "jump", w, "Celeste", 0.0, [], {}, None, []
    k = lambda n: T.SimpleNamespace(name=n, char=None, vk=None)  # noqa: E731
    for n, d in (("space", True), ("space", True), ("space", False), ("cmd", True), ("right", True)):
        r._key(k(n), d)
    ev = r.finish()
    assert [e[2:] for e in ev] == [["space", True], ["space", False]]
    out = playmate.replay({"name": "jump", "app": "celeste.exe", "events": ev}, 2)
    assert "2 times" in out and pressed.count(("space", True)) == 2


# ------------------------------------------------------------------ screen memory

def test_the_last_minutes_stay_in_memory_and_skip_private_things(monkeypatch):
    recall.clear()
    shot = iter([(b"one", bytes(10)), (b"two", bytes([90] * 10)), (b"three", bytes([200] * 10))])
    monkeypatch.setattr(screenwatch, "is_on", lambda: True)
    monkeypatch.setattr(screenwatch, "grab", lambda front=False: next(shot))
    monkeypatch.setattr(recall.proactive, "idle_seconds", lambda: 0)
    secret = {"on": False}
    monkeypatch.setattr(screenwatch, "private", lambda asleep=False: secret["on"])
    monkeypatch.setattr(guard, "active_window", lambda: {"title": "Editor", "app": "x.exe", "class": ""})
    last = recall.step(b"")
    secret["on"] = True
    assert recall.step(last) == last and len(recall.frames()) == 1
    secret["on"] = False
    recall.step(last)
    assert [f[1] for f in recall.frames()] == [b"one", b"two"]
    with recall._lock:
        recall._frames[0] = (time.time() - 700, b"one", "old")
    assert [f[1] for f in recall.frames()] == [b"two"]
    monkeypatch.setattr(screenwatch, "is_on", lambda: False)
    recall.step(b"")
    assert not recall.frames()


# ------------------------------------------------------------------ backups

@pytest.fixture
def disk(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    (tmp_path / "data").mkdir()
    docs = tmp_path / "Documents"
    (docs / "node_modules").mkdir(parents=True)
    (docs / "node_modules" / "x.js").write_text("x")
    (docs / "essay.txt").write_text("first")
    monkeypatch.setattr(backups, "folders", lambda: [docs])
    monkeypatch.setattr(backups, "KEEP_FREE", 0)
    backups.change(place=str(tmp_path / "usb"))
    (tmp_path / "usb").mkdir()
    return docs


def test_backups_keep_versions_and_never_overwrite(disk):
    assert backups.run()["new_or_changed"] == 1
    time.sleep(1.1)
    (disk / "essay.txt").write_text("second, longer")
    r = backups.run()
    assert r["new_or_changed"] == 1 and len(backups.days()) == 2
    assert backups.run()["new_or_changed"] == 0
    hits = backups.find("essay")
    assert len(hits) == 2
    old = next(h for h in hits if h["size"] == 5)
    back = backups.restore(old)
    assert back.name.startswith("essay (from") and back.read_text() == "first" and (disk / "essay.txt").read_text() == "second, longer"
    (disk / "essay.txt").unlink()
    assert backups.find("essay.txt")[0]["missing_now"] and backups.restore(backups.find("essay.txt")[0]) == disk / "essay.txt"


def test_old_backups_are_thinned_without_losing_what_is_needed(disk):
    backups.run()
    day = backups.days()[0]
    d = json.loads(day.read_text())
    for n in range(6):                          # six backups in one old week
        x = {**d, "at": time.time() - (22 + n / 10) * 86400}
        day.with_name(f"2020-01-0{n + 1}_000000.json").write_text(json.dumps(x))
    backups.thin()
    assert len(backups.days()) == 2 and all(backups._blob(v[0]).exists() for v in d["files"].values())
    stray = backups.home() / "files" / "ab" / ("a" * 64)
    stray.parent.mkdir(exist_ok=True)
    stray.write_text("old")
    backups._sweep()
    assert not stray.exists() and (disk / "essay.txt").exists()


def test_the_backup_stays_inside_its_limit(disk, monkeypatch):
    (disk / "big.bin").write_bytes(b"1" * 3_000_000)
    monkeypatch.setattr(backups, "settings", lambda: {"on": True, "place": str(disk.parent / "usb"), "told": True, "limit_gb": 0.001})
    r = backups.run()
    assert r["left_out"] == 1 and backups.total() < 2_000_000


# ------------------------------------------------------------------ recordings

def test_pauses_are_cut_out(tmp_path, monkeypatch):
    from nasko.tools import safe_tools

    monkeypatch.setattr(safe_tools, "save_dir", lambda n: tmp_path)
    src = tmp_path / "talk.mp4"
    subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=15:duration=8", "-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-af", "volume='if(between(t,2,5),0,1)':eval=frame", "-pix_fmt", "yuv420p", str(src)], check=True)
    r = safe_tools.cut_silence(str(src))
    from nasko.tools.studio_tools import _seconds

    assert r["pauses_cut"] == 1 and 5 < _seconds(Path(r["saved"])) < 5.9


def test_a_lesson_becomes_a_talk_of_two(tmp_path, monkeypatch):
    from nasko.tools import safe_tools
    from nasko.video import voice

    monkeypatch.setattr(safe_tools, "save_dir", lambda n: tmp_path)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: json.dumps({"title": "Sky/Blue", "turns": [{"who": "AB"[i % 2], "say": f"Sentence number {i} about light."} for i in range(6)]}))
    calls = []

    def speak(text, name, style="", cache=None):
        n = text.count("\n\n") + 1
        calls.append((name, n))
        one, gap = (np.sin(np.arange(24000) / 9) * 8000).astype("<i2"), np.zeros(9600, "<i2")
        return np.concatenate([x for _ in range(n) for x in (one, gap)]), "x"

    monkeypatch.setattr(voice, "speak", speak)
    r = safe_tools.lesson_podcast("why the sky is blue")
    assert [n for _, n in calls] == [3, 3] and calls[0][0] != calls[1][0] and Path(r["saved"]).exists() and "/" not in Path(r["saved"]).name


# ------------------------------------------------------------------ his own games

def test_the_games_remember(client):
    assert client.post("/api/arcade", json={"game": "pong", "data": {"plays": 1, "wins": 1, "losses": 0}}).json()["ok"]
    assert client.get("/api/arcade").json()["pong"]["wins"] == 1
    assert client.post("/api/arcade", json={"game": "../x", "data": {}}).status_code == 400
    assert client.get("/arcade").status_code == 200 and client.get("/player").status_code == 200
