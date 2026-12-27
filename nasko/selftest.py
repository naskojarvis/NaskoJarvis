"""python -m nasko.selftest : checks this PC and writes data/selftest.txt. Changes nothing, prints no keys or private data."""
from __future__ import annotations

import asyncio
import importlib
import platform
import time
import traceback

from . import __version__, config, guard, llm, proactive

LINES: list[str] = []


def check(name: str, fn) -> None:
    t = time.time()
    try:
        out = fn()
        LINES.append(f"OK    {name}: {str(out)[:160]}  ({time.time() - t:.1f}s)")
    except Exception as exc:
        LINES.append(f"FAIL  {name}: {type(exc).__name__}: {str(exc)[:300]}\n      " + traceback.format_exc().strip().splitlines()[-3].strip())
    print(LINES[-1])


def live() -> str:
    """One tiny voice session with the real settings: does Gemini accept the tools and answer with sound?"""
    from google import genai
    from google.genai import types

    from .live import LiveBridge
    from .safety import Confirmer

    async def go() -> str:
        async def nothing(_):
            pass

        bridge = LiveBridge(nothing, nothing, Confirmer(nothing))
        client, sound, said, called = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(api_version="v1beta")), 0, "", []
        async with bridge.open(client) as s:
            await s.send_realtime_input(text="Which of your tools would you look up to find duplicate files? Call find_tools for it now.")
            async for m in s.receive():
                sound += len(m.data or b"")
                if m.server_content and m.server_content.output_transcription:
                    said += m.server_content.output_transcription.text or ""
                if m.tool_call:
                    called += [f.name for f in m.tool_call.function_calls]
                    break
        return f"{bridge.model}: sound {sound} bytes, tools called: {called}, said: {said[:60]!r}"

    return asyncio.run(asyncio.wait_for(go(), 40))


def text_brain() -> str:
    from .agent import run_agent

    return asyncio.run(asyncio.wait_for(run_agent("Convert 10 pounds to kg with your unit tool and answer with only the number."), 60))


def sees() -> str:
    """Does the voice session understand a picture of the screen? Uses a made-up picture, not yours."""
    import io

    from google import genai
    from google.genai import types
    from PIL import Image, ImageDraw

    from .live import LiveBridge
    from .safety import Confirmer

    img = Image.new("RGB", (640, 360), "white")
    ImageDraw.Draw(img).ellipse((220, 80, 420, 280), fill="red")
    buf = io.BytesIO()
    img.save(buf, format="JPEG")

    async def go() -> str:
        async def nothing(_):
            pass

        bridge, said = LiveBridge(nothing, nothing, Confirmer(nothing)), ""
        client = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(api_version="v1beta"))
        async with bridge.open(client) as s:
            bridge._session = s
            for _ in range(3):
                await bridge.send_frame(buf.getvalue())
                await asyncio.sleep(1)
            await s.send_realtime_input(text="Without tools: which shape and colour is in the video frames I'm sending you? Two words.")
            async for m in s.receive():
                if m.server_content and m.server_content.output_transcription:
                    said += m.server_content.output_transcription.text or ""
                if m.tool_call:
                    said += " [tool call]"
                    break
        return f"{bridge.model} said {said.strip()[:80]!r}"

    return asyncio.run(asyncio.wait_for(go(), 40))


def meaning() -> str:
    import io

    from PIL import Image

    from .tools import meaning_tools as m

    docs = m._embed([("trip.txt", "The class goes to the mountains by bus on Friday."), ("bill.txt", "Invoice for two office chairs, 120 euro.")])
    q, buf = m._embed(["that document about the school trip"], query=True)[0], io.BytesIO()
    Image.new("RGB", (64, 64), "red").save(buf, format="JPEG")
    photo = m._embed([buf.getvalue()])[0] if "embedding-2" in config.EMBED_MODEL else None
    trip, bill = float(docs[0] @ q), float(docs[1] @ q)
    assert trip > bill, f"wrong order: {trip:.2f} {bill:.2f}"
    return f"trip {trip:.2f} > bill {bill:.2f}, photo {'ok' if photo is not None else 'off'}"


def recorder() -> str:
    """Which way of recording the screen works here. Nothing is saved."""
    from .tools import gaming_tools as g
    from .tools.common import ffmpeg, quiet

    ways = []
    for grab in g._grabbers(30):
        for enc in g._encoders():
            r = quiet([ffmpeg(), "-hide_banner", "-loglevel", "error", *grab, "-vf", "crop=trunc(iw/2)*2:trunc(ih/2)*2", "-pix_fmt", "yuv420p", *enc, "-t", "0.4", "-f", "null", "-"], 20)
            ways.append(("+" if not r.returncode else "-") + ("ddagrab" if "lavfi" in grab else grab[1]) + "/" + enc[1])
    assert any(w[0] == "+" for w in ways), " ".join(ways)
    return " ".join(ways)


def own_tool() -> str:
    import tempfile
    from pathlib import Path

    from .tools import forge_tools as f

    code = 'def add_up(a: int, b: int) -> str:\n    """Add."""\n    import os\n    return f"{a + b} {sum(\'GEMINI\' in k for k in os.environ)}"\n'
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.py"
        p.write_text(code)
        assert (out := f.run_file(p, "add_up", {"a": 2, "b": 3})) == "5 0", out
    return "runs in its own process, without keys"


def speakers() -> str:
    from .sound import Loopback

    ear = Loopback(16000, 1, 5)
    time.sleep(1.5)
    ear.stop()
    assert not ear.error, ear.error
    return f"{len(ear.parts)} pieces heard"


def music(kind: str) -> str:
    from . import player as pl

    if kind == "songs":
        a, b = pl.youtube("Queen Bohemian Rhapsody"), pl.youtube("ФСБ Високо")
        assert a and b, "nothing found"
        return f"{a[0]['title']} ({a[0]['seconds']}s, {len(a)} finds), {b[0]['title']} ({len(b)} finds)"
    got = pl.radio(country="BG", n=5) if kind == "radio" else pl.podcast("science", 2)
    assert got, "nothing found"
    return f"{len(got)} finds, first: {got[0]['title'][:60]}"


def second_brain() -> str:
    """The model that takes over when the best one is over its limit."""
    from google.genai import types

    name = config.TEXT_FALLBACKS[0]
    gemini = llm.client()                   # kept in a variable, or Python closes it too early
    res = gemini.models.generate_content(model=name, contents="What is 17*23? Only the number.", config=llm.tuned(types.GenerateContentConfig(), name, "low"))
    assert "391" in (res.text or ""), res.text
    return "391"


def simple_voice() -> str:
    """A spoken question goes in as sound, the answer comes back as sound."""
    import asyncio

    import numpy as np
    from google.genai import types

    from . import backup_voice as bv
    from .video import voice

    asked, _ = voice.speak("What is the capital of Bulgaria?", "Kore")
    small = np.interp(np.arange(0, len(asked), voice.RATE / bv.RATE), np.arange(len(asked)), asked).astype("<i2").tobytes() + bytes(bv.RATE * 4)

    async def go() -> str:
        s, began, sound, heard, said = bv.BackupSession(types.LiveConnectConfig(system_instruction="You are Nasko, a helpful voice assistant."), config.VOICE), time.time(), 0, "", ""
        for i in range(0, len(small), 3200):
            await s.send_realtime_input(audio=types.Blob(data=small[i:i + 3200], mime_type="audio/pcm;rate=16000"))
        while True:
            async for m in s.receive():
                sound += len(m.data or b"")
                c = m.server_content
                heard += c.input_transcription.text if c and c.input_transcription else ""
                said += c.output_transcription.text if c and c.output_transcription else ""
                if c and c.turn_complete:
                    assert "sofia" in said.lower() or "софия" in said.lower(), f"heard {heard!r}, said {said!r}"
                    return f"heard {heard!r}, said {said!r}, sound {sound} bytes, {time.time() - began:.1f}s"

    return asyncio.run(asyncio.wait_for(go(), 90))


def game_keys() -> str:
    """Keys sent the way games need them, into a small window of our own."""
    import tkinter as tk

    from . import gameinput as gi

    got: list[str] = []
    root = tk.Tk()
    root.title("NaskoKeyTest")
    root.attributes("-topmost", True)
    root.geometry("240x60+40+40")
    root.bind("<KeyPress>", lambda e: got.append(e.keysym.lower()))
    root.update()
    root.focus_force()
    end = time.time() + 2
    while time.time() < end and guard.active_window()["title"] != "NaskoKeyTest":
        root.update()
        time.sleep(0.05)
    try:
        if guard.active_window()["title"] != "NaskoKeyTest":
            return "not tried: another program kept the keyboard"
        with gi.Hands() as hands:
            for k in ("right", "f8"):
                gi.key(k, True)
                time.sleep(0.05)
                gi.key(k, False)
            for _ in range(10):
                root.update()
                time.sleep(0.03)
            own = hands.last
    finally:
        root.destroy()
    assert "right" in got and "f8" in got, f"arrived: {got}"
    return "arrive" + ("" if not own else ", but my own keys were taken for the user's")


def main() -> None:
    from .tools import REGISTRY, core_declarations, gaming_tools, teach_tools, tuneup_tools as tu
    from .tools.common import ffmpeg, quiet

    LINES.append(f"Nasko {__version__}, Python {platform.python_version()}, {platform.platform()}")
    LINES.append(f"tools {len(REGISTRY)}, given to the model directly {len(core_declarations())}")
    for lib in ("tkinter", "PIL.ImageTk", "websockets", "pymupdf", "imageio_ffmpeg", "pyzipper", "zxingcpp", "matplotlib", "soundcard", "comtypes", "pygetwindow", "playwright"):
        check("library " + lib, lambda: getattr(importlib.import_module(lib), "__version__", "yes"))
    check("ffmpeg", lambda: quiet([ffmpeg(), "-version"]).stdout.splitlines()[0])
    check("active window", lambda: "found" if guard.active_window()["app"] else "nothing")
    check("full screen check", guard.fullscreen_app)
    check("idle seconds", proactive.idle_seconds)
    if config.IS_WINDOWS:
        check("startup apps", lambda: f"{len(tu.startup_apps()['startup'])} found")
        check("audio outputs", lambda: f"{len(REGISTRY['set_audio_device'].func().split(','))} found")
        check("volume", lambda: REGISTRY["get_volume"].func())
        check("windows he can climb", lambda: f"{len(guard.visible_windows())} found")
        check("graphics load", lambda: gaming_tools.stats_line(gaming_tools.Gpu(), None, None))
        check("password box check", teach_tools.in_password_box)
    check("PC sound", speakers)
    check("screen clips", recorder)
    check("own tools", own_tool)
    check("temp files", lambda: tu.system_cleanup(True))
    check("keep awake", lambda: (tu.keep_awake(1), tu.keep_awake(off=True))[1])
    for kind in ("songs", "radio", "podcast"):
        check("music " + kind, lambda: music(kind))
    if config.IS_WINDOWS:
        check("keys for games", game_keys)
    if config.GEMINI_API_KEY:
        check("next best brain " + config.TEXT_FALLBACKS[0], second_brain)
        check("simple voice", simple_voice)
        check("text brain " + config.TEXT_MODEL, text_brain)
        check("voice", live)
        check("live screen pictures", sees)
        check("meaning " + config.EMBED_MODEL, meaning)
    else:
        LINES.append("SKIP  Gemini: no key in .env")
    (config.DATA_DIR / "selftest.txt").write_text("\n".join(LINES), encoding="utf-8")


if __name__ == "__main__":
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
