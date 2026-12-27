"""v11: the video studio, always-on screen watching, click and change, PowerPoint, school, games and looking after the PC."""
import asyncio
import io
import json
import subprocess
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from nasko import config, diary, llm, photos, popups, proactive, projects, screenwatch, server, templates, webtest
from nasko.tools import REGISTRY, care_tools as care, gamer_tools as gamer, maker_tools as mk, run_tool, school_tools as school, video_tools as vt
from nasko.tools.common import ffmpeg
from nasko.video import music, render, store, voice
from tests.test_v10 import CHROME, PLAN, needs_browser, photo

BASE = f"http://localhost:{config.PORT}"


def run(c):
    return asyncio.run(c)


async def yes(*_):
    return True


async def no(*_):
    return False


def talk(text, *_a, **_k):
    """A stand-in voice: one beep for each word, a pause after each sentence and a longer one after each paragraph."""
    sr, parts = voice.RATE, []
    for t in text.split("\n\n"):
        for w in t.split():
            n = int(sr * (.05 * len(w) + .05))
            parts += [(np.sin(np.arange(n) * 2 * np.pi * 150 / sr) * 7000 * np.hanning(n)).astype("<i2"), np.zeros(int(sr * (.3 if w[-1] in ".!?" else .04)), "<i2")]
        parts.append(np.zeros(int(sr * .6), "<i2"))
    return np.concatenate(parts), "test"


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(projects, "BASE", tmp_path / "projects")
    monkeypatch.setattr(store, "BASE", tmp_path / "videos")
    monkeypatch.setattr(popups, "SESSIONS", [])
    monkeypatch.setattr(voice, "speak", talk)
    monkeypatch.setattr(render, "SIZES", {"vertical": (180, 320), "wide": (320, 180), "square": (180, 180)})       # small, so the tests are quick
    monkeypatch.setattr(photos, "find", lambda wishes, each=4, topic="": [photo(w) for w in wishes])
    for m in (mk, vt, care, school):
        monkeypatch.setattr(m, "open_file", lambda p: None)
    if CHROME:
        monkeypatch.setenv("NASKO_CHROME", CHROME)


def clip(path, seconds=3, tone=440, size="160x90"):
    subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=10:duration={seconds}", "-f", "lavfi", "-i", f"sine=frequency={tone}:duration={seconds}", "-pix_fmt", "yuv420p", "-shortest", str(path)], check=True)
    return path


# ------------------------------------------------------------------ the voice and the music

def test_the_recording_is_cut_where_the_texts_change():
    texts = ["One two three four.", "A much longer second sentence that goes on for a while, really.", "Short end."]
    data, _ = talk("\n\n".join(texts))
    parts = voice.split(data, texts)
    alone = [len(talk(t)[0]) / voice.RATE for t in texts]
    ends = np.cumsum(alone)
    assert all(abs(p[1] - e) < .75 for p, e in zip(parts, ends)) and parts[0][0] == 0
    ws = voice.words(data, texts[1], *parts[1])
    assert [w for w, *_ in ws] == texts[1].split() and all(a < b for _, a, b in ws) and all(x[1] <= y[1] for x, y in zip(ws, ws[1:]))


def test_music_has_the_right_length_and_its_beats_are_found():
    for mood in music.MOODS:
        m = music.compose(mood, 4, 3)
        assert m.shape == (4 * music.RATE, 2) and np.abs(m).max() > 6000
    m = music.compose("upbeat", 20, 5)
    gaps = np.diff(music.beats(m[:, 0], music.RATE))
    assert abs(np.median(gaps) - 60 / 118) < .05 or abs(np.median(gaps) - 2 * 60 / 118) < .08


# ------------------------------------------------------------------ videos

SCRIPT = {"title": "Пловдив", "topic_en": "Plovdiv", "music": "chill", "accent": "#ff8800", "look": "cinema", "voice_style": "warm", "description": "d",
          "scenes": [{"text": "Знаеш ли кой град е по-стар от Рим?", "title": "По-стар от Рим", "photo": "Plovdiv"}, {"text": "Това е Пловдив.", "title": "", "photo": "Plovdiv theatre"}, {"text": "Ела и виж.", "title": "", "photo": "Kapana"}]}


def test_a_video_from_an_idea_is_finished_checked_and_can_be_changed(monkeypatch, no_real_windows):
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: json.dumps(SCRIPT) if "Write a short video" in p else "Пловдив")
    out = run(run_tool("make_video", {"request": "видео за Пловдив", "seconds": 10}, yes))
    assert out["verified"] is True and out["size"] == "180x320" and out["photos"] == 3 and Path(out["file"]).name == "Пловдив.mp4"
    info = subprocess.run([ffmpeg(), "-i", out["file"]], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    assert "Audio: aac" in info and "h264" in info and "commons.wikimedia" in (store.folder(out["video"]) / "photo-credits.txt").read_text(encoding="utf-8")
    assert "/studio?v=" in no_real_windows[0]
    p = store.plan(out["video"], speak=False)
    s = p["scenes"][1]
    assert s["words"][0][0] == "Това" and s["at"] <= s["words"][0][1] < s["words"][-1][2] <= s["at"] + s["length"] + .3
    ids = [x["id"] for x in p["scenes"]]
    monkeypatch.setattr(llm, "ask", lambda *a, **k: json.dumps({"set": {"music": "epic", "captions": "boxed", "scenes": "x", "song": "../../x"}, "scenes": [{"id": ids[0], "text": "Нов текст.", "file": "../secret"}], "photo": [{"id": ids[1], "search": "river"}], "remove": [ids[2]], "cannot": ""}))
    res = run(run_tool("edit_video", {"change": "по-епично"}, yes))
    q = store.load(out["video"])
    assert res["verified"] and q["music"] == "epic" and q["captions"] == "boxed" and q["song"] == "" and len(q["scenes"]) == 2 and q["scenes"][0]["text"] == "Нов текст." and q["scenes"][0]["file"].startswith("media/")
    assert store.undo(out["video"]) and len(store.load(out["video"])["scenes"]) == 3


def test_no_voice_means_captions_and_an_honest_word(monkeypatch):
    monkeypatch.setattr(voice, "speak", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("I couldn't get a voice right now (429).")))
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: json.dumps(SCRIPT) if "Write a short video" in p else "x")
    out = run(run_tool("make_video", {"request": "x y", "seconds": 10}, yes))
    assert out["verified"] and "no spoken voice" in out["tell_the_user"]


def test_values_from_outside_are_checked():
    p = store.normal({"title": "x" * 300, "format": "huge", "accent": "red", "music_volume": 9, "scenes": [{"kind": "photo", "file": "../../etc/passwd", "seconds": "nan", "id": "a b"}, {"kind": "clip", "file": "media/a.mp4", "speed": 99}, "nonsense"]})
    assert p["format"] == "vertical" and p["accent"] == "#ffd640" and p["music_volume"] == 1 and len(p["title"]) == 90
    assert p["scenes"][0]["kind"] == "title" and p["scenes"][0]["file"] == "" and p["scenes"][0]["seconds"] == 0 and p["scenes"][1]["speed"] == 4 and len(p["scenes"]) == 2


def test_every_look_cut_and_caption_can_be_drawn(tmp_path):
    n = store.new("Looks")
    f = store.add_media(n, "a.jpg", photo("x", (700, 500))["jpeg"])
    store.save(n, {**store.load(n), "scenes": [{"kind": "title", "title": "Начало"}, *({"kind": "photo", "file": f, "text": "Едно две три четири пет шест.", "move": m, "look": lk, "cut": c, "fit": fit, "title": "Т"} for m, lk, c, fit in zip(render.MOVES, [*render.LOOKS, "bw"], [*render.CUTS, "", "", ""], ["fill", "whole"] * 4))]})
    p = store.plan(n)
    for style in render.STYLES:
        film = render.Film({**p, "captions": style}, store.folder(n), (90, 160), 10)
        for t in np.arange(0, film.total, .45):
            assert film.frame(float(t)).size == (90, 160)
        film.close()


def test_montage_from_the_users_clips(tmp_path):
    (tmp_path / "clips").mkdir()
    for i, tone in enumerate((300, 500)):
        clip(tmp_path / "clips" / f"{i}.mp4", 9, tone)
    out = run(run_tool("auto_montage", {"source": str(tmp_path / "clips"), "seconds": 10, "title": "Best"}, yes))
    assert out["verified"] and out["from_files"] == 2 and out["clips"] >= 2 and 7 < out["seconds"] < 12
    assert "error" in run(run_tool("auto_montage", {"source": str(tmp_path)}, yes))


def test_captions_on_the_users_own_video(monkeypatch, tmp_path):
    v = clip(tmp_path / "me.mp4", 4)
    monkeypatch.setattr(vt, "_listen", lambda p, lang: [{"start": .5, "end": 2.0, "text": "Hello my friends"}, {"start": 2.2, "end": 3.5, "text": "this is a test"}])
    out = run(run_tool("caption_video", {"path": str(v), "style": "clean"}, yes))
    p = store.plan(out["video"])
    assert out["verified"] and p["format"] == "wide" and [w[0] for w in p["scenes"][0]["words"]][:3] == ["Hello", "my", "friends"] and p["scenes"][0]["words"][3][1] >= 2.1


def test_thumbnail_and_music_files(tmp_path, monkeypatch):
    monkeypatch.setattr(vt, "save_dir", lambda n: tmp_path)
    Image.new("RGB", (900, 700), "#335577").save(tmp_path / "p.png")
    out = run(run_tool("make_thumbnail", {"title": "Тайните на Пловдив", "photo": str(tmp_path / "p.png")}, yes))
    img = Image.open(out["saved"])
    assert img.size == (1280, 720) and (np.asarray(img) == (255, 214, 64)).all(axis=2).sum() > 2000
    assert Path(run(run_tool("make_music", {"mood": "epic", "seconds": 10}, yes))["saved"]).stat().st_size > 50_000


def test_the_studio_page_talks_to_the_server():
    c = TestClient(server.app, base_url=BASE)
    v = c.post("/api/video", json={"title": "Мое видео", "format": "square"}).json()
    slug = v["slug"]
    up = c.post(f"/api/video/{slug}/upload?filename=../../a b.jpg", content=photo()["jpeg"]).json()
    assert up["kind"] == "photo" and up["file"].startswith("media/") and c.post(f"/api/video/{slug}/upload?filename=x.exe", content=b"MZ").status_code == 400
    v = c.put(f"/api/video/{slug}", json={**v, "scenes": [{"kind": "photo", "file": up["file"], "text": "Здравей свят."}, {"kind": "photo", "file": "../video.json"}]}).json()
    assert len(v["scenes"]) == 2 and v["scenes"][1]["file"] == "" and v["can_undo"] and v["total"] > 1
    r = c.get(f"/api/video/{slug}/frame?t=1")
    assert r.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(r.content)).size == (640, 640)
    for bad in ("video.json", "..%2F..%2Fx.jpg", "media%2F..%2F..%2Fvideo.json"):
        assert c.get(f"/api/video/{slug}/file/{bad}").status_code == 404
    assert c.get("/api/video/..%2Fx").status_code in (400, 404) and c.get("/api/video/sample/chill").content[:4] == b"RIFF"
    assert c.get("/studio").status_code == 200 and c.put(f"/api/video/{slug}", json={}, headers={"Origin": "null"}).status_code == 403


# ------------------------------------------------------------------ watching the screen

def test_watching_starts_by_itself_and_stays_off_when_told(monkeypatch, events):
    monkeypatch.setattr(config, "WATCH_ALWAYS", True)
    shown = []
    monkeypatch.setattr(popups, "show", lambda t, m, **k: shown.append(m))

    async def go():
        screenwatch.boot()
        assert screenwatch.is_on() and screenwatch.status()["always"] and "Gemini" in shown[0]
        assert "stay off" in (await run_tool("watch_screen", {"action": "stop"}, yes))["result"]
        screenwatch.boot()
        assert not screenwatch.is_on()
        assert "declined" in (await run_tool("watch_screen", {}, no))["error"] and not screenwatch.is_on()
        await run_tool("watch_screen", {}, yes)
        assert screenwatch.settings()["always"] and screenwatch.is_on()
        screenwatch.stop()

    run(go())
    assert any(e["type"] == "watching" and e["on"] for e in events)


def test_private_windows_chats_and_chosen_programs_are_left_out(monkeypatch):
    win = {"title": "", "app": ""}
    monkeypatch.setattr(screenwatch.guard, "active_window", lambda: win)
    for title, awake, asleep in (("KeePass", True, True), ("Вход - ПИБ банк", True, True), ("New Incognito tab", True, True), ("#general - Discord", False, True), ("main.py - Visual Studio Code", False, False)):
        win["title"] = title
        assert (screenwatch.private(), screenwatch.private(True)) == (awake, asleep), title
    run(run_tool("watch_screen", {"action": "skip", "program": "Visual Studio"}, yes))
    assert screenwatch.private()


def test_asleep_he_looks_rarely_and_only_speaks_up_for_problems(monkeypatch):
    pics, looked, said = iter([bytes([i * 40 % 250]) * 1296 for i in range(400)]), [], []
    monkeypatch.setattr(screenwatch, "grab", lambda front=False: (looked.append(front) or b"j", next(pics)))
    monkeypatch.setattr(screenwatch, "private", lambda asleep=False: False)
    monkeypatch.setattr(screenwatch, "_notice", lambda j: ("Error in line 3.", "coding in Python"))
    monkeypatch.setattr(screenwatch.guard, "active_window", lambda: {"title": "a.py", "app": "Code.exe"})
    monkeypatch.setattr(proactive, "idle_seconds", lambda: 0)
    monkeypatch.setattr(proactive, "quiet", lambda: False)
    monkeypatch.setattr(proactive, "say", lambda t, k="nudge": said.append(t))
    monkeypatch.setattr(config, "WATCH_LOOK_EVERY_SEC", 0)
    monkeypatch.setattr(screenwatch, "ASLEEP_EVERY", 0)
    monkeypatch.setattr(config, "WATCH_LOOKS_PER_DAY", 5)
    real = asyncio.sleep
    monkeypatch.setattr(screenwatch.asyncio, "sleep", lambda s: real(0.005))

    async def go():
        screenwatch.start(0, True, always=True)
        await real(0.5)
        screenwatch.stop()

    run(go())
    assert all(looked) and screenwatch._looks() == 5 and len(said) == 1 and "line 3" in said[0]
    assert any(e.get("saw") == "coding in Python" for e in diary.day()[1])


def test_the_diary_counts_time_and_answers(monkeypatch):
    t = datetime.now().replace(hour=12, minute=0).timestamp()
    for i in range(0, 601, 10):
        diary.note("javaw.exe", "Minecraft 1.21", t + i)
    for i in range(700, 1001, 10):
        diary.note("Code.exe", "main.py", t + i)
    diary.pause()
    monkeypatch.setattr(llm, "ask", lambda p, **k: "ten minutes" if "Minecraft" in p else "?")
    out = run(run_tool("screen_diary", {"question": "How long did I play?"}, yes))
    assert out["programs"] == {"javaw.exe": "10 min", "Code.exe": "5 min"} and out["answer"] == "ten minutes"
    assert "error" in run(run_tool("screen_diary", {"action": "delete"}, no)) and run(run_tool("screen_diary", {"action": "delete"}, yes))["result"]
    assert "error" in run(run_tool("screen_diary", {}, yes))


# ------------------------------------------------------------------ pages

def _page(kind="presentation"):
    d = projects.new("Пловдив", kind, "x")
    pics = [photos.data_uri(photo("a")) for _ in range(3)]
    projects.write(d, "index.html", (templates.slides if kind == "presentation" else templates.page)({**PLAN, "sources": []}, pics, [photo("a")]))
    return d


def test_only_the_clicked_part_changes(monkeypatch):
    d = _page()
    monkeypatch.setattr(webtest, "check", lambda *a: {"ok": True, "tested": True, "problems": [], "photos_shown": 3})
    f = projects.main_file(d)
    before = f.read_text(encoding="utf-8")
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: "<h2 style='color:red'>Римският театър</h2>" if "HTML element" in p else "Plovdiv stadium")
    sel = "body > main:nth-of-type(1) > section:nth-of-type(2) > div:nth-of-type(1) > h2:nth-of-type(1)"
    out = run(run_tool("change_part", {"selector": sel, "wish": "червено"}, yes))
    after = f.read_text(encoding="utf-8")
    assert out["verified"] and "Римският театър" in after and "Капана" in after and after.count("data:image/jpeg") == before.count("data:image/jpeg")
    monkeypatch.setattr(photos, "find", lambda w, each=4, topic="": [photo("stadium", (500, 400))])
    out = run(run_tool("change_part", {"selector": "body > main:nth-of-type(1) > section:nth-of-type(2) > figure:nth-of-type(1) > img:nth-of-type(1)", "wish": "стадиона"}, yes))
    assert "stadium" in out["changed"] and f.read_text(encoding="utf-8") != after
    assert "error" in run(run_tool("change_part", {"selector": "script{}", "wish": "x"}, yes)) and "error" in run(run_tool("change_part", {"selector": "body > nav:nth-of-type(9)", "wish": "x"}, yes))


def test_powerpoint_with_text_that_can_be_edited():
    from pptx import Presentation

    for kind in ("presentation", "page"):
        d = _page(kind)
        out = run(run_tool("export_project", {"to": "pptx", "path": d.name}, yes))
        deck = Presentation(out["saved"])
        text = " ".join(sh.text_frame.text for s in deck.slides for sh in s.shapes if sh.has_text_frame)
        assert len(deck.slides) == out["pages"] >= 4 and "Античният театър" in text and "2019" in text and sum(sh.shape_type == 13 for s in deck.slides for sh in s.shapes) >= 3


@needs_browser
def test_pdf_has_one_page_for_each_slide():
    d = _page()
    out = run(run_tool("export_project", {"to": "pdf", "path": d.name}, yes))
    assert out["pages"] == projects.main_file(d).read_text(encoding="utf-8").count('class="slide ')


# ------------------------------------------------------------------ school

def test_planner_reminds_in_the_evening(monkeypatch):
    said = []
    monkeypatch.setattr(proactive, "say", lambda t, k="nudge": said.append(t))
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert "error" in school.school_planner("add", "Maths", "p. 12", "friday")
    school.school_planner("add", "Maths", "p. 12", tomorrow)
    school.school_planner("lesson", "Biology", day="сряда", start="8:30")

    class Evening(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.combine(date.today(), datetime.min.time()).replace(hour=19)

    monkeypatch.setattr(school, "datetime", Evening)
    school.school_tick(0)
    school.school_tick(0)
    assert len(said) == 1 and "Maths p. 12" in said[0]
    assert school.school_planner("show", day="wed")["lessons"] == ["Wednesday 08:30 Biology"]
    assert "Done" in school.school_planner("done", what="maths")["result"] and school.due_soon() == []
    c = TestClient(server.app, base_url=BASE)
    assert c.get("/api/apps/school").json()["table"][0]["subject"] == "Biology"


@needs_browser
def test_tests_and_mind_maps_work_in_a_browser(monkeypatch):
    quiz = {"title": "Вода", "questions": [{"q": "Какво е <пара>?", "choices": ["газ", "лед"], "answer": "газ", "points": 1}, {"q": "Защо вали?", "choices": [], "answer": "кондензация", "points": 2}]}
    monkeypatch.setattr(llm, "ask", lambda p, **k: json.dumps(quiz) if "practice test" in p else json.dumps({"points": 3, "of": 3, "grade": "6", "each": [], "learn_again": []}) if "Grade" in p else json.dumps({"title": "Вода", "branches": [{"name": "Видове", "points": ["лед", "</script><b>"]}, {"name": "Кръговрат", "points": ["дъжд"]}]}))
    out = run(run_tool("practice_test", {"source": "водата"}, yes))
    page = projects.base() / "voda" / "index.html"
    assert "&lt;пара&gt;" in page.read_text(encoding="utf-8") and webtest.check(page)["ok"] and "answer" not in json.dumps(out["questions"])
    assert run(run_tool("practice_test", {"action": "grade", "answers": "1 газ 2 кондензация"}, yes))["grade"] == "6" and school.TESTS.all()[-1]["grade"] == "6"
    out = run(run_tool("mind_map", {"source": "вода"}, yes))
    assert out["verified"] is True and out["branches"] == ["Видове", "Кръговрат"]


# ------------------------------------------------------------------ games

def test_chess_plays_by_the_rules_and_takes_a_free_queen():
    import chess

    assert gamer.chess_reply(chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"), 2).uci() == "d1d8"
    assert gamer.chess_reply(chess.Board("rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 1"), 2).uci() == "f3h4"
    c = TestClient(server.app, base_url=BASE)
    s = c.post("/api/apps/chess", json={"new": True, "level": 1}).json()
    assert len(s["moves"]) == 20 and c.post("/api/apps/chess", json={"move": "e2e5"}).status_code == 400
    s = c.post("/api/apps/chess", json={"move": "e2e4"}).json()
    assert len(s["history"]) == 2 and s["moves"] and len(c.post("/api/apps/chess", json={"undo": True}).json()["history"]) == 0


def test_mod_checker_finds_what_is_missing(tmp_path, monkeypatch):
    mods = tmp_path / "mods"
    mods.mkdir()

    def jar(name, **files):
        with zipfile.ZipFile(mods / name, "w") as z:
            for n, t in files.items():
                z.writestr({"fabric": "fabric.mod.json", "forge": "META-INF/mods.toml"}[n], t)

    jar("a.jar", fabric=json.dumps({"id": "sodium", "version": "1", "depends": {"minecraft": "1.21", "cloth-config": "*"}}))
    jar("a2.jar", fabric=json.dumps({"id": "sodium", "version": "2"}))
    jar("b.jar", forge='[[mods]]\nmodId="jei"\n')
    (mods / "c.jar").write_text("not a jar")
    (tmp_path / "crash-reports").mkdir()
    (tmp_path / "crash-reports" / "crash-1.txt").write_text("java.lang.NoClassDefFoundError: me/shedaniel/clothconfig")
    monkeypatch.setattr(llm, "ask", lambda p, **k: json.dumps({"mod": "sodium", "why": "cloth-config is missing", "sure": "high", "fix": []}))
    out = run(run_tool("mod_checker", {"folder": str(tmp_path)}, yes))
    text = " ".join(out["found"])
    assert "sodium is there twice" in text and "cloth-config" in text and "c.jar is damaged" in text and "don't work together" in text and out["cause"]["mod"] == "sodium"


def test_datapack_is_valid_and_stays_inside_its_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(gamer, "_resolve", lambda p: tmp_path)
    pack = {"pack_format": 61, "description": "x", "files": [{"path": "data/dia/recipe/a.json", "content": {"type": "minecraft:crafting_shaped"}}, {"path": "data/dia/function/x.mcfunction", "content": "/say hi\nsay ho"}, {"path": "../../evil.json", "content": "{}"}], "how_to_use": "", "test": ""}
    monkeypatch.setattr(llm, "ask", lambda p, **k: json.dumps(pack) if "datapack" in p else "Dia")
    out = run(run_tool("minecraft_pack", {"goal": "diamonds"}, yes))
    z = zipfile.ZipFile(out["saved"])
    assert sorted(z.namelist()) == ["data/dia/function/x.mcfunction", "data/dia/recipe/a.json", "pack.mcmeta"] and z.read("data/dia/function/x.mcfunction") == b"say hi\nsay ho"


# ------------------------------------------------------------------ the PC and Nasko

def test_what_changed_since_yesterday(monkeypatch):
    now = {"ts": time.time(), "apps": {"Chrome": "Chrome 2.0", "OBS": "OBS 1"}, "startup": ["X"], "folders": {"downloads": ["a", "b"], "desktop": []}, "free": 90e9}
    care.SHOTS.add({**now, "ts": time.time() - 86400, "apps": {"Chrome": "Chrome 1.0", "Old": "Old 1"}, "startup": [], "folders": {"downloads": ["a"], "desktop": []}, "free": 100e9})
    monkeypatch.setattr(care, "_snapshot", lambda: now)
    out = care.what_changed()
    assert out["new_programs"] == ["OBS 1"] and out["removed_programs"] == ["Old 1"] and out["updated"] == ["Chrome 1.0 -> Chrome 2.0"] and out["new_in_downloads"] == ["b"] and out["new_at_startup"] == ["X"] and "10.0 GB less" in out["disk_space"]


def test_photo_cleaner_finds_blur_and_doubles_and_asks(tmp_path, monkeypatch):
    from PIL import ImageFilter

    rng = np.random.default_rng(1)
    base = Image.fromarray(rng.integers(0, 255, (60, 80, 3), np.uint8)).resize((900, 700), Image.NEAREST)
    base.save(tmp_path / "sharp.jpg", quality=95)
    base.save(tmp_path / "again.jpg", quality=80)
    Image.fromarray(rng.integers(0, 255, (60, 80, 3), np.uint8)).resize((1800, 1400)).filter(ImageFilter.GaussianBlur(28)).save(tmp_path / "blur.jpg", quality=100)
    out = run(run_tool("photo_cleaner", {"folder": str(tmp_path)}, yes))
    assert out["blurry"] == 1 and out["nearly_the_same"] == 1 and Path(out["examples_double"][0]).name == "again.jpg"
    assert "error" in run(run_tool("photo_cleaner", {"action": "remove", "files": [str(tmp_path / "again.jpg")]}, no)) and (tmp_path / "again.jpg").exists()


def test_night_work_runs_alone_and_reports(monkeypatch):
    from nasko import brain

    shown, asked = [], []

    async def work(goal, confirm=None, extra=""):
        asked.append(await confirm("Delete?"))
        return "gemini", "All sorted."

    monkeypatch.setattr(brain, "run_task", work)
    monkeypatch.setattr(popups, "show", lambda t, m, **k: shown.append(m))
    monkeypatch.setattr(proactive, "say", lambda *a: None)
    monkeypatch.setattr(proactive, "idle_seconds", lambda: 0)
    monkeypatch.setattr(REGISTRY["keep_awake"], "func", lambda *a, **k: "ok")
    care.night_work("add", "sort all my school files")
    run(care._night_run())
    assert asked == [False] and care.NIGHT.all()[0]["state"] == "done"

    class Morning(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 1, 8)

    monkeypatch.setattr(care, "datetime", Morning)
    care.night_tick(time.time())
    care.night_tick(time.time())
    assert len(shown) == 1 and "All sorted" in shown[0]


def test_skill_pack_shows_code_before_it_keeps_it(monkeypatch, tmp_path):
    from nasko.tools import forge_tools as forge, routine_tools as routines
    from nasko.tools.growth_tools import CARDS

    monkeypatch.setattr(routines, "_FILE", tmp_path / "r.json")
    code = '# test: {"a": 2}\ndef double_it(a: int) -> str:\n    """Double a number.\n\n    Args:\n        a: The number.\n    """\n    return str(a * 2)\n'
    pack = {"kind": "nasko-skills", "name": "Ivan's", "by": "Ivan", "tools": [{"name": "double_it", "goal": "g", "code": code}, {"name": "../x", "code": "1"}], "routines": {"party": {"description": "d", "steps": [{"tool": "set_volume", "args": {"level": 5}}, {"tool": "format_disk"}]}}, "cards": [{"deck": "Bio", "q": "q", "a": "a"}]}
    f = tmp_path / "p.nasko"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("pack.json", json.dumps(pack))
    seen = []

    async def careful(q, *_):
        seen.append(q)
        return "the code" not in q

    out = run(run_tool("skill_pack", {"action": "load", "path": str(f)}, careful))
    assert "double_it" in out["left_out"][0] and "double_it" not in REGISTRY and "a * 2" in seen[1] and routines._load()["party"]["steps"] == [{"tool": "set_volume", "args": {"level": 5}}] and CARDS.all()[-1]["deck"] == "Bio"
    run(run_tool("skill_pack", {"action": "load", "path": str(f)}, yes))
    try:
        assert "double_it" in REGISTRY and forge.MINE.all()[-1]["name"] == "double_it"
    finally:
        REGISTRY.pop("double_it", None)


def test_the_arrow_points_and_moves_on(monkeypatch):
    from nasko.buddy_hub import hub
    from nasko.tools import watch_tools as w

    sent = []
    monkeypatch.setattr(hub, "send", sent.append)
    monkeypatch.setattr(hub, "connected", lambda: True)
    monkeypatch.setattr(w, "_next_step", lambda goal, done: {"finished": False, "say": "Click Settings", "point": [500, 250]})
    monkeypatch.setattr(w, "_follow", lambda stop: None)
    out = run(run_tool("show_where", {"goal": "change wallpaper"}, yes))
    assert out["arrow"] and sent[-1] == {"type": "point", "x": .25, "y": .5, "text": "Click Settings", "seconds": 60}
    run(run_tool("show_where", {"action": "stop"}, yes))
    assert sent[-1]["type"] == "point_off"
    assert NS and "point" in Path(config.ROOT / "nasko" / "buddy.py").read_text(encoding="utf-8")


def test_the_voice_is_asked_for_in_the_ways_google_documents(monkeypatch):
    import base64

    asked = []
    wav = io.BytesIO()
    import wave

    with wave.open(wav, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes((np.sin(np.arange(30000) / 20) * 9000).astype("<i2").tobytes())
    sound = base64.b64encode(wav.getvalue()).decode()

    def post(url, json=None, headers=None, timeout=0):
        asked.append((url.split("v1beta/")[1], json))
        if "interactions" in url:
            return NS(ok=False, status_code=400, json=lambda: {"error": {"message": "Unknown name"}})
        return NS(ok=True, status_code=200, json=lambda: {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/wav", "data": sound}}]}}]})

    import requests

    monkeypatch.setattr(requests, "post", post)
    assert len(voice._gemini("Hello", "Kore", "")) == 30000 and asked[1][1]["generationConfig"]["speechConfig"] == {"voiceConfig": {"voice": "Kore"}}
    assert voice._find_audio({"steps": [{"type": "model_output", "content": [{"type": "audio", "data": sound}]}]})[0][:4] == b"RIFF"
    asked.clear()
    monkeypatch.setattr(requests, "post", lambda *a, **k: asked.append(1) or NS(ok=False, status_code=429, json=lambda: {"error": {"message": "quota"}}))
    with pytest.raises(RuntimeError, match="429"):
        voice._gemini("Hello", "Kore", "")
    assert len(asked) == 3


def test_a_busy_photo_search_does_not_hold_everything_up(monkeypatch):
    calls, slept = [], []

    def get(url, params=None, **k):
        calls.append(params["generator"])
        return NS(status_code=200, headers={}, raise_for_status=lambda: None, json=lambda: {"error": {"info": "Search is currently too busy."}} if params["generator"] == "search" else {"query": {"pages": {}}})

    monkeypatch.setattr(photos.requests, "get", get)
    monkeypatch.setattr(photos.time, "sleep", slept.append)
    monkeypatch.setattr(photos, "_seen_answers", {})
    monkeypatch.setattr(photos, "_search_rest", 0.0)
    for i in range(6):
        photos.search(f"thing {i}", 3, "Plovdiv")
    assert calls.count("search") == 2 and sum(slept) < 20


def test_the_tool_check_only_tidies_up_what_it_made(monkeypatch, tmp_path):
    """Version 9 to 11.0.0 deleted recently changed files that a tool had only mentioned."""
    from nasko import toolcheck, undo
    from nasko.tools import file_tools

    monkeypatch.setattr(file_tools, "_resolve", lambda p: tmp_path / p)
    monkeypatch.setattr(undo, "_trash", lambda p: p.unlink())
    shots = tmp_path / "pictures" / "NaskoScreenshots"
    shots.mkdir(parents=True)
    (tmp_path / "documents").mkdir()
    essay, old = tmp_path / "documents" / "essay.txt", shots / "old.png"
    essay.write_text("mine"), old.write_text("mine")
    before = toolcheck._own_files()
    new, users = shots / "screenshot_1.png", shots / "taken_by_user.png"
    new.write_text("x"), users.write_text("mine"), essay.write_text("changed during the check")
    gone = toolcheck.tidy(before, {f"Saved a screenshot as {new.name} in Pictures/NaskoScreenshots."})
    assert gone == [new] and essay.exists() and old.exists() and users.exists()
    assert not {"recent_work", "find_file", "search_files", "biggest_files", "list_directory"} & toolcheck.MAKES and "unlink" not in Path(toolcheck.__file__).read_text(encoding="utf-8")


def test_he_cannot_claim_what_no_tool_did(monkeypatch):
    """25 December, in a Roblox game: "I've pinged the hospital location for you, boss." Nothing had been pinged."""
    from nasko import live
    from nasko.safety import Confirmer

    async def nothing(_):
        pass

    b, sent = live.LiveBridge(nothing, nothing, Confirmer(nothing)), []

    async def send(t):
        sent.append(t)

    b.send_text = send
    for lie in ("I've pinged the hospital location for you, boss.", "I've placed the marker right on your landing zone.", "I pressed M again, boss. Did the map come up?", "Отворих картата, шефе."):
        b._corrected = 0
        run(b._honest(lie))
        assert "nothing was done" in sent.pop(), lie
    for fine in ("I can't adjust the controls directly, boss.", "You're currently playing Roblox.", "I haven't opened it yet.", "You were heading for Louisville."):
        b._corrected = 0
        run(b._honest(fine))
        assert not sent, fine
    b._acted = time.time()
    run(b._honest("I've opened the map."))
    assert not sent


def test_speaking_brings_a_fresh_picture(monkeypatch):
    sent = []

    class Bridge:
        _speaking = False

        async def send_frame(self, j):
            sent.append(time.time())

    n = [0]
    monkeypatch.setattr(screenwatch, "grab", lambda front=False: (n.__setitem__(0, n[0] + 1) or b"j", bytes([n[0] * 50 % 250]) * 1296))
    monkeypatch.setattr(screenwatch, "private", lambda asleep=False: False)
    monkeypatch.setattr(popups, "SESSIONS", [NS(bridge=Bridge())])
    monkeypatch.setattr(config, "WATCH_CHECK_SEC", 999)

    async def go():
        screenwatch.start(0, True, always=True)
        await asyncio.sleep(1.6)
        first = len(sent)
        screenwatch.look_now()
        await asyncio.sleep(.7)
        screenwatch.stop()
        return first

    assert run(go()) == 1 and len(sent) == 2
