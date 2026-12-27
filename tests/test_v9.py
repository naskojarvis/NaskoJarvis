"""v9: model fallback, instant commands, apps, rules, setups, safety, time machine, shortcuts, subscriptions, chat and the new window's API."""
import asyncio
import json
import time
from datetime import date
from types import SimpleNamespace as NS

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from nasko import brain, chat, config, instant, live, llm, popups, proactive, problems, rules, server, snippets, usage, versions
from nasko.tools import REGISTRY, apps_tools as apps, autopilot_tools as auto, everyday_tools as ev, run_tool, safety_tools as safe, self_tools, todo_tools

BASE = f"http://localhost:{config.PORT}"


def run(c):
    return asyncio.run(c)


async def yes(*_):
    return True


async def no(*_):
    return False


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmpmem):
    monkeypatch.setattr(popups, "SESSIONS", [])
    monkeypatch.setattr(config, "CALENDAR_BACKEND", "local")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    llm._resting.clear()
    rules._seen.update(apps=None, power=None, low=set(), sizes={})


# ------------------------------------------------------------------ models

def fake_gemini(answers):
    tried = []

    class G:
        class models:
            @staticmethod
            def generate_content(model, contents, config):
                tried.append((model, config.thinking_config.thinking_level.value if config and config.thinking_config else None))
                r = answers.get(model, "ok")
                if isinstance(r, Exception):
                    raise r
                return NS(text=r, usage_metadata=NS(prompt_token_count=10, candidates_token_count=5, thoughts_token_count=3))

    return G, tried


def test_over_the_limit_goes_straight_to_the_next_model_and_is_remembered():
    g, tried = fake_gemini({"gemini-helium": RuntimeError("429 RESOURCE_EXHAUSTED quota")})
    assert llm.generate(g, model="gemini-helium", contents="x", think="low").text == "ok"
    assert tried == [("gemini-helium", "LOW"), (config.TEXT_FALLBACKS[0], "LOW")]
    day = usage.today()
    assert day["gemini-helium"]["limit"] == 1 and day[config.TEXT_FALLBACKS[0]] == {"calls": 1, "in": 10, "out": 8, "limit": 0}
    assert "limit reached" in " ".join(self_tools.gemini_usage()["today"])


def test_a_busy_or_slow_model_makes_room_and_rests():
    g, tried = fake_gemini({"gemini-helium": TimeoutError("read timed out")})
    llm.generate(g, model="gemini-helium", contents="x", think="low")
    llm.generate(g, model="gemini-helium", contents="x", think="low")
    assert [m for m, _ in tried] == ["gemini-helium", config.TEXT_FALLBACKS[0], config.TEXT_FALLBACKS[0]]         # the second time he doesn't wait for it


def test_retired_model_is_replaced_and_old_ones_get_no_thinking_level():
    g, tried = fake_gemini({"gemini-2.5-flash": RuntimeError("404 NOT_FOUND")})
    assert llm.generate(g, model="gemini-2.5-flash", contents="x", think="low").text == "ok"
    assert tried[0] == ("gemini-2.5-flash", None) and len(tried) == 2


def test_voice_model_falls_back_and_remembers(monkeypatch):
    monkeypatch.setattr(config, "LIVE_MODEL", "new-1")
    monkeypatch.setattr(config, "LIVE_FALLBACKS", ["new-1", "old-1"])
    seen = []

    class CM:
        def __init__(self, model, cfg):
            self.model, self.blocking = model, cfg.tools[0].function_declarations[0].behavior is not None

        async def __aenter__(self):
            seen.append((self.model, self.blocking))
            if self.model == "new-1":
                raise RuntimeError("1008 model not found")
            return "session"

        async def __aexit__(self, *a):
            seen.append("closed")

    client = NS(aio=NS(live=NS(connect=lambda model, config: CM(model, config))))

    async def go():
        b = live.LiveBridge(yes, yes, NS())
        async with b.open(client) as s:
            assert s == "session" and b.model == "old-1"

    run(go())
    assert seen == [("new-1", True), ("new-1", False), ("old-1", True), "closed"]
    assert live.WORKS.all()[0]["model"] == "old-1" and live.variants()[0][0] == "new-1"        # still tries the wanted one first next time
    live.WORKS.save([{"id": "m", "model": "new-1", "blocking": False}])
    assert live.variants()[0] == ("new-1", False)


def test_a_bad_key_is_not_retried(monkeypatch):
    class CM:
        async def __aenter__(self):
            raise RuntimeError("API key not valid")

    n = []

    async def go():
        async with live.LiveBridge(yes, yes, NS()).open(NS(aio=NS(live=NS(connect=lambda **k: n.append(1) or CM())))):
            pass

    with pytest.raises(RuntimeError):
        run(go())
    assert len(n) == 1


# ------------------------------------------------------------------ instant commands

@pytest.mark.parametrize("said,want", [
    ("Hey Nasko, turn the volume to 40 percent please", ("set_volume", {"level": 40})), ("звук 30", ("set_volume", {"level": 30})), ("set a timer for ten minutes", ("set_timer", {"seconds": 600})),
    ("сложи таймер за 5 минути", ("set_timer", {"seconds": 300})), ("open Spotify", ("open_app", {"name": "Spotify"})), ("open my notes", ("open_jarvis_app", {"app": "notes"})), ("what is 12*7", ("calculate", {"expression": "12*7"})),
    ("open chrome and search for cats", None), ("12", None), ("open youtube.com", None), ("what is the capital of France", None), ("delete my files", None), ("", None), ("set the volume to 40 when Ivan calls", None)])
def test_instant_parsing(said, want):
    assert instant.parse(said) == want


def test_chat_uses_instant_first_then_the_brain(monkeypatch):
    asked = []

    async def think(goal, confirm=None, extra_system=""):
        asked.append((goal, extra_system))
        return "gemini", "Paris."

    monkeypatch.setattr(brain, "run_task", think)
    assert run(chat.answer("add milk to my todo list", None)) == ("Added to your to-do list: milk", True) and not asked
    assert run(chat.answer("Capital of France?", None)) == ("Paris.", False)
    assert "milk" in asked[0][1]                          # it knows what was said before


# ------------------------------------------------------------------ apps and rules
WINGET = """\r   - \r   \\ \r                                                                                \r
Name                 Id                     Version  Match     Source
---------------------------------------------------------------------
OBS Studio           OBSProject.OBSStudio   32.1.0             winget
OBS Studio (Beta)    OBSProject.OBSStudio.Pre 33.0   Tag: obs  winget
"""


def test_winget_table_and_choice(monkeypatch):
    rows = apps.table(WINGET)
    assert rows[0][:3] == ["OBS Studio", "OBSProject.OBSStudio", "32.1.0"]
    assert apps.table("Име   Ид      Версия\n---------------------\nVLC   A.VLC   3.0\n") == [["VLC", "A.VLC", "3.0"]]
    apps._find.cache_clear()
    calls = []
    monkeypatch.setattr(apps, "_winget", lambda a, t=60: calls.append(a) or (WINGET if a[0] == "search" else "Successfully installed"))
    assert apps.pick("obs studio")[1] == "OBSProject.OBSStudio"
    asked = []

    async def ok(q, *_):
        asked.append(q)
        return True

    assert "is installed" in run(run_tool("install_app", {"name": "obs studio"}, ok))["result"] and "OBSProject.OBSStudio" in asked[0] and "licence" in asked[0]
    apps._find.cache_clear()
    with pytest.raises(ValueError, match="Which one"):
        apps.pick("obs")
    assert "declined" in run(run_tool("install_app", {"name": "obs studio"}, no))["error"]


def test_file_rule_moves_new_files_only(tmp_path, monkeypatch):
    src, dest = tmp_path / "in", tmp_path / "School"
    src.mkdir()
    (src / "old.pdf").write_text("old")
    import os

    os.utime(src / "old.pdf", (1e9, 1e9))
    said = []
    monkeypatch.setattr(proactive, "say", lambda t, k="": said.append(t))
    assert "move it to" in run(run_tool("add_rule", {"when": "file", "what": str(src), "pattern": "*.pdf", "then": "move_to", "value": str(dest)}, yes))["result"]
    rules.RULES.update(rules.RULES.all()[0]["id"], since=time.time() - 5)
    r = rules.RULES.all()[0]
    monkeypatch.setattr(rules, "_new_files", lambda rule, real=rules._new_files: [p for p in real(rule) if p.name != "old.pdf"])        # ctime can't be faked
    (src / "new.pdf").write_text("new")
    (src / "pic.png").write_text("x")
    (src / "half.pdf.crdownload").write_text("x")
    rules.tick()                                       # first look: is it still growing?
    assert (src / "new.pdf").exists()
    rules.tick()
    assert (dest / "new.pdf").read_text() == "new" and (src / "old.pdf").exists() and (src / "pic.png").exists() and "Moved new.pdf" in said[0]
    assert rules.RULES.get(r["id"])["runs"] == 1


def test_app_rule_fires_once_when_it_opens(monkeypatch):
    now, said = [{"explorer"}], []
    monkeypatch.setattr(rules, "running", lambda: now[0])
    monkeypatch.setattr(proactive, "say", lambda t, k="": said.append(t))
    run(run_tool("add_rule", {"when": "app_opened", "what": "Minecraft", "then": "say", "value": "Have fun!"}, yes))
    for apps_ in ({"explorer"}, {"explorer"}, {"explorer", "title:minecraft 1.21"}, {"explorer", "title:minecraft 1.21"}, {"explorer"}, {"title:minecraft 1.21"}):
        now[0] = apps_
        rules.tick()
    assert said == ["Have fun!", "Have fun!"]


def test_broken_rules_switch_themselves_off_and_bad_ones_are_refused(monkeypatch):
    monkeypatch.setattr(proactive, "say", lambda t, k="": None)
    r = rules.RULES.add({"when": "app_opened", "what": "x", "then": "move_to", "value": "/nope", "name": "n", "on": True, "since": 0})
    monkeypatch.setattr(rules, "act", lambda *a: (_ for _ in ()).throw(RuntimeError("no")))
    for _ in range(5):
        rules._fire(rules.RULES.get(r["id"]))
    assert rules.RULES.get(r["id"])["on"] is False
    for bad in ({"when": "never", "then": "say", "value": "x"}, {"when": "app_opened", "what": "x", "then": "tool", "value": '{"name": "nope"}'}, {"when": "app_opened", "then": "say", "value": "x"}):
        assert "error" in run(run_tool("add_rule", bad, yes))
    assert "declined" in run(run_tool("add_rule", {"when": "unplugged", "then": "say", "value": "x"}, no))["error"]


def test_setup_puts_windows_back(monkeypatch):
    exe = "C:/x/code.exe"
    wins = [{"hwnd": 1, "exe": exe, "title": "main.py - Code", "rect": [0, 0, 900, 800], "max": False}, {"hwnd": 2, "exe": exe, "title": "notes - Code", "rect": [900, 0, 1800, 800], "max": True}]
    monkeypatch.setattr(auto, "_open_windows", lambda: wins)
    assert "2 windows" in auto.window_setup("save", "Coding setup")["result"]
    moved = []
    monkeypatch.setattr(auto, "_place", lambda h, w: moved.append((h, w["rect"][0])))
    wins[0]["rect"], wins[1]["rect"] = [5, 5, 50, 50], [7, 7, 70, 70]
    assert "is back" in run(run_tool("window_setup", {"action": "open", "name": "coding"}, yes))["result"]
    assert sorted(moved) == [(1, 0), (2, 900)]


def test_pc_doctor_runs_here(monkeypatch):
    out = auto.pc_doctor("slow")
    assert out["findings"] and out["numbers"]["processor"].endswith("%")


# ------------------------------------------------------------------ safety

@pytest.mark.parametrize("url,sign", [("http://paypa1.com/login", "looks like paypal"), ("http://paypa1-login.xyz", "looks like paypal"), ("https://secure.arnazon.com", "looks like amazon"), ("https://discord.gift-nitro.xyz", "mentions discord"), ("https://google.com@evil.ru/x", "trick"), ("https://xn--pple-43d.com", "letters"),
                                      ("https://1.2.3.4/a", "number"), ("https://site.com/free.exe", "program"), ("https://steamcommunlty.top", "ending")])
def test_bad_links_show_signs(url, sign):
    assert any(sign in s for s in safe.link_signs(url)[0]), safe.link_signs(url)


@pytest.mark.parametrize("url", ["https://www.google.com/search?q=x", "https://github.com/a/b", "https://accounts.google.com", "https://www.paypal.com/bg", "https://discord.com/channels/1", "https://bbc.co.uk/news", "https://www.speedy.bg"])
def test_good_links_dont(url):
    assert safe.link_signs(url)[0] == []


def test_leak_page_only_sends_five_characters(monkeypatch):
    asked = []
    monkeypatch.setattr("requests.get", lambda url, **k: asked.append(url) or NS(text="AAA:5\r\nBBB:0", raise_for_status=lambda: None))
    c = TestClient(server.app, base_url=BASE)
    assert c.get("/api/leak/ABCDE").json() == {"endings": {"AAA": "5", "BBB": "0"}} and asked[0].endswith("/ABCDE")
    assert c.get("/api/leak/ABCDEF0123").status_code in (400, 404)
    page = c.get("/leakcheck").text
    assert "hash.slice(0, 5)" in page and "password" in page


def test_time_machine(tmp_path):
    f = tmp_path / "essay.txt"
    f.write_text("first")
    import os

    os.utime(f, (1000, 1000))
    assert run(run_tool("time_machine", {"action": "protect", "path": str(f)}))["files_now"] == 1
    f.write_text("second")
    os.utime(f, (2000, 2000))
    assert versions.keep(f) and not versions.keep(f)
    f.write_text("third, a mistake")
    os.utime(f, (3000, 3000))
    versions.keep(f)
    assert len(run(run_tool("time_machine", {"action": "history", "path": str(f)}))["versions"]) == 3
    assert "is back" in run(run_tool("time_machine", {"action": "restore", "path": str(f), "version": 2}, yes))["result"] and f.read_text() == "second"
    f.unlink()                                          # even a deleted file can come back
    run(run_tool("time_machine", {"action": "restore", "path": "essay", "version": 1}, yes))
    assert f.exists()


# ------------------------------------------------------------------ everyday

def test_text_shortcut_matches_and_needs_ok(monkeypatch):
    monkeypatch.setattr(snippets, "start", lambda: True)
    assert "declined" in run(run_tool("text_shortcut", {"action": "add", "key": "mail", "text": "a@b.c"}, no))["error"]
    run(run_tool("text_shortcut", {"action": "add", "key": "mail", "text": "me@example.com {date}"}, yes))
    hits = []
    monkeypatch.setattr(snippets, "_expand", lambda s: (hits.append(s["text"]), snippets._state.update(typed="", busy=False)))
    monkeypatch.setattr(snippets.threading, "Thread", lambda target, args, daemon: NS(start=lambda: target(*args)))
    for ch in "hi ;mailx;mai;MAIL":
        snippets.on_press(NS(char=ch))
    assert len(hits) == 2 and time.strftime("%d.%m.%Y") in snippets.fill(hits[0]) and len(snippets._state["typed"]) <= 24


def test_details_refuse_secrets():
    assert "Saved" in ev.my_details("set", "city", "Sofia")["result"]
    assert "error" in ev.my_details("set", "card number", "1") and "error" in ev.my_details("set", "x", "4111 1111 1111 1111")
    assert ev.details() == {"city": "Sofia"}


def test_renewal_days():
    assert ev.renew("2026-01-31", "month", date(2026, 2, 1)) == date(2026, 2, 28)
    assert ev.renew("2026-01-31", "month", date(2026, 3, 1)) == date(2026, 3, 31)
    assert ev.renew("2024-02-29", "year", date(2026, 1, 1)) == date(2026, 2, 28)
    assert ev.renew("2026-12-20", "week", date(2026, 12, 25)) == date(2026, 12, 27)
    assert ev.renew("2027-05-01", "month", date(2026, 12, 25)) == date(2027, 5, 1)


def test_subscription_total_and_warning(monkeypatch):
    ev.subscriptions("add", "Netflix", 12, "eur", "month", date.today().isoformat())
    ev.subscriptions("add", "Domain", 24, "eur", "yearly", "2026-01-01")
    assert ev.subscriptions()["per_month"] == {"EUR": 14.0}
    said = []
    monkeypatch.setattr(proactive, "say", lambda t, k="": said.append(t))
    ev.subs_tick(0)
    ev.subs_tick(0)
    assert len(said) == 1 and "Netflix" in said[0]


def test_scanner_straightens_and_whitens():
    img = Image.new("RGB", (1000, 800), (60, 40, 30))
    d = ImageDraw.Draw(img)
    corners = [(200, 100), (780, 160), (740, 720), (160, 640)]
    d.polygon(corners, fill=(170, 165, 150))
    d.line((300, 300, 650, 330), fill=(40, 40, 40), width=14)
    page = np.asarray(ev.flatten(img, corners).convert("L"))
    assert page.mean() > 225 and page.min() < 60 and page[5:-5, 5:-5][0].mean() > 200


# ------------------------------------------------------------------ self repair and the window

def test_failures_are_remembered_without_secrets(monkeypatch):
    async def boom():
        return await run_tool("translate_text", {"text": "x", "to_language": "bg"})

    monkeypatch.setattr(REGISTRY["translate_text"], "func", lambda **k: 1 / 0)
    run(boom())
    problems.record("t", {"api_key": "s3cret"}, KeyError("x"))
    assert problems.LOG.all()[0]["tool"] == "translate_text" and "s3cret" not in json.dumps(problems.LOG.all())
    monkeypatch.setattr(llm, "ask", lambda *a, **k: '{"cause": "It divided by zero.", "try_this": [], "bug_in_the_code": true}')
    assert "zero" in self_tools.self_repair("explain", "translate text")["cause"]
    assert self_tools._package("ModuleNotFoundError: No module named 'PIL'") == "pillow" and self_tools._package("No module named 'evil_thing'") == ""


def test_window_api(monkeypatch):
    c = TestClient(server.app, base_url=BASE)
    tools = c.get("/api/tools").json()
    assert len(tools) > 280 and any(t["name"] == "convert_units" and t["args"][0]["needed"] for t in tools)
    assert c.post("/api/run", json={"name": "calculate", "args": {"expression": "2+2"}}).json()["result"] == "2+2 = 4"
    assert c.post("/api/run", json={"name": "nope"}).status_code == 404
    assert c.post("/api/run", json={"name": "calculate", "args": {}}, headers={"origin": "https://evil.example"}).status_code == 403
    todo_tools.add_todo("one")
    day = c.get("/api/today").json()
    assert day["todos"][0]["text"] == "one" and day["level"]["level"] == 1
    assert c.get("/api/avatar.png").content[:4] == b"\x89PNG"


def test_short_link_works_again(monkeypatch):
    from nasko.tools import info_tools

    monkeypatch.setattr(info_tools.requests, "get", lambda u, params, **k: NS(raise_for_status=lambda: None, json=lambda: {"shorturl": "https://is.gd/x", "asked": params}))
    monkeypatch.setattr("pyperclip.copy", lambda t: None)
    assert info_tools.shorten_url("https://example.com/a")["short"] == "https://is.gd/x"


def test_every_tool_is_in_the_check():
    from nasko import toolcheck

    f = {k: "x" for k in ("txt", "txt2", "list", "json", "py", "png", "jpg", "pdf", "form", "mp4", "db", "sub", "old", "dir", "bad", "page", "pauses")}
    missing = {n for n, t in REGISTRY.items() if t.category != "my own tools" or n in ("make_tool", "my_tools")} - {n for n, _ in toolcheck.cases(f)} - set(toolcheck.WHY)
    assert not missing


def test_wikipedia_and_stocks_read_the_new_answers(monkeypatch):
    from nasko.tools import lookup_tools, web_tools

    wiki = {"query": {"pages": {"1": {"title": "Пловдив", "extract": "Град в България."}}}}
    asked = []
    monkeypatch.setattr(web_tools.requests, "get", lambda u, **k: asked.append((u, k["headers"]["User-Agent"])) or NS(ok=True, status_code=200, raise_for_status=lambda: None, json=lambda: wiki))
    assert web_tools.wikipedia("Пловдив")["summary"].startswith("Град") and asked[0][0].startswith("https://bg.") and "Mozilla" not in asked[0][1]
    chart = {"chart": {"result": [{"meta": {"regularMarketPrice": 110, "currency": "USD", "shortName": "Apple"}, "indicators": {"quote": [{"close": [90, 100, 110]}]}}]}}
    monkeypatch.setattr("requests.get", lambda u, **k: NS(ok=True, status_code=200, json=lambda: chart))
    assert lookup_tools.stock_price("aapl")["change_since_the_day_before"] == "+10.0%"
    monkeypatch.setattr("requests.get", lambda u, **k: NS(ok=False, status_code=404, json=lambda: {"chart": {"result": None}}))
    assert "No price" in lookup_tools.stock_price("nope")["error"]
