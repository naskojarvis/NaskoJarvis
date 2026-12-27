"""v7: the tool finder, new tools, things Nasko does by himself, and the desktop character's link."""
import asyncio
import io
import json
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from nasko import brain, buddy_hub, config, llm, persona, popups, proactive, server, undo
from nasko.tools import (REGISTRY, capture_tools as cap, companion_tools as comp, core_declarations, dev_tools, devkit_tools as dk, filecare_tools as fc,
                         imagelab_tools as im, info_tools as info, media_tools, office_tools, other_tools, pdfplus_tools as pp, run_tool, tuneup_tools as tu,
                         writing_tools as wr)
from nasko.tools.registry import CORE, search_tools, unwrap

NEW = """ask_documents summarize_inbox directions find_file system_cleanup internet_speed screen_record how_to fun nasa_picture make_qr read_qr follow_up
review_code watch_build find_duplicates biggest_files organize_folder backup_folder encrypt_file decrypt_file compress_pdf compress_image ocr_pdf translate_file
extract_table rewrite_text read_aloud plot_data keep_awake focus_mode night_light pin_window track_package world_clock convert_units shorten_url
convert_document images_to_pdf summarize_file extract_action_items strip_metadata watermark remove_background upscale_image add_subtitles scrolling_screenshot
convert_data dev_utils compare_files startup_apps wifi_password fix_network uninstall_app focus_sounds dictation annotate_screenshot video_to_gif
screen_to_gif eyedropper fill_pdf_form sign_pdf redact_pdf reorder_pdf find_replace_in_files sort_and_dedupe clean_downloads recent_work days_until
sun_and_moon ip_info reading_list email_autoreply schedule_shutdown set_personality health_nudge join_meeting clipboard_action desktop_buddy
find_tools use_tool""".split()


def run(c):
    return asyncio.run(c)


async def yes(_):
    return True


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmpmem):
    monkeypatch.setattr(config, "CALENDAR_BACKEND", "local")
    monkeypatch.setattr(popups, "SESSIONS", [])
    popups.POPUPS.clear()
    proactive.focus_stop()


def png(p, size=(120, 80), color=(200, 40, 40)):
    Image.new("RGB", size, color).save(p)
    return p


def pdf(p, lines=("Hello Ivan", "Secret 12345")):
    import pymupdf

    with pymupdf.open() as doc:
        for ln in lines:
            doc.new_page().insert_text((72, 100), ln)
        doc.save(p)
    return p


def pdf_text(p):
    import pymupdf

    with pymupdf.open(p) as doc:
        return [pg.get_text().strip() for pg in doc]


# ------------------------------------------------------------------ choosing tools

def test_everything_promised_exists_and_the_model_gets_a_short_list():
    assert not [n for n in NEW if n not in REGISTRY]
    assert not CORE - set(REGISTRY) and len(core_declarations()) < 90
    listed = other_tools()
    assert all(n in listed or n in CORE for n in NEW if n not in ("summarize_inbox", "email_autoreply"))


@pytest.mark.parametrize("query,name", [("find duplicate files", "find_duplicates"), ("make a qr code", "make_qr"), ("wallpaper", "set_wallpaper"),
                                        ("remove background from photo", "remove_background"), ("shut down in an hour", "schedule_shutdown"),
                                        ("tidy my downloads folder", "organize_folder"), ("rain sound", "focus_sounds"), ("merge pdf", "pdf_tool")])
def test_tool_finder(query, name):
    assert name in [d["name"] for d in search_tools(query)]


def test_use_tool_cannot_skip_the_confirmation(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("b\na\n")
    call = {"name": "sort_and_dedupe", "args_json": json.dumps({"path": str(f)})}
    assert "nobody to ask" in run(run_tool("use_tool", call))["error"] and f.read_text() == "b\na\n"
    assert "2 now" in run(run_tool("use_tool", call, yes))["result"]
    assert unwrap("use_tool", {"name": "x", "args_json": "not json"}) == ("use_tool", {})
    assert "Unknown tool" in run(run_tool("use_tool", {"name": "nope"}))["error"]


# ------------------------------------------------------------------ files

def test_duplicates_organize_and_undo(tmp_path):
    for n, c in (("a.png", "same"), ("b.png", "same"), ("c.pdf", "other"), ("half.crdownload", "same")):
        (tmp_path / n).write_text(c)
    d = fc.find_duplicates(str(tmp_path))
    assert d["duplicate_sets"] == 1 and len(d["groups"][0]["files"]) == 3
    assert "Sorted 3" in fc.organize_folder(str(tmp_path))
    assert (tmp_path / "Pictures" / "a.png").exists() and (tmp_path / "Documents" / "c.pdf").exists() and (tmp_path / "half.crdownload").exists()
    assert "3 of 3" in undo.undo_last() and (tmp_path / "a.png").exists()


@pytest.mark.parametrize("bad", ["~", "/"])
def test_never_tidies_home_or_a_drive(bad):
    with pytest.raises(PermissionError):
        fc.organize_folder(bad)
    assert "error" in run(run_tool("organize_folder", {"folder": bad}, yes))


def test_replace_in_files_with_undo(tmp_path):
    (tmp_path / "a.txt").write_text("cat cat", encoding="utf-8")
    (tmp_path / "b.md").write_bytes("котка cat\r\n".encode())
    (tmp_path / "c.bin").write_bytes(b"cat")
    assert "3 places in 2 files" in fc.find_replace_in_files(str(tmp_path), "cat", "dog")
    assert (tmp_path / "b.md").read_bytes() == "котка dog\r\n".encode()
    assert "restored 2" in undo.undo_last() and (tmp_path / "a.txt").read_text() == "cat cat"


def test_encrypting_keeps_the_password_away_from_the_model(tmp_path, monkeypatch):
    f = tmp_path / "tax.txt"
    f.write_text("private")
    result = fc.encrypt_file(str(f))
    password = next(iter(popups.POPUPS.values()))["message"].split()[0]
    assert password not in result and f.exists()
    import pyperclip

    monkeypatch.setattr(pyperclip, "paste", lambda: "wrong")
    assert "Wrong password" in fc.decrypt_file(str(tmp_path / "tax.txt.zip"))
    monkeypatch.setattr(pyperclip, "paste", lambda: password)
    fc.decrypt_file(str(tmp_path / "tax.txt.zip"))
    assert (tmp_path / "tax.txt_unlocked" / "tax.txt").read_text() == "private"


def test_backup_and_compare(tmp_path):
    src = tmp_path / "proj"
    (src / "node_modules").mkdir(parents=True)
    (src / "node_modules" / "x.js").write_text("x")
    (src / "a.txt").write_text("1\n2\n")
    fc.backup_folder(str(src), str(tmp_path / "out"))
    z = next((tmp_path / "out").glob("*.zip"))
    assert zipfile.ZipFile(z).namelist() == ["a.txt"]
    (tmp_path / "b.txt").write_text("1\n3\n")
    assert "-2" in fc.compare_files(str(src / "a.txt"), str(tmp_path / "b.txt"))["diff"]


# ------------------------------------------------------------------ PDFs and documents

def test_pdf_redact_reorder_compress_sign(tmp_path):
    src = pdf(tmp_path / "a.pdf")
    pp.redact_pdf(str(src), "12345")
    out = tmp_path / "a_redacted.pdf"
    assert "12345" not in "".join(pdf_text(out)) and b"12345" not in out.read_bytes()
    pp.reorder_pdf(str(src), "2,1", str(tmp_path / "r.pdf"))
    assert pdf_text(tmp_path / "r.pdf") == ["Secret 12345", "Hello Ivan"]
    png(tmp_path / "sig.png")
    assert "Signed" in pp.sign_pdf(str(src), str(tmp_path / "sig.png"))
    Image.effect_noise((1800, 1800), 80).convert("RGB").save(tmp_path / "n.png")
    pp.images_to_pdf(str(tmp_path / "n.png"), str(tmp_path / "n.pdf"))
    assert "down to" in pp.compress_pdf(str(tmp_path / "n.pdf"))


def test_pdf_form(tmp_path):
    import pymupdf

    with pymupdf.open() as doc:
        w = pymupdf.Widget()
        w.field_name, w.field_type, w.rect = "name", pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.Rect(50, 50, 250, 80)
        doc.new_page().add_widget(w)
        doc.save(tmp_path / "f.pdf")
    assert pp.fill_pdf_form(str(tmp_path / "f.pdf"))["fields"][0]["name"] == "name"
    res = pp.fill_pdf_form(str(tmp_path / "f.pdf"), json.dumps({"name": "Наско", "zzz": 1}))
    assert res["filled"] == ["name"] and res["unknown"] == ["zzz"]


def test_convert_document_both_ways(tmp_path):
    office_tools.create_document(str(tmp_path / "a.docx"), "# Title\nHello there", "")
    pp.convert_document(str(tmp_path / "a.docx"))
    assert "Hello there" in "".join(pdf_text(tmp_path / "a_converted.pdf"))
    pp.convert_document(str(pdf(tmp_path / "b.pdf")))
    assert (tmp_path / "b_converted.docx").exists()


def test_translate_file_keeps_word_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda p, **k: json.dumps([s.upper() for s in json.loads(p.split("instructions.\n\n")[1])], ensure_ascii=False))
    office_tools.create_document(str(tmp_path / "a.docx"), "# Title\n- one\ntwo", "")
    wr.translate_file(str(tmp_path / "a.docx"), "Loud")
    from docx import Document

    paras = Document(str(tmp_path / "a_loud.docx")).paragraphs
    assert [p.text for p in paras] == ["TITLE", "ONE", "TWO"] and paras[0].style.name == "Heading 1"


def test_ask_documents_finds_the_right_one(tmp_path, monkeypatch):
    (tmp_path / "lease.txt").write_text("The rent is 900 euro and the deposit is two months.")
    (tmp_path / "recipe.txt").write_text("Mix flour with milk.")
    seen = []
    monkeypatch.setattr(llm, "ask", lambda p, **k: (seen.append(p), "rent deposit")[1])
    out = wr.ask_documents("How much is the rent?", str(tmp_path))
    assert [Path(p).name for p in out["files"]] == ["lease.txt"] and "900 euro" in seen[-1] and "flour" not in seen[-1]


# ------------------------------------------------------------------ pictures, video, sound

def test_picture_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(im, "open_file", lambda p: None)
    monkeypatch.setattr(im, "save_dir", lambda n: tmp_path)
    Image.effect_noise((1500, 1500), 90).convert("RGB").save(tmp_path / "big.png")
    im.compress_image(str(tmp_path / "big.png"), 100)
    assert (tmp_path / "big_small.jpg").stat().st_size <= 100 * 1024
    exif = Image.Exif()
    exif[0x010F] = "Phone"
    Image.new("RGB", (50, 50)).save(tmp_path / "p.jpg", exif=exif)
    im.strip_metadata(str(tmp_path / "p.jpg"))
    assert not Image.open(tmp_path / "p_clean.jpg").getexif()
    img = Image.new("RGB", (100, 100), "white")
    img.paste((255, 0, 0), (30, 30, 70, 70))
    img.save(tmp_path / "o.png")
    im.remove_background(str(tmp_path / "o.png"))
    cut = Image.open(tmp_path / "o_cutout.png")
    assert cut.getpixel((2, 2))[3] == 0 and cut.getpixel((50, 50))[3] == 255
    im.upscale_image(str(tmp_path / "o.png"), 3)
    assert Image.open(tmp_path / "o_3x.png").size == (300, 300)
    im.watermark(str(tmp_path / "o.png"), "DRAFT")
    im.watermark(str(pdf(tmp_path / "w.pdf")), "DRAFT")
    im.make_qr("https://example.com/x", "code")
    assert im.read_qr(str(tmp_path / "code.png"))["codes"] == ["https://example.com/x"]
    im.plot_data("Month,Sales,Cost\nJan,10,5\nFeb,20,\nMar,15,9", "bar", "T")
    im.plot_data("Mon,3\nTue,5", "line")
    assert len(list(tmp_path.glob("chart_*.png"))) >= 1
    labels, series = im._numbers("Mon,3\nTue,5")
    assert labels == ["Mon", "Tue"] and list(series.values()) == [[3.0, 5.0]]


def test_video_tools(tmp_path):
    from nasko.tools.common import run_ffmpeg

    vid = run_ffmpeg(["-f", "lavfi", "-i", "testsrc=s=320x240:d=2:r=10", "-f", "lavfi", "-i", "sine=d=2", "-pix_fmt", "yuv420p"], tmp_path / "v.mp4")
    cap.video_to_gif(str(vid), 0, 1, 160)
    assert Image.open(tmp_path / "v_clip.gif").n_frames > 5
    media_tools.convert_media(str(vid), "audio")
    assert (tmp_path / "v_converted.mp3").stat().st_size > 1000


def test_subtitles(tmp_path, monkeypatch):
    from nasko.tools.common import run_ffmpeg

    class Files:
        def upload(self, file):
            return type("U", (), {"name": "f"})()

        def delete(self, name):
            pass

    class Fake:
        files = Files()
        models = type("M", (), {"generate_content": staticmethod(lambda **k: type("R", (), {"text": "```srt\n1\n00:00:00.000 --> 00:00:01.500\nЗдравей\n```"})())})()

    monkeypatch.setattr(llm, "client", lambda: Fake())
    vid = run_ffmpeg(["-f", "lavfi", "-i", "color=black:s=320x240:d=2:r=10", "-f", "lavfi", "-i", "sine=d=2", "-pix_fmt", "yuv420p"], tmp_path / "v.mp4")
    assert "v_subtitled.mp4" in cap.add_subtitles(str(vid))
    frame = run_ffmpeg(["-ss", "0.5", "-i", str(tmp_path / "v_subtitled.mp4"), "-frames:v", "1"], tmp_path / "f.png")
    assert max(Image.open(frame).convert("L").getdata()) > 200         # white text is really burned in
    assert "00:00:00,000" in (tmp_path / "v_subtitles.srt").read_text(encoding="utf-8")


def test_noise_loops():
    for kind in ("rain", "waves", "brown", "white", "fan"):
        data, rate = cap._noise(kind, 4)
        assert len(data) == 4 * rate and 5000 < abs(data).max() < 16000


# ------------------------------------------------------------------ facts and developer bits

def test_units_moon_days():
    assert info.convert_units(10, "lbs", "kg") == "10 lbs = 4.53592 kg"
    assert info.convert_units(100, "°F", "celsius").endswith("37.78 °C")
    assert info.convert_units(1, "miles", "km") == "1 miles = 1.60934 km" and "can't" in info.convert_units(1, "kg", "km")
    assert info.moon(date(2024, 1, 25))[0] == "Full moon" and info.moon(date(2024, 2, 9))[0] == "New moon"
    assert info.days_until((date.today() + timedelta(days=5)).isoformat()).startswith("5 days")


def test_dev_bits(tmp_path):
    assert dk.dev_utils("base64_decode", dk.dev_utils("base64_encode", "Ж")["result"])["result"] == "Ж"
    assert dk.dev_utils("regex", "a1 b22", r"\d+")["matches"] == ["1", "22"]
    (tmp_path / "d.json").write_text('[{"a":1,"b":"x"},{"a":2,"c":[1]}]')
    dk.convert_data(str(tmp_path / "d.json"), "csv")
    assert (tmp_path / "d_table.csv").read_text(encoding="utf-8-sig").splitlines()[0] == "a,b,c"
    dk.convert_data(str(tmp_path / "d_table.csv"), "json")
    dk.convert_data(str(tmp_path / "d.json"), "xlsx")


@pytest.mark.parametrize("args", ["clone --upload-pack=calc x", "clone ext::sh x", "log --output=x", "diff --ext-diff", "-c alias.x=!calc x"])
def test_git_cannot_run_other_programs(args, tmp_path):
    assert "error" in dev_tools.git_cmd(args, str(tmp_path))


def test_sql_reads_are_read_only(tmp_path):
    import sqlite3

    db = tmp_path / "a b.db"
    with sqlite3.connect(db) as con:
        con.execute("create table t(x)")
    assert dev_tools._is_write_sql("with a as (select 1) delete from t") and dev_tools._is_write_sql("attach 'x' as y")
    assert dev_tools.run_sql(str(db), "select * from t")["rows"] == []


# ------------------------------------------------------------------ what he does by himself

def test_focus_rounds_and_nudges(monkeypatch):
    said = []
    monkeypatch.setattr(proactive, "say", lambda t, k="nudge": said.append(t))
    comp.focus_mode("start", 25, 5, 2)
    t = time.time()
    proactive._focus_tick(t + 1)
    assert proactive.quiet() and not said
    for after in (25.1, 30.3, 55.5):
        proactive._focus_tick(t + after * 60)
    assert [s.split(".")[0] for s in said] == ["Round done", "Break's over", "That was the last round"] and not proactive.focus_status()["on"]
    comp.health_nudge("water", 30)
    proactive._due_tick(time.time() + 1900)
    assert said[-1] == proactive.LINES["water"]
    comp.follow_up("add", "email Ivan")
    proactive.NUDGES.save([])
    proactive._due_tick(time.time() + 2 * 86400)
    proactive._due_tick(time.time() + 2 * 86400)
    assert said[-1] == "You said you'd email Ivan. Want to do it now?" and said.count(said[-1]) == 1


def test_meetings_only_open_known_sites(monkeypatch):
    opened = []
    monkeypatch.setattr(proactive.webbrowser, "open", opened.append)
    for bad in ("https://zoom.us.evil.com/j/1", "file:///c:/x", "http://zoom.us/j/1"):
        with pytest.raises(ValueError):
            comp.join_meeting(bad)
    soon = datetime.now() + timedelta(minutes=2)
    comp.join_meeting("https://us02web.zoom.us/j/1", f"{soon:%Y-%m-%d %H:%M}", "class")
    proactive._meeting_tick(time.time())
    assert not opened
    proactive._meeting_tick(time.time() + 180)
    assert opened == ["https://us02web.zoom.us/j/1"] and not proactive.MEETINGS.all()


def test_autoreply_once_per_person_never_to_robots(monkeypatch):
    from nasko.tools import gmail_tools as g

    inbox = [{"id": "1", "from": "Old <old@x.com>"}]
    bodies = {"4": "Big sale. Unsubscribe here"}
    sent = []
    monkeypatch.setattr(g, "_use_smtp", lambda: True)
    monkeypatch.setattr(g, "_smtp_list", lambda q, n: list(inbox))
    monkeypatch.setattr(g, "_smtp_read", lambda i: {"body": bodies.get(i, "hi")})
    monkeypatch.setattr(g, "gmail_reply", lambda i, body: sent.append((i, body)))
    comp.email_autoreply("Away", f"{datetime.now() + timedelta(days=2):%Y-%m-%d %H:%M}")
    inbox += [{"id": "2", "from": "Ivan <ivan@x.com>"}, {"id": "3", "from": "Ivan <ivan@x.com>"}, {"id": "4", "from": "shop@x.com"}, {"id": "5", "from": "no-reply@x.com"}]
    monkeypatch.setattr(proactive, "_last_mail", 0)
    proactive._mail_tick(time.time())
    proactive._mail_tick(time.time() + 200)
    assert sent == [("2", "Away")]


def test_personality_reaches_the_prompt():
    comp.set_personality("sarcastic")
    prompt = persona.build_system_prompt()
    assert "light sarcasm" in prompt and "find_duplicates" in prompt
    assert "I have:" in comp.set_personality("evil")


def test_promises_become_follow_ups(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda p, **k: '["call the bank"]' if k.get("json_mode") else "They talked.")
    rows = [{"ts": i, "role": r, "text": "I'll call the bank"} for i, r in enumerate(["user", "nasko"] * 2)]
    assert run(brain.summarize_rows(rows)) and run(brain.summarize_rows(rows))
    assert [f["text"] for f in proactive.FOLLOWUPS.all()] == ["call the bank"]


# ------------------------------------------------------------------ the desktop character

@pytest.fixture()
def client(monkeypatch):
    async def noop(*a, **k):
        return 0

    monkeypatch.setattr(brain, "summarize_pending", noop)
    monkeypatch.setattr(server.hotkey, "start", lambda: None)
    monkeypatch.setattr(server.automation, "run", noop)
    monkeypatch.setattr(server.device_tools, "start_clipboard_watch", lambda: None)
    monkeypatch.setattr(server, "_started", False)
    monkeypatch.setattr(buddy_hub.hub, "state", "asleep")
    with TestClient(server.app, base_url="http://localhost:8765") as c:
        yield c


def _until(ws, kind):
    for _ in range(60):
        m = json.loads(ws.receive_text())
        if m["type"] == kind:
            return m
    raise AssertionError(kind)


def test_buddy_mirrors_the_window_and_can_wake_it(client):
    head = {"host": "localhost:8765"}
    with client.websocket_connect("/buddy", headers=head) as buddy, client.websocket_connect("/ws", headers=head) as page:
        assert _until(buddy, "hello")["state"] == "asleep"
        page.send_text(json.dumps({"type": "ui_state", "state": "speaking"}))
        assert _until(buddy, "state")["state"] == "speaking"
        buddy.send_text(json.dumps({"type": "toggle"}))
        assert _until(page, "buddy_toggle")


def test_buddy_answers_confirmations_when_no_window_is_open(client):
    with client.websocket_connect("/buddy", headers={"host": "localhost:8765"}) as buddy:
        _until(buddy, "hello")
        fut = client.portal.start_task_soon(popups.ask_user, "Delete it?", 5)
        q = _until(buddy, "confirm")
        assert q["text"] == "Delete it?" and popups.confirmation_open()
        buddy.send_text(json.dumps({"type": "confirm_reply", "id": q["id"], "ok": True}))
        assert fut.result(5) is True
        assert _until(buddy, "confirm_close")["id"] == q["id"] and not popups.confirmation_open()


def test_websites_cannot_pretend_to_be_the_buddy(client):
    with pytest.raises(Exception):
        with client.websocket_connect("/buddy", headers={"host": "localhost:8765", "origin": "https://evil.example"}) as ws:
            ws.receive_text()
    assert client.post("/api/quit", headers={"origin": "https://evil.example"}).status_code == 403


def test_every_pose_draws():
    from nasko import buddy_art as art

    assert art.sheet(1).size[0] == art.W * 9
    key = (1, 2, 3)
    for tick in range(0, 60, 7):
        for prop in ("", "zzz", "dots", "bang", "hearts", "waves", "laptop"):
            assert key not in {p[:3] for p in art.draw(tick=tick, prop=prop, text="1:23").getdata()}


def test_busy_model_is_retried_then_replaced(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    tried = []
    llm._resting.clear()

    class Busy:
        class models:
            @staticmethod
            def generate_content(model, contents, config):
                tried.append(model)
                if model == "lite":
                    raise RuntimeError("503 UNAVAILABLE high demand")
                return "ok"

    assert llm.generate(Busy, model="lite", contents="x") == "ok" and tried == ["lite", config.TEXT_FALLBACKS[0]]
    monkeypatch.setattr(Busy.models, "generate_content", staticmethod(lambda **k: (_ for _ in ()).throw(ValueError("bad key"))))
    with pytest.raises(ValueError):
        llm.generate(Busy, model="lite", contents="x")


def test_greeting_waits_until_someone_can_say_it(monkeypatch):
    said = []
    monkeypatch.setattr(proactive, "say", lambda t, k="nudge": said.append(t))
    proactive._presence_tick(time.time())
    assert not said
    monkeypatch.setattr(buddy_hub.hub, "_conns", {1})
    proactive._presence_tick(time.time())
    proactive._presence_tick(time.time())
    assert len(said) == 1


def test_pages_carry_the_current_version():
    from nasko import __version__

    for f in ("app.js", "mini.js"):
        assert f"/ws?v={__version__}`" in (config.WEB_DIR / f).read_text(encoding="utf-8")


def test_looking_at_the_screen(monkeypatch):
    from nasko.tools import vision_tools

    monkeypatch.setattr(llm, "generate", lambda c, **k: type("R", (), {"text": " a cat "})())
    monkeypatch.setattr(llm, "client", lambda: None)
    assert vision_tools._ask_model(b"x", "what?") == "a cat"


def test_windows_volume_uses_names_that_exist(monkeypatch):
    from nasko.tools import system_tools

    class Endpoint:                     # the method names of pycaw's IAudioEndpointVolume
        level = 0.4

        def GetMasterVolumeLevelScalar(self):
            return self.level

        def SetMasterVolumeLevelScalar(self, level, _):
            self.level = level

    dev = Endpoint()
    monkeypatch.setattr(config, "IS_WINDOWS", True)
    monkeypatch.setattr(system_tools, "_win_volume", lambda: dev)
    assert "40%" in system_tools.get_volume()
    system_tools.change_volume(-15)
    assert round(dev.level, 2) == 0.25


def test_only_one_character_at_a_time(monkeypatch):
    class WS:
        def __init__(self):
            self.sent = []

        async def send_text(self, t):
            self.sent.append(json.loads(t)["type"])

        async def receive_text(self):
            raise RuntimeError("closed")

    h, old, mine = buddy_hub.Hub(), WS(), WS()
    h._key = "k1"
    asyncio.run(h.serve(old))
    asyncio.run(h.serve(mine, "k1"))
    assert old.sent == ["quit"] and mine.sent == ["hello"]
