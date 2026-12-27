"""What the Video Studio page talks to. Same origin and PIN checks as the rest of the server."""
from __future__ import annotations

import asyncio
import io
import logging
import re
import threading
from pathlib import Path

from fastapi import APIRouter, Body, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import photos
from .video import music, render, store, voice

log = logging.getLogger("nasko.video.api")
router = APIRouter(prefix="/api/video")
_films: dict[str, tuple[float, render.Film]] = {}           # for scrubbing: the opened project
_film_lock = threading.Lock()
_found: dict[str, dict] = {}                                # photo search results by their address
MAX_UPLOAD = 400 * 1024 * 1024
_MEDIA = {".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov", ".mkv", ".webm", ".m4v", ".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"}


@router.get("")
def list_videos():
    return {"videos": store.all_(), "voices": voice.VOICES, "music": [*music.MOODS, "none"], "captions": render.STYLES, "looks": render.LOOKS, "moves": render.MOVES, "cuts": render.CUTS, "formats": list(render.SIZES)}


def _view(name: str) -> dict:
    p = store.plan(name, speak=False)
    d = store.folder(name)
    return {**p, "job": {k: v for k, v in store.JOBS.get(name, {}).items() if k != "stop"}, "can_undo": bool(list((d / "history").glob("*.json"))) if (d / "history").is_dir() else False, "preview": (d / "preview.mp4").exists() and (d / "preview.mp4").stat().st_mtime > (p["changed"] or 0)}


@router.post("")
def new_video(body: dict = Body(...)):
    return _view(store.new(str(body.get("title") or "New video")[:90], format=str(body.get("format") or "vertical")))


@router.get("/{name}")
def one(name: str):
    return _view(name)


@router.put("/{name}")
def change(name: str, body: dict = Body(...)):
    if store.JOBS.get(name, {}).get("on"):
        return JSONResponse({"error": "I'm rendering this video right now."}, status_code=409)
    old = store.load(name)
    kept = {s["id"]: s.get("spoken") for s in old["scenes"]}
    for s in body.get("scenes") or []:
        s.pop("spoken", None)
        if kept.get(s.get("id")):
            s["spoken"] = kept[s["id"]]
    store.save(name, {**old, **{k: body[k] for k in store.DEFAULTS if k in body}})
    return _view(name)


@router.post("/{name}/undo")
def undo(name: str):
    store.undo(name)
    return _view(name)


@router.post("/{name}/voice")
def make_voice(name: str):
    """Speak the text, so the timing is right before anything is drawn."""
    p = store.plan(name)
    return {**_view(name), "warning": p["warning"]}


@router.post("/{name}/render")
async def start(name: str, body: dict = Body(...)):
    if store.JOBS.get(name, {}).get("on"):
        return JSONResponse({"error": "I'm already working on this video."}, status_code=409)
    store.folder(name)

    def work() -> None:
        try:
            store.export(name, bool(body.get("preview")))
        except Exception as exc:
            log.warning("render %s: %s", name, exc)

    asyncio.get_running_loop().run_in_executor(None, work)
    return {"ok": True}


@router.post("/{name}/stop")
def stop(name: str):
    if name in store.JOBS:
        store.JOBS[name]["stop"] = True
    return {"ok": True}


@router.get("/{name}/frame")
def frame(name: str, t: float = 0):
    d = store.folder(name)
    stamp = (d / "video.json").stat().st_mtime + ((d / "voice.json").stat().st_mtime if (d / "voice.json").exists() else 0)
    with _film_lock:
        have = _films.get(name)
        if not have or have[0] != stamp:
            if have:
                have[1].close()
            while len(_films) > 2:
                _films.pop(next(iter(_films)))[1].close()
            p = store.plan(name, speak=False)
            if not p["scenes"]:
                return Response(status_code=204)
            W, H = render.SIZES[p["format"]]
            k = 640 / max(W, H)
            have = _films[name] = (stamp, render.Film(p, d, (round(W * k) // 2 * 2, round(H * k) // 2 * 2), 12))
        film = have[1]
        img = film.frame(max(0.0, min(film.total - .05, t)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=84)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/{name}/thumb")
def thumb(name: str):
    f = store.folder(name) / "thumb.jpg"
    if not f.exists():
        store.thumb(name)
    return FileResponse(f, headers={"Cache-Control": "no-store"}) if f.exists() else Response(status_code=404)


@router.get("/{name}/file/{path:path}")
def media(name: str, path: str, small: int = 0):
    d = store.folder(name).resolve()
    f = (d / path).resolve()
    if not f.is_relative_to(d) or f.suffix.lower() not in _MEDIA or not f.is_file():
        return JSONResponse({"error": "not found"}, status_code=404)
    if small and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        from PIL import Image

        img = Image.open(f).convert("RGB")
        img.thumbnail((320, 320))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})
    return FileResponse(f, headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


@router.post("/{name}/upload")
async def upload(name: str, request: Request, filename: str = "file"):
    if Path(filename).suffix.lower() not in _MEDIA:
        return JSONResponse({"error": "I can use photos, videos and music here."}, status_code=400)
    data = await request.body()
    if not data or len(data) > MAX_UPLOAD:
        return JSONResponse({"error": "That file is empty or bigger than 400 MB."}, status_code=413)
    kind = "clip" if Path(filename).suffix.lower() in (".mp4", ".mov", ".mkv", ".webm", ".m4v") else "song" if Path(filename).suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac") else "photo"
    file = await asyncio.to_thread(store.add_media, name, filename, data)
    seconds = 0.0
    if kind == "clip":
        from .tools.studio_tools import _seconds

        seconds = await asyncio.to_thread(_seconds, store.folder(name) / file)
    return {"file": file, "kind": kind, "seconds": seconds}


@router.get("/{name}/photos")
def search(name: str, q: str):
    """Free photos to choose from. The chosen one is downloaded with /photo."""
    hits = photos.search(q[:120], 9)
    out = []
    for h in hits:
        key = h["source"] or h["title"]
        _found[key] = h
        out.append({"key": key, "title": h["title"], "author": h["author"], "license": h["license"], "small": h.get("small") or h["urls"][0]})
    while len(_found) > 200:
        _found.pop(next(iter(_found)))
    return {"photos": out}


@router.post("/{name}/photo")
def take(name: str, body: dict = Body(...)):
    item = _found.get(str(body.get("key")))
    got = photos.fetch(item) if item else None
    if not got:
        return JSONResponse({"error": "That photo couldn't be downloaded. Take another one."}, status_code=400)
    file = store.add_media(name, "photo.jpg", got["jpeg"])
    p = store.load(name)
    store.save(name, p, remember=False, credits=[*(p.get("credits") or []), {k: got[k] for k in ("title", "author", "license", "source")}])
    return {"file": file, "kind": "photo"}


@router.get("/sample/{mood}")
def sample(mood: str, seed: int = 1):
    if mood not in music.MOODS or not re.fullmatch(r"[a-z]+", mood):
        return Response(status_code=404)
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        voice.save(music.compose(mood, 12, seed), Path(tmp) / "s.wav", music.RATE, 2)
        return Response((Path(tmp) / "s.wav").read_bytes(), media_type="audio/wav")
