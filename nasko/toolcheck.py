"""python -m nasko.toolcheck : tries every tool for real, in a scratch folder, and writes data/toolcheck.txt.

Your notes, to-dos, settings and files are left alone: Nasko's data folder is swapped for an empty one first. Tools that would send something, change
the PC for good, take over the mouse or need an account you haven't set up are listed as skipped, with the reason.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import config

SKIP = {
    "starts long background work": "work_through",
    "sends something to other people": "gmail_send gmail_reply whatsapp_send telegram_send telegram_send_file telegram_send_screenshot discord_send email_autoreply",
    "changes your mail": "gmail_trash gmail_mark_read gmail_save_attachment",
    "would close, lock or restart things": "power_action close_app kill_process schedule_shutdown toggle_wifi_bluetooth fix_network go_to_sleep vpn_connect vpn_disconnect set_autostart set_audio_device uninstall_app",
    "installs programs": "install_app",
    "takes over your mouse, keyboard or windows": "click click_on_screen move_mouse type_text press_key hotkey scroll focus_window show_desktop snap_windows window_control read_selection dictation fill_form repeat_task pin_window clipboard_action annotate_screenshot eyedropper extract_table",
    "opens windows or pages": "open_app open_url open_path search_in_browser play_youtube join_meeting open_in_editor floating_window run_project track_package browser_control leaked_password_check scrolling_screenshot make_desktop_icon desktop_buddy open_jarvis_app show_popup",
    "needs the camera or microphone": "look_through_camera record_meeting",
    "prints on paper or changes how your screen looks": "print_file set_wallpaper night_light",
    "needs an account you haven't set up": "ha_call_service ha_scene ha_set_light ha_set_temperature ha_switch ha_state ha_list_devices spotify_control spotify_play spotify_queue spotify_volume spotify_now_playing vpn_status telegram_receive_file",
    "sends a picture of your screen or its sound to Gemini, so you start it yourself": "watch_screen live_captions describe_screen read_text_on_screen",
    "shows a private password": "wifi_password",
    "puts something on the internet": "publish_page",
    "needs OBS, which has to run and be set up": "stream_helper",
    "records your microphone": "lesson_notes",
    "draws an arrow and sends a picture of your screen": "show_where point_at",
    "opens a game window": "play_chess",
    "works on real jobs at night": "night_work",
    "opens the player and makes sound": "play_song",
    "opens a window with games": "play_game",
    "presses keys in your games": "play_along hold_keys game_skill play_for_me",
    "starts a Minecraft world": "minecraft_friend",
    "opens a door in your home network": "phone_drop",
    "renames your screenshots": "name_screenshots",
    "would test itself in a circle": "test_myself",
    "lays text over your screen": "translate_screen",
}
WHY = {n: why for why, names in SKIP.items() for n in names.split()}


def scratch(d: Path) -> dict[str, str]:
    """Small made-up files to try the tools on."""
    from PIL import Image, ImageDraw

    from .tools.common import ffmpeg, quiet

    (d / "sub").mkdir()
    (d / "note.txt").write_text("Meeting with Ivan on Friday at 10. Ana must send the budget by Monday.\nThe total is 120 euro.\n", encoding="utf-8")
    (d / "note2.txt").write_text("Meeting with Ivan on Friday at 11.\n", encoding="utf-8")
    (d / "copy of note.txt").write_text((d / "note.txt").read_text(encoding="utf-8"), encoding="utf-8")
    (d / "list.txt").write_text("pear\napple\npear\n", encoding="utf-8")
    (d / "data.json").write_text('[{"name": "Ana", "age": 14}, {"name": "Ivan", "age": 15}]', encoding="utf-8")
    (d / "code.py").write_text("def add(a, b):\n    return a - b\n\nprint(add(2, 2))\n", encoding="utf-8")
    (d / "bad.py").write_text("import maths\nprint(maths.sqrt(16))\n", encoding="utf-8")
    (d / "page.html").write_text('<!doctype html><html lang="bg"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Пловдив</title><style>img{width:100%;max-width:600px}</style><h1>Пловдив</h1>'
                                 '<img alt="Античен театър" src="https://upload.wikimedia.org/wikipedia/commons/9/99/Plovdiv_made_up_address.jpg"><p>Градът на седемте тепета.</p></html>', encoding="utf-8")
    img = Image.new("RGB", (800, 500), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle((60, 60, 300, 220), fill="red")
    draw.text((340, 100), "TOTAL 120 EUR", fill="black", font_size=44)
    img.save(d / "pic.png")
    img.convert("RGB").save(d / "pic.jpg")
    import pymupdf

    with pymupdf.open() as doc:
        for t in ("Page one. Hello Ivan, the code is 12345.", "Page two."):
            doc.new_page().insert_text((72, 100), t)
        doc.save(d / "doc.pdf")
        page = doc[0]
        w = pymupdf.Widget()
        w.field_name, w.field_type, w.rect = "name", pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.Rect(72, 200, 300, 220)
        page.add_widget(w)
        doc.save(d / "form.pdf")
    quiet([ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15:duration=3", "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-pix_fmt", "yuv420p", "-shortest", str(d / "clip.mp4")], 60)
    (d / "clips").mkdir()
    (d / "mc" / "mods").mkdir(parents=True)
    import zipfile

    with zipfile.ZipFile(d / "mc" / "mods" / "check.jar", "w") as z:
        z.writestr("fabric.mod.json", '{"id": "check", "version": "1", "depends": {"cloth-config": "*"}}')
    for n in (330, 550):
        quiet([ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15:duration=8", "-f", "lavfi", "-i", f"sine=frequency={n}:duration=8", "-pix_fmt", "yuv420p", "-shortest", str(d / "clips" / f"{n}.mp4")], 60)
    quiet([ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-af", "volume='if(between(t,2,5),0,1)':eval=frame", str(d / "pauses.wav")], 60)
    import sqlite3

    db = sqlite3.connect(d / "db.sqlite")
    db.execute("create table t(a)")
    db.execute("insert into t values(7)")
    db.commit()
    db.close()
    quiet(["git", "init", "-q", str(d / "sub")], 20)
    shutil.copy(d / "note.txt", d / "old.txt")
    return {k: str(d / v) for k, v in {"txt": "note.txt", "txt2": "note2.txt", "list": "list.txt", "json": "data.json", "py": "code.py", "png": "pic.png", "jpg": "pic.jpg", "pdf": "doc.pdf", "form": "form.pdf",
                                       "mp4": "clip.mp4", "db": "db.sqlite", "sub": "sub", "bad": "bad.py", "page": "page.html", "old": "old.txt", "pauses": "pauses.wav"}.items()} | {"dir": str(d)}


def cases(f: dict) -> list[tuple[str, dict]]:
    """(tool, arguments), in an order where later ones can use what earlier ones made."""
    future, tomorrow = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + 86400 * 3)), time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400))
    D = f["dir"]
    C = [
        # quick facts, everyday
        ("get_datetime", {}), ("calculate", {"expression": "12*7"}), ("convert_units", {"value": 5, "from_unit": "kg", "to_unit": "lb"}), ("generate_password", {}), ("days_until", {"what": "2027-06-01"}),
        ("world_clock", {"places": "Tokyo, New York"}), ("sun_and_moon", {"city": "Sofia"}), ("fun", {"kind": "coin"}), ("fun", {"kind": "joke"}), ("dev_utils", {"action": "sha256", "text": "a"}),
        ("set_timer", {"seconds": 500, "label": "check"}), ("list_timers", {}), ("cancel_timer", {"label": "check"}), ("remind_at", {"when": future, "text": "check"}), ("list_reminders", {}), ("cancel_reminder", {"text_or_id": "check"}),
        ("copy_to_clipboard", {"text": "nasko tool check"}), ("read_clipboard", {}), ("clipboard_history", {}), ("summarize_clipboard", {}), ("transform_clipboard", {"instruction": "make it upper case"}),
        # memory, lists, plans
        ("remember", {"fact": "The check likes blue"}), ("recall", {"query": "blue"}), ("forget", {"query": "The check likes blue"}), ("add_note", {"text": "check note"}), ("read_notes", {}), ("delete_note", {"text": "check note"}), ("clear_notes", {}),
        ("recent_chats", {}), ("search_past_chats", {"query": "hello"}), ("forget_chat_history", {}), ("add_todo", {"text": "check todo"}), ("list_todos", {}), ("complete_todo", {"item": "check"}),
        ("calendar_add", {"title": "check event", "start": future}), ("calendar_agenda", {"days": 7}), ("calendar_update", {"event_id": "$event", "title": "check event 2"}), ("find_free_time", {"day": tomorrow}), ("calendar_delete", {"event_id": "$event"}),
        ("follow_up", {"action": "add", "text": "check it"}), ("health_nudge", {"kind": "water"}), ("health_nudge", {"kind": "all", "off": True}), ("focus_mode", {"action": "status"}), ("reading_list", {"action": "save", "item": "https://example.com", "title": "Example"}),
        ("set_personality", {"style": "classic"}), ("save_contact", {"name": "Check", "phone": "+359888123456"}), ("list_contacts", {}), ("my_level", {}), ("subscriptions", {"action": "add", "name": "Check", "price": 5}), ("subscriptions", {}),
        ("my_details", {"action": "set", "name": "city", "value": "Sofia"}), ("my_details", {}), ("text_shortcut", {"action": "list"}), ("minecraft", {"action": "portal", "name": "to nether", "x": 80, "z": 160}),
        ("save_routine", {"name": "check", "steps_json": '[{"tool": "get_datetime", "args": {}}]'}), ("list_routines", {}), ("run_routine", {"name": "check"}), ("delete_routine", {"name": "check"}), ("daily_briefing", {}),
        ("schedule_task", {"goal": "check", "when": future}), ("watch_for", {"kind": "file", "target": D}), ("list_scheduled", {}), ("cancel_scheduled", {"item": "all"}),
        ("add_rule", {"when": "file", "what": D, "pattern": "*.xyz", "then": "say", "value": "hi"}), ("my_rules", {}), ("my_rules", {"action": "remove", "name": "xyz"}),
        # files
        ("list_directory", {"path": D}), ("make_folder", {"path": f"{D}/made"}), ("write_text_file", {"path": f"{D}/new.txt", "content": "hello"}), ("read_text_file", {"path": f"{D}/new.txt"}), ("undo_file_action", {}), ("file_info", {"path": f["txt"]}),
        ("copy_path", {"source": f["txt"], "destination": f"{D}/made/c.txt"}), ("move_path", {"source": f"{D}/made/c.txt", "destination": f"{D}/made/d.txt"}), ("compare_files", {"first": f["txt"], "second": f["txt2"]}), ("find_duplicates", {"folder": D}),
        ("biggest_files", {"folder": D}), ("folder_sizes", {"path": D}), ("find_file", {"name": "note"}), ("search_files", {"query": "note", "root": D}), ("find_in_files", {"text": "Ivan", "root": D}), ("find_replace_in_files", {"folder": f"{D}/made", "find": "Ivan", "replace": "Petar"}),
        ("bulk_rename", {"folder": f"{D}/made", "find": "d", "replace": "e"}), ("sort_and_dedupe", {"path": f["list"]}), ("zip_path", {"path": f"{D}/made", "destination": f"{D}/made.zip"}), ("unzip_file", {"path": f"{D}/made.zip", "destination": f"{D}/un"}),
        ("backup_folder", {"folder": f"{D}/made", "destination": f"{D}/backup"}), ("organize_folder", {"folder": f"{D}/un"}), ("clean_downloads", {"folder": f"{D}/un", "days": 9999}), ("recent_work", {}), ("time_machine", {"action": "protect", "path": f["txt"]}), ("time_machine", {"action": "history", "path": f["txt"]}),
        ("delete_path", {"path": f["old"]}), ("encrypt_file", {"path": f["txt2"]}), ("decrypt_file", {"path": f["txt2"] + ".zip"}),
        # documents
        ("create_document", {"path": f"{D}/doc.docx", "content": "# Title\nHello", "title": "Check"}), ("convert_document", {"path": f"{D}/doc.docx", "output": f"{D}/doc2.pdf"}), ("convert_data", {"path": f["json"], "to": "xlsx", "output": f"{D}/data.xlsx"}), ("read_spreadsheet", {"path": f"{D}/data.xlsx"}),
        ("ask_document", {"path": f["txt"], "question": "When is the meeting?"}), ("ask_documents", {"question": "Who must send the budget?", "folder": D}), ("summarize_file", {"path": f["txt"]}), ("extract_action_items", {"path": f["txt"]}), ("translate_file", {"path": f["list"], "to_language": "Bulgarian"}),
        ("pdf_tool", {"action": "info", "path": f["pdf"]}), ("compress_pdf", {"path": f["pdf"]}), ("redact_pdf", {"path": f["pdf"], "words": "12345"}), ("reorder_pdf", {"path": f["pdf"], "order": "2,1"}), ("fill_pdf_form", {"path": f["form"], "values_json": '{"name": "Check"}'}), ("sign_pdf", {"path": f["pdf"], "signature_image": f["png"]}),
        ("ocr_pdf", {"path": f["pdf"], "max_pages": 1}), ("images_to_pdf", {"images": f["png"]}), ("scan_document", {"photo": f["jpg"]}), ("transcribe_file", {"path": f["mp4"], "save": False}),
        ("rewrite_text", {"text": "helo wrld", "style": "fix"}), ("translate_text", {"text": "Good morning", "to_language": "Bulgarian"}),
        # pictures and video
        ("edit_image", {"path": f["png"], "action": "resize", "width": 200}), ("compress_image", {"path": f["png"]}), ("strip_metadata", {"path": f["jpg"]}), ("watermark", {"path": f["png"], "text": "check"}), ("upscale_image", {"path": f["png"]}), ("remove_background", {"path": f["png"]}), ("make_qr", {"text": "https://example.com", "name": "nasko_check"}),
        ("read_qr", {"path": "$qr"}), ("plot_data", {"data": "a,1\nb,3"}), ("convert_media", {"path": f["mp4"], "to": "mp3"}), ("video_to_gif", {"path": f["mp4"], "seconds": 1}), ("screen_to_gif", {"seconds": 1}), ("save_screenshot", {}), ("add_subtitles", {"path": f["mp4"]}), ("screen_record", {"action": "stop"}),
        ("clip_that", {}), ("clip_that", {"seconds": 6}), ("game_mode", {"action": "off"}), ("read_aloud", {"stop": True}), ("focus_sounds", {"stop": True}),
        # code
        ("run_python", {"code": "print(6*7)"}), ("run_command", {"command": "echo hi"}), ("run_powershell", {"script": "Write-Output hi"}), ("run_sql", {"database": f["db"], "query": "select a from t"}), ("git_cmd", {"args": "status", "path": f["sub"]}), ("review_code", {"path": f["py"]}), ("watch_build", {"command": f'"{sys.executable}" -c "print(1)"', "folder": D}),
        ("make_tool", {"goal": "Return how many vowels a text has", "name": "check_vowels"}), ("my_tools", {}), ("my_tools", {"action": "remove", "name": "check_vowels"}), ("learned_tasks", {}), ("learn_task", {"action": "cancel"}),
        # this PC
        ("system_info", {}), ("network_status", {}), ("ip_info", {}), ("list_processes", {}), ("list_running_apps", {}), ("installed_apps", {"limit": 5}), ("list_windows", {}), ("active_window", {}), ("screen_info", {}), ("startup_apps", {}), ("system_cleanup", {"preview": True}), ("pc_doctor", {}),
        ("get_volume", {}), ("change_volume", {"delta": 0}), ("set_volume", {"level": "$volume"}), ("set_mute", {"muted": "$muted"}), ("app_volume", {}), ("media_control", {"action": "nothing"}), ("set_brightness", {"level": "$skip"}), ("keep_awake", {"off": True}), ("desktop_notify", {"title": "Nasko", "message": "Tool check"}),
        ("update_apps", {"action": "list"}), ("window_setup", {"action": "save", "name": "check"}), ("window_setup", {"action": "list"}), ("set_theme", {"name": "arc"}), ("gemini_usage", {}), ("self_repair", {}),
        # the web
        ("web_search", {"query": "Sofia Bulgaria"}), ("news_search", {"topic": "space"}), ("read_webpage", {"url": "https://example.com"}), ("summarize_webpage", {"url": "https://en.wikipedia.org/wiki/Sofia"}), ("summarize_youtube", {"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"}), ("wikipedia", {"topic": "Sofia"}), ("define_word", {"word": "robot"}), ("get_weather", {"city": "Sofia"}),
        ("convert_currency", {"amount": 10, "from_currency": "EUR", "to_currency": "USD"}), ("crypto_price", {}), ("stock_price", {"symbol": "AAPL"}), ("directions", {"destination": "Plovdiv", "start": "Sofia"}), ("nasa_picture", {"open_it": False}), ("shorten_url", {"url": "https://example.com/a"}), ("http_request", {"url": "https://httpbin.org/get"}),
        ("download_file", {"url": "https://www.w3.org/robots.txt", "destination": D}), ("internet_speed", {}), ("how_to", {"task": "take a screenshot on Windows 11"}), ("scam_check", {"what": "http://paypa1-login.xyz/free.exe"}), ("scam_check", {"what": f["py"]}),
        # thinking
        ("ask_ai", {"question": "Say OK"}), ("find_tools", {"query": "merge pdf"}), ("use_tool", {"name": "get_datetime"}), ("do_task", {"goal": "Use your unit tool: 3 miles in km. Answer with the number.", "wait": True}), ("do_task", {"goal": f"Направи кратка HTML презентация за Пловдив с три факта на български и я запази като {D}/plovdiv.html", "wait": True}), ("file_info", {"path": f"{D}/plovdiv.html"}), ("read_text_file", {"path": f"{D}/plovdiv.html", "max_chars": 200}), ("task_status", {}), ("cancel_task", {}),
        ("study", {"action": "make", "deck": "check", "source": "the planets", "count": 3}), ("study", {"action": "decks"}), ("goal", {"action": "add", "text": "read one book"}), ("goal", {"action": "list"}), ("weekly_recap", {}),
        ("learn_files", {"action": "status"}), ("search_by_meaning", {"query": "budget"}), ("discord_read", {"channel": "list"}), ("gmail_unread", {}), ("gmail_search", {"query": "in:inbox"}), ("gmail_read", {"message_id": "$skip"}), ("summarize_inbox", {"limit": 2}),
        # making things
        ("make_page", {"request": "Направи презентация за Пловдив със снимки на български", "sections": 5}), ("test_page", {}), ("my_projects", {}), ("find_photos", {"query": "Rila Monastery", "count": 2, "folder": f"{D}/photos"}),
        ("fix_page", {"path": f["page"], "problem": "Няма снимки"}), ("test_page", {"path": f["page"]}), ("build_app", {"goal": "A tiny counter with plus, minus and reset", "name": "check counter"}), ("run_and_fix", {"path": f["bad"]}),
        ("photo_edit", {"path": f["png"], "wish": "make it a bit brighter, crop it square and write Hello at the bottom"}), ("clip_edit", {"path": f["mp4"], "start": 0.5, "end": 2.5, "vertical": True, "text": "Здравей!"}), ("best_moments", {"path": f["mp4"]}),
        ("homework_help", {"question": "Solve 3x + 5 = 20", "look": "none"}), ("spending", {"action": "add", "amount": 4.5, "what": "check", "category": "food"}), ("spending", {}), ("habits", {"action": "add", "name": "check"}), ("habits", {"action": "done", "name": "check"}),
        ("birthdays", {"action": "add", "name": "Check", "day": "05-24"}), ("birthdays", {}), ("free_games", {}), ("game_boost", {"action": "look"}), ("backup_nasko", {}), ("update_nasko", {}),
        # videos, school, the PC
        ("make_video", {"request": "Направи кратко видео за Пловдив на български", "seconds": 20}), ("video_studio", {"action": "list"}), ("edit_video", {"change": "Change the music to epic and the captions to boxed"}), ("auto_montage", {"source": f"{D}/clips", "seconds": 10, "title": "Check"}), ("caption_video", {"path": f["mp4"]}),
        ("make_thumbnail", {"title": "Plovdiv secrets", "photo": f["png"]}), ("voice_over", {"text": "Здравей, аз съм Наско."}), ("make_music", {"mood": "chill", "seconds": 12}), ("change_part", {"path": "check counter", "selector": "body > :nth-of-type(1)", "wish": "make the background dark blue"}), ("export_project", {"to": "pptx", "path": "plovdiv"}), ("export_project", {"to": "pdf", "path": "plovdiv"}),
        ("school_planner", {"action": "add", "subject": "Maths", "what": "check", "due": tomorrow}), ("school_planner", {}), ("practice_test", {"source": "the water cycle", "count": 3}), ("practice_test", {"action": "grade", "answers": "1. evaporation 2. condensation 3. rain"}), ("mind_map", {"source": "photosynthesis"}),
        ("essay_coach", {"text": "My summer was very good. I went to the sea with my family and we swam every day. The weather was good and the food was good. One day we found a small boat and I was scared at first, but then I liked it very much."}), ("speaking_practice", {"action": "start"}), ("speaking_practice", {"action": "finish", "mistakes": "I goed -> I went"}),
        ("mod_checker", {"folder": f"{D}/mc"}), ("minecraft_pack", {"goal": "a recipe that makes a diamond from 9 coal blocks"}), ("roblox_script", {"goal": "a door that opens when a player touches it"}), ("game_coach", {"path": f["mp4"], "game": "a test picture"}),
        ("what_changed", {}), ("internet_doctor", {}), ("battery_helper", {}), ("photo_cleaner", {"folder": f"{D}/photos"}), ("price_tracker", {"action": "chart"}), ("moments", {"action": "add", "text": "check"}), ("moments", {}), ("skill_pack", {"action": "save", "name": "check"}), ("screen_diary", {}),
        # music, games, safety
        ("player_control", {"action": "status"}), ("playlist", {"action": "make", "name": "check", "songs": "Queen - Bohemian Rhapsody, ABBA - Dancing Queen"}), ("playlist", {"action": "show", "name": "check"}), ("playlist", {"action": "delete", "name": "check"}),
        ("learn_game", {"game": "Minecraft", "action": "learn"}), ("learn_game", {"game": "Minecraft", "action": "teach", "detail": "the check lives here"}), ("learn_game", {"action": "list"}), ("my_hotkeys", {}),
        ("safety_backup", {}), ("just_saw", {"question": "what was open?"}), ("cut_silence", {"path": f["pauses"]}), ("lesson_podcast", {"source": "why the sky is blue", "minutes": 2}), ("learn_from_me", {"do": "say check at the end", "when": "testing"}), ("learn_from_me", {"action": "list"}), ("learn_from_me", {"action": "forget", "do": "say check"}),
        ("test_my_work", {"project": "check counter"}), ("undo_everything", {"minutes": 1}),
    ]
    return C


# an "error" that is the right answer in this situation
FINE = {"clip_that": "", "scan_document": "", "read_qr": "", "learn_task": "not watching", "search_by_meaning": "haven't learned", "add_subtitles": "couldn't make subtitles", "my_rules": "", "best_moments": "too short", "caption_video": "nobody speaking", "price_tracker": "no prices", "just_saw": "nothing", "screen_diary": "nothing written", "battery_helper": "no battery", "skill_pack": "nothing of your own"}
SOFT = re.compile(r"couldn't|could not|can't (?!do)|failed|isn't installed|not installed|unavailable|didn't work|no module|traceback", re.I)


async def main(only: set[str]) -> None:
    from . import desktop, usage

    desktop.open_window = lambda *a, **k: None      # Nasko himself may be off, so his pop-up windows would stay empty
    from .tools import REGISTRY, is_available, run_tool

    root, real = config.DATA_DIR, config.ROOT / "data"
    if root.resolve() == real.resolve():
        raise SystemExit("Refusing to run on your real data.")
    work = Path.home() / "Nasko tool check"         # not in a temp or program folder: Nasko rightly refuses to tidy up in there
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    f, lines, seen, bad = scratch(work), [], set(), 0

    async def yes(*_):
        return True

    out = real / ("toolcheck_some.txt" if only else "toolcheck.txt")

    def log(s: str) -> None:
        lines.append(s)
        out.write_text("\n".join(lines), encoding="utf-8")
        with contextlib.suppress(OSError):
            print(s, flush=True)

    from . import __version__

    from . import projects
    from .tools import maker_tools, studio_tools

    from .tools import care_tools, school_tools, video_tools
    from .video import store

    projects.BASE, store.BASE = work / "projects", work / "videos"
    maker_tools.open_file = studio_tools.open_file = care_tools.open_file = school_tools.open_file = video_tools.open_file = lambda *a, **k: None
    clip = None
    with contextlib.suppress(Exception):    # give the clipboard back afterwards
        import pyperclip

        clip = pyperclip.paste()
    log(f"Nasko {__version__}: checking {len(REGISTRY)} tools. {time.strftime('%d.%m.%Y %H:%M')}")
    var: dict[str, object] = {}
    before = _own_files()
    made: set[str] = set()
    if config.IS_WINDOWS:
        with contextlib.suppress(Exception):
            from .tools.system_tools import _win_volume

            var["$muted"] = bool(_win_volume().GetMute())
    for name, args in cases(f):
        if only and name not in only:
            continue
        seen.add(name)
        if name in WHY:
            continue
        if name not in REGISTRY or not is_available(REGISTRY[name]):
            log(f"SKIP  {name}: needs an account you haven't set up")
            continue
        if name == "clip_that" and args:
            await asyncio.sleep(9)
        args = {k: var.get(v, v) if isinstance(v, str) else v for k, v in args.items()}
        if any(isinstance(v, str) and v.startswith("$") for v in args.values()):
            log(f"SKIP  {name}: nothing to try it on")
            continue
        t = time.time()
        res = await run_tool(name, args, yes)
        if name in MAKES:
            made.add(" ".join(str(v) for v in res.values()))
        took, text = time.time() - t, json.dumps(res, ensure_ascii=False, default=str)
        ok = "error" not in res or (name in FINE and FINE[name] in str(res["error"]))
        soft = ok and (res.get("verified") is False or isinstance(res.get("result"), str) and SOFT.search(res["result"])) and name not in FINE
        if name == "calendar_agenda" and ok:
            m = re.search(r'"id": "([^"]+)"', text)
            var["$event"] = m[1] if m else "$event"
        if name == "get_volume" and ok:
            m = re.search(r"(\d+)%", text)
            var["$volume"] = int(m[1]) if m else "$volume"
        if name == "make_qr" and ok:
            m = re.search(r"[A-Za-z]:[\\/][^\"]+?\.png|/[^\"]+?\.png", text.replace("\\\\", "\\"))
            var["$qr"] = m[0] if m else "$qr"
        bad += not ok or bool(soft)
        log(f"{'LOOK' if soft else 'OK' if ok else 'FAIL':<5} {name}: {text[:230]}  ({took:.1f}s)")
    for name in sorted(set(REGISTRY) - seen):
        if not only:
            log(f"SKIP  {name}: {WHY.get(name, 'NOT COVERED')}")
    from .tools.gaming_tools import replay_stop

    replay_stop()
    n = {k: sum(x.startswith(k) for x in lines) for k in ("OK", "LOOK", "FAIL", "SKIP")}
    log(f"\n{n['OK']} worked, {n['FAIL']} failed, {n['LOOK']} to look at, {n['SKIP']} skipped. Gemini requests: {sum(m['calls'] for m in usage.today().values())}")
    if clip:
        with contextlib.suppress(Exception):
            pyperclip.copy(clip)
    shutil.rmtree(work, ignore_errors=True)
    tidy(before, made)


# Only these tools save something in the user's folders, and only in these places. Nothing else is ever touched when tidying up.
MAKES = {"save_screenshot", "screen_to_gif", "make_qr", "plot_data", "clip_that", "backup_nasko", "make_thumbnail", "voice_over", "make_music", "minecraft_pack", "roblox_script", "skill_pack", "price_tracker", "nasa_picture", "cut_silence", "lesson_podcast"}


def _own_files() -> set[Path]:
    """Files in the folders where Nasko saves things."""
    from .tools.file_tools import _resolve

    out: set[Path] = set()
    for d in (_resolve("pictures") / "Nasko", _resolve("pictures") / "NaskoScreenshots", _resolve("videos") / "Nasko", Path.home() / "Music" / "Nasko", _resolve("documents") / "Nasko Backups", _resolve("documents") / "Nasko Projects" / "Roblox"):
        out.update(p for p in d.rglob("*") if p.is_file()) if d.is_dir() else None
    out.update(p for p in (_resolve("documents") / "Nasko Projects").glob("*-datapack.zip"))
    out.update(p for p in _resolve("documents").glob("check.nasko"))
    return out


def tidy(before: set[Path], made: set[str]) -> list[Path]:
    """Move what the check itself saved to the recycle bin: files that are new, in Nasko's own folders, AND named in the answer of a tool that saves files."""
    from . import undo

    gone = []
    text = " ".join(made).replace("\\\\", "\\")
    for p in _own_files() - before:
        if p.name in text or p.parent.name in text and p.parent.parent.name == "Roblox":
            with contextlib.suppress(OSError):
                undo._trash(p)
                gone.append(p)
    return gone


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if config.IS_WINDOWS:                   # a click into the black window would otherwise freeze the check
        with contextlib.suppress(Exception):
            import ctypes

            k = ctypes.windll.kernel32  # type: ignore[attr-defined]
            k.SetConsoleMode(k.GetStdHandle(-10), 0x0080)
    if os.getenv("NASKO_DATA_DIR"):
        asyncio.run(main(set(sys.argv[1:])))
    else:                               # start again with an empty data folder, set before any of Nasko's code is loaded
        empty = Path(tempfile.mkdtemp(prefix="nasko_check_"))
        token = config.ROOT / "data" / "google_token.json"
        if token.exists():
            shutil.copy(token, empty)
        try:
            code = subprocess.run([sys.executable, "-m", "nasko.toolcheck", *sys.argv[1:]], cwd=str(config.ROOT), env={**os.environ, "NASKO_DATA_DIR": str(empty)}).returncode
        finally:
            shutil.rmtree(empty, ignore_errors=True)
        sys.exit(code)
