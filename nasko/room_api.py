"""The web side of Nasko's Room."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import backups, config, drop, health, lessons, light, mcworld, memory, pilot, playmate, prefs, undo, usage, verify

router = APIRouter()


@router.get("/room")
async def page() -> FileResponse:
    return FileResponse(config.WEB_DIR / "room.html", headers={"Cache-Control": "no-store"})


def _local(request: Request) -> bool:
    from .server import _is_remote

    return not _is_remote(request.scope)


@router.get("/api/room")
async def now() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_now))


def _now() -> dict:
    import psutil

    me = psutil.Process()
    ram = 0
    for p in [me, *me.children(recursive=True)]:
        try:
            m = p.memory_info()
            ram += getattr(m, "private", 0) or m.rss
        except psutil.Error:
            continue
    world = mcworld.status()
    return {"play": pilot.status(), "coach": playmate.status(), "light": light.status(), "ram_mb": round(ram / 2**20), "pc_ram": psutil.virtual_memory().percent, "checks": verify.score(), "minecraft": {"on": world["world"] == "running", "state": world["nasko"] if isinstance(world["nasko"], dict) else None, "version": world["version"], "news": world["news"]}}


@router.get("/api/room/eye.jpg")
async def eye() -> Response:
    """What he sees while he plays. Only kept in memory."""
    v = pilot.view()
    return Response(v, media_type="image/jpeg", headers={"Cache-Control": "no-store"}) if v else Response(status_code=204)


@router.get("/api/room/games")
async def games() -> JSONResponse:
    def work() -> list[dict]:
        out = []
        moves, tries = pilot.MOVES.all(), pilot.TRIES.all()
        names = dict.fromkeys([*[t["game"] for t in reversed(tries)], *[g["name"] for g in reversed(playmate.GAMES.all())]])
        for n in list(names)[:30]:
            g = playmate.knowledge(n) or {}
            out.append({"name": n, "about": g.get("about", ""), "plays": g.get("plays", 0), "tries": [{"best": t["best"], "ts": t["ts"], "goal": t["goal"], "deaths": t["deaths"]} for t in tries if t["game"] == n][-20:],
                        "moves": [{"id": m["id"], "name": m["name"], "when": m["when"], "good": m["good"], "bad": m["bad"]} for m in moves if m["game"] == n][-20:], "lessons": (g.get("rules") or []) + (g.get("lessons") or [])})
        return out

    return JSONResponse({"games": await asyncio.to_thread(work)})


@router.get("/api/room/learned")
async def learned() -> JSONResponse:
    return JSONResponse({"rules": lessons.LESSONS.all()[::-1], "facts": memory.all_facts()[::-1]})


@router.get("/api/room/health")
async def state() -> JSONResponse:
    def work() -> dict:
        ds = backups.days()
        return {"test": health.last(), "running": health.running(), "progress": health.progress(), "checks": verify.score(), "usage": usage.today(), "undo": [{"text": undo.describe(e), "ts": e["ts"]} for e in undo._JOURNAL.all()[::-1][:12]],
                "backup": {"on": backups.settings()["on"], "last": backups.read(ds[-1]).get("at", 0) if ds else 0, "mb": round(backups.total() / 2**20)}, "tests": [{"ts": r["ts"], "worked": r["worked"], "bad": len(r["bad"])} for r in health.RESULTS.all()[-12:]]}

    return JSONResponse(await asyncio.to_thread(work))


@router.get("/api/room/settings")
async def settings() -> JSONResponse:
    return JSONResponse({"items": prefs.all_()})


@router.post("/api/room/settings")
async def set_one(request: Request) -> JSONResponse:
    if not _local(request):
        return JSONResponse({"error": "Settings can only be changed on the PC."}, status_code=403)
    b = await request.json()
    return JSONResponse({"value": prefs.change(str(b.get("name", "")), b.get("value"))})


@router.post("/api/room/forget")
async def forget(request: Request) -> JSONResponse:
    """The user removes something he learned."""
    b = await request.json()
    kind, what = str(b.get("kind", "")), str(b.get("id", ""))
    if kind == "rule":
        ok = lessons.LESSONS.remove(what)
    elif kind == "move":
        ok = pilot.MOVES.remove(what)
    elif kind == "lesson":
        g = playmate.knowledge(str(b.get("game", "")))
        ok = bool(g)
        if g:
            playmate.GAMES.update(g["id"], **{k: [x for x in g.get(k, []) if x != what] for k in ("lessons", "rules")})
    elif kind == "fact":
        ok = memory.forget_exact(what)
    else:
        ok = False
    return JSONResponse({"ok": bool(ok)})


@router.get("/api/room/drop")
async def phone(request: Request) -> JSONResponse:
    if not _local(request):
        return JSONResponse({"on": False})
    return JSONResponse(await asyncio.to_thread(drop.status))
