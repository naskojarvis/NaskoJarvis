"""The gaming buddy: a small stats overlay, "clip that", live captions, and a Minecraft helper."""
from __future__ import annotations

import atexit
import json
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import psutil

from .. import config, llm, proactive
from ..events import bus
from ..sound import Loopback, wav_bytes
from ..store import JsonList
from .common import ffmpeg, quiet, run_ffmpeg, save_dir, stamp
from .registry import tool

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ------------------------------------------------------------------ graphics card load


class Gpu:
    """Load of the 3D engine through Windows' own counters, so it works with any graphics card. None where that isn't possible."""

    def __init__(self) -> None:
        self.query = None
        if not config.IS_WINDOWS:
            return
        import ctypes

        try:
            self.pdh, q, c = ctypes.windll.pdh, ctypes.c_void_p(), ctypes.c_void_p()  # type: ignore[attr-defined]
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(q)) or self.pdh.PdhAddEnglishCounterW(q, r"\GPU Engine(*engtype_3D)\Utilization Percentage", None, ctypes.byref(c)):
                return
            self.pdh.PdhCollectQueryData(q)
            self.query, self.counter = q, c
        except Exception:
            self.query = None

    def load(self) -> int | None:
        if self.query is None:
            return None
        import ctypes
        from ctypes import wintypes

        class Value(ctypes.Structure):
            _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_double)]

        class Item(ctypes.Structure):
            _fields_ = [("name", ctypes.c_wchar_p), ("v", Value)]

        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        self.pdh.PdhCollectQueryData(self.query)
        self.pdh.PdhGetFormattedCounterArrayW(self.counter, 0x200, ctypes.byref(size), ctypes.byref(count), None)
        if not size.value:
            return None
        buf = (ctypes.c_byte * size.value)()
        if self.pdh.PdhGetFormattedCounterArrayW(self.counter, 0x200, ctypes.byref(size), ctypes.byref(count), ctypes.byref(buf)):
            return None
        items = ctypes.cast(buf, ctypes.POINTER(Item))
        return min(100, round(sum(items[i].v.value for i in range(count.value) if items[i].v.status in (0, 1))))


def _nvidia_temp() -> int | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        return int(quiet([exe, "--query-gpu=temperature.gpu", "--format=csv,noheader"], 5).stdout.split()[0])
    except Exception:
        return None


def _ping() -> int | None:
    try:
        t = time.perf_counter()
        socket.create_connection(("1.1.1.1", 443), 1.5).close()
        return round((time.perf_counter() - t) * 1000)
    except OSError:
        return None


_overlay: dict = {"stop": None}


def stats_line(gpu: Gpu, temp: int | None, ping: int | None) -> str:
    g = gpu.load()
    bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    bits = [f"CPU {psutil.cpu_percent(None):.0f}%", f"GPU {g}%" + (f" {temp}°C" if temp else "") if g is not None else "", f"RAM {psutil.virtual_memory().percent:.0f}%",
            f"{ping} ms" if ping else "", f"BAT {bat.percent:.0f}%" if bat and not bat.power_plugged else "", time.strftime("%H:%M")]
    return "  ".join(b for b in bits if b)


def _overlay_loop(stop: threading.Event) -> None:
    gpu, temp, ping, n = Gpu(), None, None, 0
    psutil.cpu_percent(None)
    while not stop.wait(2):
        if n % 5 == 0:
            temp, ping = _nvidia_temp(), _ping()
        n += 1
        bus.emit("overlay", text=stats_line(gpu, temp, ping))


def overlay(on: bool) -> None:
    if _overlay["stop"]:
        _overlay["stop"].set()
        _overlay["stop"] = None
    if on:
        _overlay["stop"] = threading.Event()
        threading.Thread(target=_overlay_loop, args=(_overlay["stop"],), daemon=True).start()


# ------------------------------------------------------------------ "clip that": the last seconds of the screen
KEEP_SECONDS = 90
_replay: dict = {"proc": None, "dir": None, "sound": None, "encoder": ""}


def _encoders() -> list[list[str]]:
    """Graphics card encoders first: they hardly cost any game speed."""
    out = []
    listed = quiet([ffmpeg(), "-hide_banner", "-encoders"]).stdout
    for name, extra in (("h264_nvenc", ["-preset", "p1", "-cq", "28"]), ("h264_amf", ["-quality", "speed"]), ("h264_qsv", ["-preset", "veryfast"])):
        if name in listed:
            out.append(["-c:v", name, *extra])
    return out + [["-c:v", "libx264", "-preset", "ultrafast", "-crf", "27"]]


def _grabbers(fps: int) -> list[list[str]]:
    if config.IS_WINDOWS:
        return [["-f", "lavfi", "-i", f"ddagrab=framerate={fps},hwdownload,format=bgra"], ["-f", "gdigrab", "-framerate", str(fps), "-i", "desktop"]]
    import os

    return [["-f", "x11grab", "-framerate", str(fps), "-i", os.environ.get("DISPLAY", ":0")]]


def replay_on() -> bool:
    return bool(_replay["proc"] and _replay["proc"].poll() is None)


def replay_start(fps: int = 30) -> str:
    if replay_on():
        return "I'm already keeping the last seconds."
    replay_stop()
    folder = Path(tempfile.mkdtemp(prefix="nasko_replay_"))
    even = ["-vf", "crop=trunc(iw/2)*2:trunc(ih/2)*2", "-pix_fmt", "yuv420p"]
    why = ""
    for grab in _grabbers(fps):
        for enc in _encoders():
            test = quiet([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *grab, *even, *enc, "-t", "0.4", "-f", "null", "-"], 20)
            if test.returncode:
                why = (test.stderr.strip().splitlines() or ["unknown error"])[-1][:160]
                continue
            cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *grab, *even, *enc, "-force_key_frames", "expr:gte(t,n_forced*2)", "-g", str(fps * 2), "-t", str(6 * 3600),
                   "-f", "segment", "-segment_time", "2", "-segment_wrap", str(KEEP_SECONDS // 2 + 3), "-segment_format", "mpegts", str(folder / "%03d.ts")]
            _replay.update(proc=subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW), dir=folder,
                           encoder=enc[1], sound=Loopback(48000, 2, KEEP_SECONDS + 10))
            return "ready"
    shutil.rmtree(folder, ignore_errors=True)
    raise RuntimeError(f"I can't record this screen: {why}")


def replay_stop() -> None:
    proc, folder, sound = _replay["proc"], _replay["dir"], _replay["sound"]
    _replay.update(proc=None, dir=None, sound=None)
    if sound:
        sound.stop()
    if proc and proc.poll() is None:
        try:
            proc.stdin.write(b"q")
            proc.stdin.flush()
            proc.wait(4)
        except Exception:
            proc.kill()
            proc.wait(4)
    if folder:
        shutil.rmtree(folder, ignore_errors=True)


atexit.register(replay_stop)


@tool(confirm=lambda a: None if replay_on() else "Start keeping the last 90 seconds of your screen and sound, so you can say 'clip that'?\nIt stays in a temporary folder on this PC and is overwritten all the time.",
      category="gaming", timeout=120)
def clip_that(seconds: int = 30) -> str:
    """Save what just happened on screen as a video with sound ('clip that!'). The first time it only starts keeping the last seconds.

    Args:
        seconds: How far back, up to 90.
    """
    if not replay_on():
        replay_start()
        return "From now on I keep the last 90 seconds. Say 'clip that' when something good happens. I couldn't have caught what happened before."
    folder: Path = _replay["dir"]
    seconds = max(4, min(KEEP_SECONDS, seconds))
    parts = sorted((p for p in folder.glob("*.ts") if p.stat().st_size), key=lambda p: p.stat().st_mtime)[:-1]      # the newest is still being written
    parts = parts[-(-(-seconds // 2)):]
    if not parts:
        return "I only just started. Try again in a few seconds."
    end = parts[-1].stat().st_mtime
    work = Path(tempfile.mkdtemp(prefix="nasko_clip_"))
    try:
        for i, p in enumerate(parts):
            shutil.copy2(p, work / f"{i:03d}.ts")
        (work / "list.txt").write_text("".join(f"file '{i:03d}.ts'\n" for i in range(len(parts))))
        video = run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(work / "list.txt"), "-c", "copy"], work / "v.mp4")
        dest = save_dir("Videos") / f"clip_{stamp()}.mp4"
        sound = _replay["sound"]
        track = sound.between(end - 2 * len(parts), end) if sound and not sound.error else None
        if track is not None and track.any():
            (work / "a.wav").write_bytes(wav_bytes(track, 48000))
            run_ffmpeg(["-i", str(video), "-i", str(work / "a.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest"], dest)
        else:
            shutil.copy2(video, dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return f"Clipped the last {2 * len(parts)} seconds{'' if track is not None and track.any() else ' (no sound was playing)'}: {dest}"


@tool(confirm=lambda a: ("Turn on game mode?\nA small stats line on screen, and I keep the last 90 seconds of screen and sound in a temporary folder so you can say 'clip that'."
                         if a.get("action", "on") in ("on", "clips_on") and not replay_on() else None), category="gaming", timeout=90)
def game_mode(action: str = "on") -> str:
    """The gaming buddy: a stats overlay (processor, graphics, memory, ping, battery) plus 'clip that'. Works over windowed and borderless games.

    Args:
        action: on, off, overlay_on, overlay_off, clips_on, clips_off or status.
    """
    a = action.lower().strip()
    if a in ("on", "overlay_on"):
        overlay(True)
    if a in ("off", "overlay_off"):
        overlay(False)
    if a in ("off", "clips_off"):
        replay_stop()
    if a in ("on", "clips_on"):
        replay_start()
    return f"Overlay {'on' if _overlay['stop'] else 'off'}. Clips {'on' if replay_on() else 'off'}." + (" Games in exclusive full screen hide the overlay; use borderless." if a == "on" else "")


# ------------------------------------------------------------------ live captions
_captions: dict = {"stop": None}


def _caption_loop(stop: threading.Event, language: str, until: float) -> None:
    import numpy as np
    from google.genai import types

    ear, size, last, fails = Loopback(16000, 1, 20), 5.0, "", 0
    gemini, start = llm.client(), time.time()
    try:
        while not stop.wait(max(0.05, start + size + 0.3 - time.time())) and time.time() < until:
            if ear.error:
                proactive.say(f"I can't hear the PC's sound: {ear.error[:120]}")
                break
            clip, start = ear.between(start, start + size), max(start + size, time.time() - 6)       # never falls far behind
            if float(np.sqrt(np.mean(clip.astype(np.float32) ** 2))) < 90:
                continue                             # silence costs nothing
            try:
                res = llm.generate(gemini, model=config.FAST_MODEL, contents=[
                    types.Part.from_bytes(data=wav_bytes(clip, 16000), mime_type="audio/wav"),
                    f"Write down the speech in this sound{', translated into ' + language if language else ''}. Only the words, one or two lines. If nobody speaks, answer with a single dash. "
                    f"It continues from: {last[-120:]!r} (don't repeat that)."])
                text, fails = (res.text or "").strip(), 0
            except Exception as exc:
                fails += 1
                if fails > 3:
                    proactive.say(f"Captions stopped: {str(exc)[:140]}")
                    break
                continue
            if text and text.strip("-– .") and not stop.is_set():
                last = text
                bus.emit("caption", text=text[:260], seconds=8)
    finally:
        ear.stop()
        if _captions["stop"] is stop:
            _captions["stop"] = None


@tool(confirm=lambda a: (f"Show live captions for the next {max(1, min(180, int(a.get('minutes') or 60)))} minutes?\nWhatever this PC plays (videos, calls) is sent to Google Gemini in 5-second pieces. "
                         "It uses about 12 requests a minute while someone is talking." if a.get("action", "start") == "start" else None), category="media")
def live_captions(action: str = "start", language: str = "", minutes: int = 60) -> str:
    """Live subtitles at the bottom of the screen for anything the PC plays: videos, streams, calls. Can translate.

    Args:
        action: start or stop.
        language: Translate into this language, or empty for the spoken one.
        minutes: Stops by itself after this long.
    """
    if _captions["stop"]:
        _captions["stop"].set()
        _captions["stop"] = None
        if action == "stop":
            return "Captions are off."
    elif action == "stop":
        return "Captions weren't on."
    from ..buddy_hub import hub

    if not hub.connected():
        return "The captions are drawn by little Nasko, and he isn't on the desktop. Use desktop_buddy with 'show' first."
    stop = threading.Event()
    _captions["stop"] = stop
    threading.Thread(target=_caption_loop, args=(stop, language, time.time() + max(1, min(180, minutes)) * 60), daemon=True).start()
    return "Captions are on. They run about 7 seconds behind."


# ------------------------------------------------------------------ Minecraft
SPOTS = JsonList("minecraft.json", keep=300)


def _read_f3() -> dict:
    from .vision_tools import _ask_model, _grab

    raw = _ask_model(_grab()[0], "This may be Minecraft with the F3 debug screen. Read the player's position (the 'Block:' line, or 'XYZ:') and dimension. JSON only: "
                                 '{"x": int, "y": int, "z": int, "dimension": "overworld|nether|end"} or {} if it is not visible.', as_json=True)
    try:
        d = json.loads(raw)
        return {"x": int(d["x"]), "y": int(d["y"]), "z": int(d["z"]), "dimension": str(d.get("dimension", "overworld")).split(":")[-1].replace("the_", "")}
    except (ValueError, KeyError, TypeError):
        return {}


@tool(category="gaming", timeout=60)
def minecraft(action: str, name: str = "", x: int = 0, y: int = 64, z: int = 0, question: str = "") -> dict:
    """Minecraft helper: remember places, portal math, recipes and tips.

    Args:
        action: save (a place; without coordinates it reads them from the F3 screen), places, forget, portal (convert coordinates between overworld and nether) or ask.
        name: save/forget: the place's name. portal: 'to nether' or 'to overworld'.
        x: Coordinate.
        y: Coordinate.
        z: Coordinate.
        question: ask: about crafting, brewing, enchanting, mobs, redstone...
    """
    a = action.lower().strip()
    if a == "save":
        spot = {"x": x, "y": y, "z": z, "dimension": "overworld"} if (x or z) else _read_f3()
        if not spot:
            return {"error": "I can't read your position. Press F3 in the game and ask again, or tell me the coordinates."}
        SPOTS.add({"name": name or "a place", **spot, "ts": time.time()})
        return {"result": f"Saved {name or 'this place'} at {spot['x']}, {spot['y']}, {spot['z']} ({spot['dimension']})."}
    if a == "places":
        return {"places": [f"{s['name']}: {s['x']}, {s['y']}, {s['z']} ({s['dimension']})" for s in SPOTS.all() if name.lower() in s["name"].lower()]}
    if a == "forget":
        hits = [s for s in SPOTS.all() if name and name.lower() in s["name"].lower()]
        if len(hits) != 1:
            return {"error": "Which one? " + ", ".join(s["name"] for s in hits)} if hits else {"error": "No place with that name."}
        SPOTS.remove(hits[0]["id"])
        return {"result": f"Forgot {hits[0]['name']}."}
    if a == "portal":
        if "over" in name.lower():
            return {"result": f"Overworld: {x * 8}, {z * 8}"}
        return {"result": f"Nether: {x // 8}, {z // 8}"}
    if a == "ask":
        return {"answer": llm.ask(f"Minecraft question (current Java Edition unless they say otherwise): {question or name}\nAnswer in 1-3 short spoken sentences. For a recipe give the exact items and layout. "
                                  "Say so if it differs between versions or you aren't sure.")}
    return {"error": "I can save, places, forget, portal or ask."}
