"""The web side of the media player."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse

from . import config, player as pl
from .player import player

router = APIRouter()


@router.get("/player")
async def page() -> FileResponse:
    return FileResponse(config.WEB_DIR / "player.html", headers={"Cache-Control": "no-store"})


@router.get("/player/file/{tid}")
async def own_file(tid: str):
    """Only files that are in the queue right now."""
    t = next((t for t in player.queue if t["id"] == tid and t["kind"] == "file"), None)
    if not t or Path(t["src"]).suffix.lower() not in pl.AUDIO | pl.MOVIE or not Path(t["src"]).is_file():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(t["src"])


@router.get("/api/player")
async def state() -> JSONResponse:
    return JSONResponse({**player.small(), "position": round(player.position, 1), "length": round(player.length, 1)})


@router.get("/api/player/search")
async def search(q: str, kind: str = "songs") -> JSONResponse:
    q = q.strip()[:200]
    ways = {"songs": lambda: pl.youtube(q, n=12), "videos": lambda: pl.youtube(q, True, 12), "radio": lambda: pl.radio(q) if q else pl.radio(country="BG", n=30), "podcasts": lambda: pl.podcast(q, 20) if q else [],
            "mine": lambda: pl.own_files(q, 80)}
    if kind not in ways or (not q and kind in ("songs", "videos")):
        return JSONResponse({"tracks": []})
    found = await asyncio.to_thread(ways[kind])
    pool = [{**t, "src": "", "ref": t["id"]} if t["kind"] == "file" else {**t, "ref": t["id"]} for t in found]
    _seen.update({t["id"]: t for t in found})
    while len(_seen) > 1500:
        _seen.pop(next(iter(_seen)))
    return JSONResponse({"tracks": pool})


_seen: dict[str, dict] = {}         # what searches returned, so the page never has to send an address or a path


@router.get("/api/player/home")
async def home() -> JSONResponse:
    fav = pl.fresh(await asyncio.to_thread(pl.favourites))
    _seen.update({t["id"]: t for t in fav})
    return JSONResponse({"favourites": [{**t, "src": "", "ref": t["id"]} for t in fav]})


@router.get("/api/player/list/{name}")
async def one_list(name: str) -> JSONResponse:
    rows = pl.fresh(pl.playlist(name))
    _seen.update({t["id"]: t for t in rows})
    return JSONResponse({"tracks": [{**t, "src": "", "ref": t["id"]} for t in rows]})


@router.post("/api/player/add")
async def add(request: Request) -> JSONResponse:
    b = await request.json()
    tracks = [_seen[r] for r in b.get("refs", []) if r in _seen]
    if not tracks:
        return JSONResponse({"error": "Search again, please."}, status_code=400)
    if b.get("list"):
        n = pl.keep(str(b["list"]), tracks)
        await player.changed()
        return JSONResponse({"added": n})
    how = b.get("how") if b.get("how") in ("now", "next", "last") else "now"
    asyncio.ensure_future(player.start(pl.fresh(tracks), how))
    return JSONResponse({"ok": True})


@router.post("/api/player/do")
async def do(request: Request) -> JSONResponse:
    b = await request.json()
    return JSONResponse({"result": await player.command(str(b.get("action", "")), b.get("value", 0))})


@router.websocket("/player/ws")
async def link(ws: WebSocket) -> None:
    from .server import _is_remote, _origin_ok

    if _is_remote(ws.scope) or not _origin_ok(ws.headers, False, "http"):
        await ws.close(code=1008)
        return
    await ws.accept()
    await player.serve(ws)
