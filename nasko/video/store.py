"""Video projects: one folder each in Documents/Nasko Videos, with the scenes, photos, voice, older states and the finished video."""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path

from ..events import bus
from ..projects import slug
from . import music, render, voice

BASE: Path | None = None            # the tool check works in a scratch folder
_LOCKS: dict[str, threading.RLock] = {}
JOBS: dict[str, dict] = {}          # slug -> {kind, percent, stop, error}
DEFAULTS = {"title": "Video", "format": "vertical", "voice": "Charon", "voice_style": "", "voice_on": True, "music": "chill", "music_volume": .35, "music_seed": 1, "song": "", "song_start": 0, "captions": "bold", "caption_place": "bottom",
            "look": "none", "cut": "fade", "accent": "#ffd640", "scenes": []}


def base() -> Path:
    from ..tools.file_tools import _resolve

    d = BASE or _resolve("documents") / "Nasko Videos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def lock(name: str) -> threading.RLock:
    return _LOCKS.setdefault(name, threading.RLock())


def folder(name: str) -> Path:
    d = base() / name
    if not re.fullmatch(r"[a-z0-9-]{1,60}", name) or not (d / "video.json").is_file():
        raise LookupError("I don't have that video.")
    return d


def _num(v, low: float, high: float, default: float) -> float:
    try:
        v = float(v)
        return round(max(low, min(high, v)), 3) if v == v else default
    except (TypeError, ValueError):
        return default


def _pick(v, allowed, default):
    return v if v in allowed else default


def _name(v) -> str:
    """Only files inside the project's own media folder."""
    v = str(v or "")
    return v if re.fullmatch(r"media/[\w.\- ]{1,120}", v) and ".." not in v else ""


def normal(p: dict) -> dict:
    """Every value checked and inside its limits, whoever sent it: the studio, Gemini or an old file."""
    out = {**DEFAULTS, **{k: p[k] for k in DEFAULTS if k in p}}
    out["title"] = " ".join(str(out["title"]).split())[:90] or "Video"
    out["format"] = _pick(out["format"], render.SIZES, "vertical")
    out["voice"] = _pick(out["voice"], voice.VOICES, "Charon")
    out["voice_style"] = " ".join(str(out["voice_style"] or "").split())[:120]
    out["voice_on"] = bool(out["voice_on"])
    out["music"] = _pick(out["music"], [*music.MOODS, "none"], "chill")
    out["music_volume"], out["music_seed"], out["song_start"] = _num(out["music_volume"], 0, 1, .35), int(_num(out["music_seed"], 0, 9999, 1)), _num(out["song_start"], 0, 3600, 0)
    out["song"] = _name(out["song"])
    out["captions"], out["look"], out["cut"] = _pick(out["captions"], render.STYLES, "bold"), _pick(out["look"], render.LOOKS, "none"), _pick(out["cut"], render.CUTS, "fade")
    out["caption_place"] = _pick(out["caption_place"], ("top", "middle", "bottom"), "bottom")
    out["accent"] = out["accent"] if re.fullmatch(r"#[0-9a-fA-F]{6}", str(out["accent"])) else "#ffd640"
    scenes, seen = [], set()
    for s in [x for x in p.get("scenes") or [] if isinstance(x, dict)][:60]:
        kind = _pick(s.get("kind"), ("photo", "clip", "title"), "photo")
        file = _name(s.get("file"))
        sid = str(s.get("id") or "")
        if not re.fullmatch(r"[a-z0-9]{4,12}", sid) or sid in seen:
            sid = uuid.uuid4().hex[:6]
        seen.add(sid)
        scenes.append({"id": sid, "kind": kind if file or kind == "title" else "title", "file": file, "text": " ".join(str(s.get("text") or "").split())[:700], "title": " ".join(str(s.get("title") or "").split())[:120],
                       "seconds": _num(s.get("seconds"), 0, 180, 0), "move": _pick(s.get("move"), render.MOVES, "zoom_in"), "fit": _pick(s.get("fit"), ("fill", "whole"), "fill"), "look": _pick(s.get("look"), ("", *render.LOOKS), ""),
                       "cut": _pick(s.get("cut"), ("", *render.CUTS), ""), "start": _num(s.get("start"), 0, 36000, 0), "speed": _num(s.get("speed"), .25, 4, 1), "volume": _num(s.get("volume"), 0, 2, 1), "wish": str(s.get("wish") or "")[:160],
                       **({"spoken": s["spoken"]} if isinstance(s.get("spoken"), list) else {})})
    out["scenes"] = scenes
    return out


def load(name: str) -> dict:
    p = json.loads((folder(name) / "video.json").read_text(encoding="utf-8"))
    return {**{k: p.get(k) for k in ("created", "changed", "request", "credits", "done", "warning", "sources")}, **normal(p), "slug": name}


def save(name: str, p: dict, remember: bool = True, **extra) -> dict:
    d = base() / name
    with lock(name):
        f = d / "video.json"
        old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        new = {**{k: old.get(k) for k in ("created", "request", "credits", "done", "warning", "sources")}, **normal(p), **extra}
        if remember and old and {k: old.get(k) for k in DEFAULTS} != {k: new[k] for k in DEFAULTS}:
            h = d / "history"
            h.mkdir(exist_ok=True)
            (h / f"{time.time():.3f}.json").write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
            for x in sorted(h.glob("*.json"))[:-40]:
                x.unlink(missing_ok=True)
        same = old and {k: old.get(k) for k in DEFAULTS} == {k: new[k] for k in DEFAULTS}
        new["changed"] = old.get("changed") if same else time.time()            # a new preview or video is only needed when something is different
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
    return load(name)


def new(title: str, request: str = "", **fields) -> str:
    name, n = slug(title), 2
    while (base() / name).exists():
        name, n = f"{slug(title)[:44]}-{n}", n + 1
    (base() / name / "media").mkdir(parents=True)
    save(name, {"title": title, **fields}, created=time.time(), request=request[:600], credits=[], done=None, warning="", sources=[])
    return name


def undo(name: str) -> bool:
    d = folder(name)
    last = sorted((d / "history").glob("*.json"))[-1:] if (d / "history").is_dir() else []
    if not last:
        return False
    old = json.loads(last[0].read_text(encoding="utf-8"))
    save(name, old, remember=False)
    last[0].unlink()
    return True


def all_() -> list[dict]:
    out = []
    for f in base().glob("*/video.json"):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
            out.append({"slug": f.parent.name, "title": p.get("title"), "format": p.get("format"), "changed": p.get("changed") or 0, "scenes": len(p.get("scenes") or []), "done": p.get("done"), "thumb": (f.parent / "thumb.jpg").exists()})
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda x: -x["changed"])


def find(name: str) -> str | None:
    items = all_()
    if not name.strip():
        return items[0]["slug"] if items else None
    q = slug(name)
    return next((i["slug"] for i in items if i["slug"] == q), None) or next((i["slug"] for i in items if q in i["slug"] or name.lower() in str(i["title"]).lower()), None)


def add_media(name: str, filename: str, data: bytes) -> str:
    d = folder(name) / "media"
    stem, ext = re.sub(r"[^\w\- ]", "_", Path(filename).stem)[:60].strip() or "file", re.sub(r"[^\w.]", "", Path(filename).suffix.lower())
    f, n = d / f"{stem}{ext}", 2
    while f.exists():
        f, n = d / f"{stem}-{n}{ext}", n + 1
    f.write_bytes(data)
    return f"media/{f.name}"


# ------------------------------------------------------------------ when does everything happen

def plan(name: str, speak: bool = True) -> dict:
    """The project with times: when each scene starts, how long it is and when each word is heard. Makes the voice first if it is missing."""
    d, p = folder(name), load(name)
    warning = ""
    talk = [s for s in p["scenes"] if s["text"] and not s.get("spoken")]
    if talk and p["voice_on"]:
        texts = [s["text"] for s in talk]
        key = json.dumps([p["voice"], p["voice_style"], texts], ensure_ascii=False)
        have = d / "voice.json"
        old = json.loads(have.read_text(encoding="utf-8")) if have.exists() and (d / "voice.wav").exists() else {}
        if old.get("key") != key and speak:
            try:
                data, _ = voice.speak("\n\n".join(texts), p["voice"], p["voice_style"], d / "voices")
                voice.save(data, d / "voice.wav")
                parts = voice.split(data, texts)
                old = {"key": key, "parts": parts, "words": [voice.words(data, t, a, b) for t, (a, b) in zip(texts, parts)]}
                have.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
            except Exception as exc:
                warning = str(exc)
        if old.get("key") == key:
            for s, (a, b), ws in zip(talk, old["parts"], old["words"]):
                first, last = (ws[0][1], ws[-1][2]) if ws else (a, b)
                s["said"] = [max(a, first - .06), min(b, last + .25)]
                s["heard"] = ws
        elif not speak:
            warning = "The voice isn't made yet."
    at = 0.0
    for i, s in enumerate(p["scenes"]):
        lead = .15 if i == 0 else .12
        need = 0.0
        if s.get("said"):
            need = s["said"][1] - s["said"][0] + lead + (.55 if i == len(p["scenes"]) - 1 else .12)
        elif s["text"]:                                 # no voice: time to read it
            need = max(1.6, len(s["text"].split()) / 2.7 + .5)
        if s.get("spoken"):                             # a clip whose own words were written down
            need = max(need, 0)
        length = max(s["seconds"], need) or (2.4 if s["kind"] == "title" else 3.5)
        s["at"], s["length"], s["lead"] = round(at, 3), round(length, 3), lead
        if s.get("spoken"):
            s["words"] = [[w, at + (a - s["start"]) / s["speed"], at + (b - s["start"]) / s["speed"]] for w, a, b in s["spoken"] if s["start"] <= a < s["start"] + length * s["speed"]]
        elif s.get("heard"):
            s["words"] = [[w, at + lead + a - s["said"][0], at + lead + b - s["said"][0]] for w, a, b in s["heard"]]
        elif s["text"]:
            items, step = s["text"].split(), (length - .4) / max(1, len(s["text"].split()))
            s["words"] = [[w, at + .15 + k * step, at + .15 + (k + 1) * step] for k, w in enumerate(items)]
        s.pop("heard", None)
        at += length
    p["total"], p["warning"] = round(at, 2), warning
    return p


# ------------------------------------------------------------------ rendering jobs

def tell(name: str, kind: str, text: str, percent: float, done: bool = False, ok: bool = True) -> None:
    bus.emit("video", slug=name, kind=kind, text=text[:200], percent=round(percent), done=done, ok=ok)


def thumb(name: str, p: dict | None = None) -> None:
    d, p = folder(name), p or plan(name, speak=False)
    if not p["scenes"]:
        return
    W, H = render.SIZES[p["format"]]
    film = render.Film({**p, "captions": "none"}, d, (W // 3 // 2 * 2, H // 3 // 2 * 2), 24)
    try:
        s = next((x for x in p["scenes"] if x["kind"] == "photo"), p["scenes"][0])
        film.frame(s["at"] + min(1.2, s["length"] / 2)).save(d / "thumb.jpg", quality=84)
    finally:
        film.close()


def export(name: str, preview: bool = False) -> dict:
    """Render it. Returns the check result with `file`. One job for each video at a time."""
    d, kind = folder(name), "preview" if preview else "export"
    if JOBS.get(name, {}).get("on"):
        raise RuntimeError("I'm already working on this video.")
    job = JOBS[name] = {"on": True, "kind": kind, "percent": 0, "stop": False, "error": ""}
    try:
        tell(name, kind, "Making the voice", 3)
        p = plan(name)
        if not p["scenes"]:
            raise RuntimeError("There are no scenes yet.")
        nice = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", p["title"]).strip(" .")[:70] or name
        dest = d / ("preview.mp4" if preview else f"{nice}.mp4")

        def progress(x: float) -> None:
            job["percent"] = round(8 + x * 90)
            tell(name, kind, "Drawing the pictures", job["percent"])

        res = render.make(p, d, dest, preview, progress, lambda: job["stop"])
        if not preview:
            thumb(name, p)
            save(name, load(name), remember=False, done={"file": dest.name, "ok": res["ok"], "at": time.time(), "seconds": res["seconds"], "problems": res["problems"]}, warning=p["warning"])
        tell(name, kind, "Finished and checked" if res["ok"] else res["problems"][0], 100, True, res["ok"])
        return {**res, "file": str(dest), "warning": p["warning"]}
    except InterruptedError:
        tell(name, kind, "Stopped", 100, True, False)
        raise RuntimeError("Stopped.") from None
    except Exception as exc:
        job["error"] = str(exc)
        tell(name, kind, str(exc), 100, True, False)
        raise
    finally:
        job["on"] = False
