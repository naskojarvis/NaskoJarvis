"""v10: pages with real photos, the browser test, repairs that change tactics, honesty, projects and the new everyday tools."""
import asyncio
import io
import json
import os
import subprocess
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from nasko import agent, config, evidence, llm, photos, popups, projects, server, versions, webtest
from nasko.tools import REGISTRY, file_tools, life_tools as life, maker_tools as mk, run_tool, studio_tools as studio, web_tools
from nasko.tools.common import ffmpeg

BASE = f"http://localhost:{config.PORT}"
CHROME = next((str(p) for p in Path("/opt/pw-browsers").glob("chromium-*/chrome-linux64/chrome")), "") if Path("/opt/pw-browsers").exists() else ""
needs_browser = pytest.mark.skipif(not CHROME and os.name != "nt", reason="no browser here")


def run(c):
    return asyncio.run(c)


async def yes(*_):
    return True


async def no(*_):
    return False


def photo(q="x", size=(320, 200)):
    b = io.BytesIO()
    Image.new("RGB", size, "#8a4b2a").save(b, "JPEG")
    return {"title": q, "author": "Ana <b>", "license": "CC BY-SA 4.0", "source": f"https://commons.wikimedia.org/wiki/{q.replace(' ', '_')}", "jpeg": b.getvalue(), "w": size[0], "h": size[1], "url": "https://x/y.jpg"}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(projects, "BASE", tmp_path / "projects")
    monkeypatch.setattr(popups, "SESSIONS", [None])
    monkeypatch.setattr(photos, "find", lambda wishes, each=3, topic='': [photo(w) for w in wishes])
    monkeypatch.setattr(mk, "open_file", lambda p: None)
    monkeypatch.setattr(studio, "open_file", lambda p: None)
    monkeypatch.setattr(web_tools, "wiki_article", lambda t, lang="en", chars=1: {"title": t, "summary": "facts", "url": "https://bg.wikipedia.org/wiki/x"})
    if CHROME:
        monkeypatch.setenv("NASKO_CHROME", CHROME)


PLAN = {"language": "bg", "title": "Пловдив", "subtitle": "Град на <седем> тепета", "palette": "stone", "cover_photo": "Plovdiv", "facts_title": "В числа", "facts": [{"number": "2019", "label": "столица"}], "closing": "Ела.",
        "sections": [{"heading": "Античният театър", "text": "От I век.", "bullets": ["Траян"], "photo": "Plovdiv theatre", "caption": "Театърът"}, {"heading": "Капана", "text": "Галерии.", "bullets": [], "photo": "Kapana", "caption": ""}]}
REAL_FIND = photos.find
GOOD = "<!doctype html><html><head><meta name='viewport' content='width=device-width'><title>T</title></head><body><h1>Hello there</h1></body></html>"


# ------------------------------------------------------------------ pages

@needs_browser
@pytest.mark.parametrize("kind", ["presentation", "page"])
def test_a_page_about_plovdiv_has_photos_that_really_show(monkeypatch, events, kind):
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: json.dumps(PLAN) if "Plan a" in p else "Пловдив")
    out = run(run_tool("make_page", {"request": "страница за Пловдив със снимки", "kind": kind, "sections": 3}, yes))
    assert out["verified"] is True and out["project"] == "plovdiv" and out["photos"] == 3
    html = Path(out["made"]).read_text(encoding="utf-8")
    assert html.count("data:image/jpeg;base64,") >= 3 and "&lt;седем&gt;" in html and "Ana &lt;b&gt;" in html and "upload.wikimedia" not in html
    d = projects.base() / "plovdiv"
    assert (d / "thumb.jpg").stat().st_size > 1000 and len(list((d / "photos").glob("*.jpg"))) == 3
    steps = [e for e in events if e["type"] == "build"]
    assert steps[-1]["done"] and steps[-1]["ok"] and [s["percent"] for s in steps] == sorted(s["percent"] for s in steps)


@needs_browser
def test_the_browser_test_sees_what_is_wrong(tmp_path):
    page = tmp_path / "p.html"
    page.write_text(GOOD.replace("</h1>", "</h1><img alt='Theatre' src='missing.jpg'><script>nothing.here()</script><div style='width:900px'>wide</div>"), encoding="utf-8")
    res = webtest.check(page)
    assert not res["ok"] and res["broken"][0]["alt"] == "Theatre"
    assert "photos don't show" in res["problems"][0] and any("script error" in p for p in res["problems"]) and any("too wide" in p for p in res["problems"])
    page.write_text(GOOD, encoding="utf-8")
    assert webtest.check(page)["ok"]


@needs_browser
def test_repair_uses_real_photos_first_and_never_repeats_itself(monkeypatch, tmp_path):
    page, asked = tmp_path / "plovdiv.html", []
    page.write_text(GOOD.replace("</h1>", "</h1><img alt='Roman theatre' src='https://invalid.localhost.test/a.jpg'>"), encoding="utf-8")
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: asked.append(p) or "<!-- change: made it blue -->\n" + GOOD.replace("<h1>", "<h1 style='color:blue'>"))
    out = run(run_tool("fix_page", {"path": str(page)}, yes))
    assert out["verified"] is True and "1 real photos" in out["changes"][0] and not asked and "data:image/jpeg" in page.read_text(encoding="utf-8")
    out = run(run_tool("fix_page", {"path": str(page), "problem": "още не е синьо"}, yes))
    assert out["changes"] == ["made it blue"] and "put 1 real photos inside the page" in asked[0] and "PICTURE_1" in asked[0] and "base64" not in asked[0]
    assert len(versions.history(page)) >= 1
    assert "error" in run(run_tool("fix_page", {"path": str(page), "problem": "x"}, no))        # not one of his own projects: he asks


@needs_browser
def test_an_app_is_built_tested_and_repaired(monkeypatch):
    answers = iter(["```html\n" + GOOD.replace("</body>", "<script>broken(</script></body>") + "```", "<!-- change: fixed the script -->\n" + GOOD])
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: next(answers))
    out = run(run_tool("build_app", {"goal": "a counter", "name": "Counter"}, yes))
    assert out["verified"] is True and projects.meta(projects.base() / "counter")["ok"]


def test_a_page_that_cannot_be_tested_is_never_called_finished(monkeypatch, tmp_path):
    monkeypatch.setattr(webtest, "_run", lambda *a: (_ for _ in ()).throw(RuntimeError("I need Google Chrome")))
    res = webtest.check(tmp_path / "x.html")
    assert not res["ok"] and mk._verdict(res)["verified"] is False


def test_photo_wishes_become_photos_or_a_calm_colour(monkeypatch):
    monkeypatch.setattr(photos, "find", lambda w, each=3, topic='': [photo(w[0]), None])
    html, n = mk._fill_photos('<img src="{{photo: Rila lake}}"><img src="{{ photo: nothing like this }}">')
    assert n == 1 and "{{" not in html and "data:image/jpeg" in html and "data:image/svg+xml" in html


# ------------------------------------------------------------------ honesty

def test_writing_or_opening_a_page_with_dead_photos_says_so(tmp_path):
    f = tmp_path / "a.html"
    out = run(run_tool("write_text_file", {"path": str(f), "content": "<img src='nowhere.jpg'>"}, yes))
    assert "NOT READY" in out["result"] and "fix_page" in out["result"]
    assert "didn't open it yet" in run(run_tool("open_path", {"path": str(f)}, yes))["result"]


def test_the_worker_is_shown_what_failed_before_he_answers(monkeypatch, tmp_path):
    f = tmp_path / "p.html"
    f.write_text(GOOD, encoding="utf-8")
    monkeypatch.setattr(webtest, "check", lambda p: {"ok": False, "problems": ["3 of 3 photos don't show"]})
    led = evidence.Ledger()
    led.add("write_text_file", {"path": str(f)}, {"result": "Wrote"})
    led.add("web_search", {"query": "x"}, {"error": "No results"})
    first = led.objection()
    assert "photos don't show" in first and "web_search failed" in first
    monkeypatch.setattr(webtest, "check", lambda p: {"ok": True, "problems": []})
    assert led.objection() == "" and led.checked
    led.add("make_page", {}, {"verified": False, "still_wrong": ["empty"]})
    assert "empty" in led.objection()
    led.add("make_page", {}, {"verified": True})
    assert "make_page" not in led.failed


def test_prompts_ask_for_the_truth():
    from nasko import persona

    text = persona.build_system_prompt() if hasattr(persona, "build_system_prompt") else Path(persona.__file__).read_text(encoding="utf-8")
    assert "verified" in text and "make_page" in text and "verified" in Path(agent.__file__).read_text(encoding="utf-8")


def test_guessed_user_names_lead_home(monkeypatch, tmp_path):
    home = tmp_path / "Users" / "nasko"
    (home / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    file_tools._known.cache_clear()
    assert file_tools._resolve(str(tmp_path / "Users" / "User" / "Desktop" / "a.html")) == home / "Desktop" / "a.html"
    assert file_tools._resolve("Desktop/a.html") == home / "Desktop" / "a.html" and file_tools._resolve(str(home / "x.txt")) == home / "x.txt"
    file_tools._known.cache_clear()


def test_search_has_a_plan_b(monkeypatch):
    class Dead:
        def text(self, *a, **k):
            raise RuntimeError("No results found.")

    monkeypatch.setattr(web_tools, "_ddgs", lambda: Dead())
    monkeypatch.setattr(llm, "client", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    assert web_tools.web_search("Пловдив")["results"][0]["url"].startswith("https://bg.wikipedia.org")


# ------------------------------------------------------------------ projects and the window

def test_projects_versions_and_the_sealed_preview():
    d = projects.new("Моят град", "page", "x")
    projects.write(d, "index.html", GOOD)
    projects.write(d, "index.html", GOOD.replace("Hello there", "Second"))
    assert d.name == "moyat-grad" and projects.all_()[0]["versions"] == 2 and projects.find("моят град") == d
    c = TestClient(server.app, base_url=BASE)
    r = c.get("/preview/moyat-grad/index.html")
    assert r.status_code == 200 and "Second" in r.text and r.headers["content-security-policy"].startswith("sandbox allow-scripts") and "allow-same-origin" not in r.headers["content-security-policy"]
    (projects.base() / "secret.txt").write_text("s")
    for bad in ("/preview/moyat-grad/project.json", "/preview/moyat-grad/..%2Fsecret.txt", "/preview/..%2F..%2Fx/a", "/preview/moyat-grad/%2Fetc%2Fpasswd", "/preview/nope/index.html"):
        assert c.get(bad).status_code == 404
    assert c.get("/api/projects").json()[0]["title"] == "Моят град"
    assert c.get("/api/projects", headers={"Origin": "null"}).status_code == 403           # a page in the preview can't ask Nasko anything


# ------------------------------------------------------------------ photos and video

def test_photo_edit_does_what_was_asked(monkeypatch, tmp_path):
    p = tmp_path / "a.jpg"
    Image.new("RGB", (400, 300), "#446688").save(p)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: json.dumps([{"do": "brightness", "amount": 30}, {"do": "warmer", "amount": 20}, {"do": "crop", "ratio": "1:1"}, {"do": "text", "text": "Лято 2026", "where": "bottom"}, {"do": "impossible", "text": "remove the car"}, {"do": "explode"}]))
    out = run(run_tool("photo_edit", {"path": str(p), "wish": "..."}, yes))
    img = Image.open(out["saved"])
    assert img.size == (300, 300) and img.getpixel((5, 5))[0] > 0x44 and out["done"][-1] == "text" and len(out["not_possible"]) == 2
    assert Image.open(p).size == (400, 300)
    for step in ({"do": "rotate", "amount": 90}, {"do": "flip"}, {"do": "sepia"}, {"do": "black_and_white"}, {"do": "blur", "amount": 30}, {"do": "border", "amount": 5}, {"do": "round_corners"}, {"do": "resize", "width": 100}, {"do": "crop", "box": [10, 10, 90, 90]}, {"do": "cooler"}):
        assert studio._apply(Image.open(p).convert("RGBA"), step).width


def test_clips_for_tiktok_and_best_moments(tmp_path):
    v = tmp_path / "game.mp4"
    subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=60", "-f", "lavfi", "-i", "sine=frequency=300:duration=60", "-af", "volume='if(between(t,40,44),1,0.02)':eval=frame",
                    "-shortest", str(v)], check=True)
    out = studio.clip_edit(str(v), start=2, end=6, vertical=True, text="Здравей, TikTok!", speed=2)
    assert out["seconds"] == pytest.approx(2, abs=0.3)
    info = subprocess.run([ffmpeg(), "-i", out["saved"]], capture_output=True, text=True).stderr
    assert "1080x1920" in info and "Audio" in info
    assert "error" in studio.clip_edit(str(v), start=100)
    clips = studio.best_moments(str(v), count=1, seconds=6)["clips"]
    minute, sec = clips[0].split(" ")[0].split(":")
    assert 38 <= int(minute) * 60 + int(sec) <= 45


# ------------------------------------------------------------------ everyday

def test_spending_habits_and_birthdays(monkeypatch):
    said = []
    from nasko import proactive

    monkeypatch.setattr(proactive, "say", lambda t, k="nudge": said.append(t))
    life.spending("add", 4.5, "lunch", "food")
    life.spending("add", 5.5, "snacks", "food")
    assert life.spending()["total"] == {"EUR": 10.0} and life.spending("remove", what="lunch")["result"].startswith("Removed")
    life.habits("add", "Read")
    assert "1 days" in life.habits("done", "read")["result"] and "error" in life.habits("done", "swim")
    assert life._streak([(date.today() - timedelta(days=i)).isoformat() for i in range(1, 5)]) == 4
    soon = date.today() + timedelta(days=3)
    life.birthdays("add", "Mum", f"{soon:%m-%d}")
    life.birthday_tick(time.time())
    life.birthday_tick(time.time())
    assert len(said) == 1 and "3 days" in said[0]
    assert life._next_birthday("2012-02-29", date(2027, 1, 1)) == date(2027, 3, 1) and life._next_birthday("01-05", date(2026, 12, 25)) == date(2027, 1, 5)


def test_game_boost_never_offers_the_game_or_the_system():
    for name in ("javaw", "Minecraft.Windows", "explorer", "claude", "Discord", "python", "MsMpEng", "dwm"):
        assert life._KEEP.match(name) or life._GAMES.match(name), name
    assert not life._KEEP.match("Teams") and not life._GAMES.match("spotify")


def test_backup_and_restore_bring_the_memory_back(monkeypatch, tmp_path):
    monkeypatch.setattr(life, "_resolve", lambda p: tmp_path / p)
    (config.DATA_DIR / "facts.json").write_text("[1]")
    (config.DATA_DIR / "google_token.json").write_text("secret")
    out = life.backup_nasko()
    names = zipfile.ZipFile(out["saved"]).namelist()
    assert out["verified"] and "facts.json" in names and "google_token.json" not in names
    (config.DATA_DIR / "facts.json").write_text("[]")
    monkeypatch.setattr(life, "need_file", lambda p, k=None: Path(p))
    life.backup_nasko("restore", out["saved"])
    assert (config.DATA_DIR / "facts.json").read_text() == "[1]"
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../main.py", "x")
    assert "error" in life.backup_nasko("restore", str(evil))


def test_update_keeps_settings_and_can_go_back(monkeypatch, tmp_path):
    root = tmp_path / "NaskoJarvis"
    (root / "nasko").mkdir(parents=True)
    (root / "nasko" / "__init__.py").write_text('__version__ = "1.0.0"')
    (root / ".env").write_text("KEY=mine")
    monkeypatch.setattr(config, "ROOT", root)
    monkeypatch.setattr(life, "_resolve", lambda p: tmp_path / p)
    monkeypatch.setattr(life, "_restart", lambda: None)
    (tmp_path / "downloads").mkdir()
    with zipfile.ZipFile(tmp_path / "downloads" / "NaskoJarvis-v99.zip", "w") as z:
        for n, t in (("NaskoJarvis/nasko/__init__.py", '__version__ = "99.0.0"'), ("NaskoJarvis/.env", "KEY=stolen"), ("NaskoJarvis/data/x.json", "x"), ("NaskoJarvis/../../out.txt", "x")):
            z.writestr(n, t)
    assert "99.0.0" in life.update_nasko()["newer"] and "Update me" in life._ask_update({"action": "install"})
    assert "error" in run(run_tool("update_nasko", {"action": "install"}, no))
    life.update_nasko("install")
    assert "99" in (root / "nasko" / "__init__.py").read_text() and (root / ".env").read_text() == "KEY=mine" and not (root / "data").exists() and not (tmp_path.parent / "out.txt").exists()
    life.update_nasko("undo")
    assert "1.0.0" in (root / "nasko" / "__init__.py").read_text()


def test_run_and_fix_repairs_a_program(monkeypatch, tmp_path):
    p = tmp_path / "a.py"
    p.write_text("import maths\nprint(maths.sqrt(16))\n")
    monkeypatch.setattr(llm, "ask", lambda *a, **k: json.dumps({"cause": "The module is called math.", "change": "Renamed it.", "missing_package": "", "code": "import math\nprint(math.sqrt(16))\n"}))
    out = run(run_tool("run_and_fix", {"path": str(p)}, yes))
    assert out["verified"] and "4.0" in out["output"] and versions.history(p)
    assert set(REGISTRY) >= {"make_page", "publish_page", "game_boost", "free_games", "homework_help"}


def test_photo_search_waits_when_told_to_and_keeps_to_the_right_place(monkeypatch):
    calls, small = [], Image.new("RGB", (300, 200))

    class R:
        def __init__(self, code, data=None):
            self.status_code, self.data, self.headers = code, data, {"Retry-After": "2"}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self):
            return self.data

    def entry(i, title, about):
        return {"title": f"File:{title}.jpg", "index": i, "imageinfo": [{"mime": "image/jpeg", "width": 2000, "height": 1300, "size": 5, "url": f"https://u/{i}.jpg", "thumburl": f"https://u/thumb/1280px-{i}.jpg", "descriptionurl": f"https://c/{i}",
                "extmetadata": {"Artist": {"value": "<a>Ana</a>"}, "LicenseShortName": {"value": "CC0"}, "ImageDescription": {"value": about}, "Categories": {"value": "Theatres|Spain"}}}]}

    def get(url, **kw):
        calls.append(kw["params"]["gsrsearch"])
        return R(429) if len(calls) == 1 else R(200, {"query": {"pages": {str(i): entry(i, t, a) for i, t, a in ((1, "Teatro romano de Merida", "in Spain"), (2, "Roman theatre Plovdiv", "Plovdiv"), (3, "Map of Plovdiv", "map"))}}})

    slept = []
    monkeypatch.setattr(photos.time, "sleep", slept.append)
    monkeypatch.setattr(photos.requests, "get", get)
    monkeypatch.setattr(photos, "_seen_answers", {})
    got = photos.commons("Roman theatre", 5)
    assert 2 in slept and [g["title"] for g in got] == ["Teatro romano de Merida", "Roman theatre Plovdiv"] and "Spain" in got[0]["about"] and "/330px-" in got[0]["small"]
    photos.commons("Roman theatre", 5)
    assert len(calls) == 2                      # the same question isn't asked again
    rows = [[{**g, "look": small} for g in got]]
    asked = []
    monkeypatch.setattr(llm, "ask", lambda p, **k: asked.append(p) or '{"1": "A2"}')
    assert photos.choose(["Roman theatre"], rows, "Plovdiv")[0]["title"].endswith("Plovdiv") and "in Spain" in asked[0] and "belong to: Plovdiv" in asked[0]
    monkeypatch.setattr(llm, "ask", lambda p, **k: (_ for _ in ()).throw(RuntimeError("503")))
    assert photos.choose(["Roman theatre"], rows, "Plovdiv")[0]["title"].endswith("Plovdiv")            # nobody could look: only a matching name counts


def test_a_page_without_photos_is_not_called_finished(monkeypatch):
    monkeypatch.setattr(photos, "find", lambda w, each=3, topic="": [None] * len(w))
    monkeypatch.setattr(webtest, "check", lambda *a: {"ok": True, "tested": True, "problems": [], "photos_shown": 0})
    monkeypatch.setattr(llm, "ask", lambda p, *a, **k: json.dumps(PLAN) if "Plan a" in p else "Пловдив")
    out = run(run_tool("make_page", {"request": "Пловдив със снимки"}, yes))
    assert out["verified"] is False and "no photos" in out["still_wrong"][0] and len(out["no_photo_for"]) == 2


def test_every_slide_gets_a_real_photo_of_the_place(monkeypatch):
    look = Image.new("RGB", (300, 200))
    item = lambda i, t="Plovdiv": {"title": f"{t} {i}", "about": "", "source": f"s{t}{i}", "urls": ["u"], "author": "A", "license": "CC0"}
    monkeypatch.setattr(photos, "commons", lambda q, n=6: [item(i) for i in range(8)] + [item(1, "Merida")] if q == "Plovdiv" else [])
    monkeypatch.setattr(photos, "article", lambda q, n=6: [])
    monkeypatch.setattr(photos, "category", lambda q, n=6: [])
    monkeypatch.setattr(photos, "_small", lambda o: {**o, "look": look})
    monkeypatch.setattr(photos, "fetch", lambda o: None if o["title"].endswith("2") else {**o, "jpeg": b"x", "w": 1, "h": 1})      # one can't be downloaded: take the next
    monkeypatch.setattr(llm, "ask", lambda p, **k: '["A3", "A1", "A2", "B1"]')
    got = REAL_FIND(["Kapana", "Theatre", "Hills"], topic="Plovdiv")
    assert [g["title"] for g in got] == ["Plovdiv 0", "Plovdiv 1", "Plovdiv 5"] and all(g["stand_in"] for g in got)


def test_when_the_photo_search_is_busy_the_article_helps(monkeypatch):
    monkeypatch.setattr(photos, "commons", lambda q, n=6: (_ for _ in ()).throw(RuntimeError("too busy")))
    monkeypatch.setattr(photos, "article", lambda q, n=6: [{"title": q, "source": "s", "urls": ["u"]}])
    assert photos.search("Rila Monastery", 2)[0]["title"] == "Rila Monastery"
    data = {"query": {"pages": {"-1": {"title": "File:A.jpg", "imageinfo": [{"mime": "image/jpeg", "width": 900, "height": 600, "thumburl": "https://x/1280px-A.jpg", "extmetadata": {"LicenseShortName": {"value": "Fair use"}}}]}}}}
    assert photos._entries(data, "x") == []
