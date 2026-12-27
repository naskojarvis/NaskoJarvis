"""Looking after the PC and Nasko himself: what changed, internet doctor, battery, blurry photos, price charts, night work, moments and skill packs."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import socket
import time
import zipfile
from datetime import datetime
from pathlib import Path

import psutil

from .. import config, growth, popups, proactive, projects
from ..store import JsonList
from .common import IMAGES, need_file, open_file, quiet, stamp, walk
from .file_tools import _resolve
from .registry import _CONFIRM, REGISTRY, tool

log = logging.getLogger("nasko.care")
SHOTS, BATTERY, PRICES = JsonList("pc_snapshots.json", keep=20), JsonList("battery_use.json", keep=400), JsonList("price_history.json", keep=6000)
NIGHT, MOMENTS = JsonList("night_work.json", keep=60), JsonList("moments.json", keep=1000)

# ------------------------------------------------------------------ what changed


def _snapshot() -> dict:
    listed = next((v for v in REGISTRY["installed_apps"].func(limit=1000).values() if isinstance(v, list)), [])
    apps = {re.sub(r"\s+[\d.]+$", "", a): a for a in listed}
    start = []
    if config.IS_WINDOWS:
        from .tuneup_tools import _startup

        start = [a["name"] for a in _startup()]
    folders = {}
    for name in ("downloads", "desktop"):
        d = _resolve(name)
        folders[name] = sorted(f.name for f in d.iterdir())[:2000] if d.is_dir() else []
    return {"ts": time.time(), "apps": apps, "startup": start, "folders": folders, "free": psutil.disk_usage("C:\\" if config.IS_WINDOWS else "/").free}


def snapshot_tick(now: float) -> None:
    last = (SHOTS.all() or [None])[-1]
    if not last or now - last["ts"] > 20 * 3600:
        SHOTS.add(_snapshot())


@tool(category="system", timeout=90)
def what_changed(days: int = 1) -> dict:
    """What is different on this PC since yesterday or some days ago: new, updated and removed programs, new things that start with Windows, new files in Downloads and on the Desktop, disk space.

    Args:
        days: How far back to compare, up to 20.
    """
    shots, now = SHOTS.all(), _snapshot()
    if not shots:
        SHOTS.add(now)
        return {"result": "I've written down how the PC looks today. From tomorrow I can tell you what changed."}
    want = time.time() - days * 86400
    old = min(shots, key=lambda s: abs(s["ts"] - want))
    a, b = old["apps"], now["apps"]
    gone_new = {"new_programs": [b[k] for k in b if k not in a], "removed_programs": [a[k] for k in a if k not in b], "updated": [f"{a[k]} -> {b[k]}" for k in b if k in a and a[k] != b[k]][:25],
                "new_at_startup": [s for s in now["startup"] if s not in old["startup"]], **{f"new_in_{k}": [f for f in v if f not in old["folders"].get(k, [])][:20] for k, v in now["folders"].items()}}
    space = (now["free"] - old["free"]) / 1e9
    return {"compared_with": time.strftime("%A %d %B, %H:%M", time.localtime(old["ts"])), **{k: v for k, v in gone_new.items() if v}, "disk_space": f"{abs(space):.1f} GB {'more' if space > 0 else 'less'} free" if abs(space) >= .1 else "the same",
            **({} if any(gone_new.values()) else {"result": "Nothing important changed."})}


# ------------------------------------------------------------------ internet

def _reach(host: str, port: int = 443, tries: int = 4) -> tuple[int, float]:
    """(how many of the tries worked, median milliseconds)"""
    times = []
    for _ in range(tries):
        t = time.perf_counter()
        try:
            socket.create_connection((host, port), 2).close()
            times.append((time.perf_counter() - t) * 1000)
        except ConnectionRefusedError:          # it answered, that's enough
            times.append((time.perf_counter() - t) * 1000)
        except OSError:
            pass
    return len(times), sorted(times)[len(times) // 2] if times else 0.0


@tool(category="system", timeout=90)
def internet_doctor() -> dict:
    """Find out why the internet is slow or gone: checks the Wi-Fi signal, the router, the line outside, name lookup (DNS) and websites one after the other, and names the part that is to blame."""
    found, blame = {}, ""
    if config.IS_WINDOWS:
        t = quiet(["netsh", "wlan", "show", "interfaces"], 15).stdout
        sig, rate, band = re.search(r":\s*(\d+)%", t), re.search(r"(?:Receive rate|приемане)[^:]*:\s*([\d.]+)", t, re.I), re.search(r":\s*(2\.4|5|6) GHz", t)
        if sig:
            found["wifi"] = f"signal {sig[1]}%" + (f", {rate[1]} Mbit/s" if rate else "") + (f", {band[1]} GHz" if band else "")
            if int(sig[1]) < 45:
                blame = "The Wi-Fi signal is weak. Move closer to the router, or use a cable."
        gw = re.search(r"0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)", quiet(["route", "print", "-4", "0.0.0.0"], 15).stdout)
        router = gw[1] if gw else ""
    else:
        gw = re.search(r"default via (\S+)", quiet(["sh", "-c", "ip route 2>/dev/null"], 10).stdout)
        router = gw[1] if gw else ""
    if not router:
        return {**found, "verdict": "This PC isn't connected to any network. Switch Wi-Fi on or plug in the cable."}
    if config.IS_WINDOWS:
        p = quiet(["ping", "-n", "4", "-w", "1500", router], 20).stdout
        ms = [int(x) for x in re.findall(r"[=<](\d+)\s*(?:ms|мс)", p)][:4]
        ok = len(re.findall(r"TTL=", p, re.I))
    else:
        ok, m = _reach(router, 53)
        ms = [round(m)]
    found["router"] = f"{ok} of 4 answers" + (f", {sum(ms) / len(ms):.0f} ms" if ms and ok else "")
    n1, t1 = _reach("1.1.1.1")
    n2, t2 = _reach("8.8.8.8")
    found["line_outside"] = f"{n1 + n2} of 8 answers, {max(t1, t2):.0f} ms"
    t = time.perf_counter()
    try:
        socket.getaddrinfo("wikipedia.org", 443)
        dns = (time.perf_counter() - t) * 1000
        found["name_lookup"] = f"{dns:.0f} ms"
    except OSError:
        dns = -1
        found["name_lookup"] = "doesn't work"
    if not blame:
        if n1 + n2 == 0 and ok == 0:
            blame = "The router doesn't answer. Switch it off for 20 seconds and on again."
        elif n1 + n2 == 0:
            blame = "Your network at home works, but nothing comes in from outside. That's the router's line or your provider: restart the router, then call them."
        elif dns < 0:
            blame = "The line works, but looking up names doesn't. Run fix_network flush_dns, and if that doesn't help, restart the router."
        elif ms and ok and sum(ms) / len(ms) > 60 or 0 < ok < 4:
            blame = "The way to your own router is slow or loses data. That's the Wi-Fi: move closer, use 5 GHz, or use a cable."
        elif n1 + n2 < 7:
            blame = "Some data gets lost outside your home. Try again in a few minutes. If it stays, it's the provider."
        elif max(t1, t2) > 150:
            blame = "It works, but the line is slow to react right now. Somebody may be downloading, or the provider is busy."
        elif dns > 400:
            blame = "Name lookup is slow, so pages start late. fix_network flush_dns can help."
        else:
            blame = "Everything answers quickly. If one website doesn't work, the problem is that website."
    busy = sorted(((p.info["name"], sum(1 for c in p.net_connections() if c.status == "ESTABLISHED")) for p in psutil.process_iter(["name"]) if p.info["name"] and _can(p)), key=lambda x: -x[1])[:4]
    return {**found, "verdict": blame, "most_connections": [f"{n}: {c}" for n, c in busy if c]}


def _can(p) -> bool:
    try:
        p.net_connections()
        return True
    except (psutil.Error, OSError):
        return False


# ------------------------------------------------------------------ battery

_drain: dict = {"at": 0.0, "times": {}}


def battery_tick(now: float) -> None:
    """Every five minutes on battery: which programs used the processor most, as a good guess for who used the battery."""
    if now - _drain["at"] < 300 or not hasattr(psutil, "sensors_battery"):
        return
    b = psutil.sensors_battery()
    seen = {}
    for p in psutil.process_iter(["pid", "name", "cpu_times"]):
        t = p.info["cpu_times"]
        if t and p.info["name"]:
            seen[p.info["pid"]] = (p.info["name"], t.user + t.system)
    if b and not b.power_plugged and _drain["times"] and now - _drain["at"] < 900:
        use: dict[str, float] = {}
        for pid, (name, t) in seen.items():
            old = _drain["times"].get(pid)
            if old and old[0] == name and t > old[1]:
                use[name] = use.get(name, 0) + t - old[1]
        top = dict(sorted(use.items(), key=lambda x: -x[1])[:8])
        BATTERY.add({"ts": now, "percent": round(b.percent), "use": {k: round(v, 1) for k, v in top.items() if v > 1}})
    _drain.update(at=now, times=seen)


@tool(category="system", timeout=60)
def battery_helper(hours: int = 24) -> dict:
    """Which programs drain the laptop's battery, how long it will last, and how worn it is.

    Args:
        hours: Look at the last hours on battery.
    """
    b = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if not b:
        return {"error": "This PC has no battery."}
    rows = [r for r in BATTERY.all() if r["ts"] > time.time() - hours * 3600]
    use: dict[str, float] = {}
    for r in rows:
        for k, v in r["use"].items():
            use[k] = use.get(k, 0) + v
    total = sum(use.values()) or 1
    out: dict = {"now": f"{b.percent:.0f}%, {'charging' if b.power_plugged else 'on battery'}", "biggest_users": [f"{k.removesuffix('.exe')}: {100 * v / total:.0f}%" for k, v in sorted(use.items(), key=lambda x: -x[1])[:6]] or ["nothing measured yet: use the laptop on battery for a while"]}
    drops = [(x["percent"] - y["percent"]) / ((y["ts"] - x["ts"]) / 3600) for x, y in zip(rows, rows[1:]) if 200 < y["ts"] - x["ts"] < 900 and x["percent"] > y["percent"]]
    if drops and not b.power_plugged:
        per = sum(drops) / len(drops)
        out["will_last"] = f"about {b.percent / per:.1f} hours if you go on like this"
    if config.IS_WINDOWS:
        f = config.DATA_DIR / "battery.xml"
        quiet(["powercfg", "/batteryreport", "/xml", "/output", str(f)], 30)
        try:
            t = f.read_text(encoding="utf-8", errors="replace")
            new, full = int(re.search(r"<DesignCapacity>(\d+)", t)[1]), int(re.search(r"<FullChargeCapacity>(\d+)", t)[1])      # type: ignore[index]
            out["health"] = f"{100 * full / new:.0f}% of when it was new"
        except (OSError, TypeError, ValueError, ZeroDivisionError):
            pass
        f.unlink(missing_ok=True)
    out["note"] = "The shares are an estimate from processor use. The screen's brightness counts on top."
    return out


# ------------------------------------------------------------------ photos

def _hash(img) -> int:
    g = img.convert("L").resize((9, 8))
    px = list(g.tobytes())
    return sum(1 << (r * 8 + c) for r in range(8) for c in range(8) if px[r * 9 + c] > px[r * 9 + c + 1])


def _photo_question(a: dict) -> str | None:
    return f"Move {len(a.get('files') or [])} photos to the recycle bin?\n" + "\n".join(Path(str(f)).name for f in (a.get("files") or [])[:12]) if a.get("action") == "remove" else None


@tool(confirm=_photo_question, category="files", timeout=300)
def photo_cleaner(action: str = "find", folder: str = "", files: list[str] = []) -> dict:  # noqa: B006
    """Find blurry, very dark and nearly identical photos in a folder. The user looks at them on a page and picks what goes to the recycle bin. Nothing is deleted without asking.

    Args:
        action: find or remove.
        folder: find: the folder, or empty for Pictures.
        files: remove: full paths of the photos.
    """
    if action == "remove":
        from .. import undo

        gone = 0
        for f in files[:300]:
            p = need_file(f, IMAGES)
            undo._trash(p)
            gone += 1
        return {"result": f"{gone} photos are in the recycle bin."}
    import numpy as np
    from PIL import Image, ImageOps

    root, seen, blurry, dark = _resolve(folder or "pictures"), [], [], []
    end = time.time() + 200
    for p in walk(root, 200):
        if time.time() > end or len(seen) > 6000:
            break
        if p.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"} or p.stat().st_size < 40_000:
            continue
        try:
            with Image.open(p) as im:
                im.draft("RGB", (1000, 1000))
                im = ImageOps.exif_transpose(im)
                im.thumbnail((900, 900))
                g = np.asarray(im.convert("L"), np.float32)
        except Exception:
            continue
        lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
        h, w = lap.shape
        parts = [lap[i * h // 5:(i + 1) * h // 5, j * w // 5:(j + 1) * w // 5].var() for i in range(5) for j in range(5)]
        sharp = sorted(parts)[-4]                   # one sharp subject is enough
        if g.mean() < 18:
            dark.append(p)
        elif sharp < 45 and p.suffix.lower() != ".png":
            blurry.append((sharp, p))
        seen.append((_hash(im), sharp, p.stat().st_size, p))
    groups, used = [], set()
    for i, (h1, s1, z1, p1) in enumerate(seen):
        if i in used:
            continue
        same = [(s1, z1, p1)]
        for j in range(i + 1, min(len(seen), i + 400)):
            if j not in used and bin(h1 ^ seen[j][0]).count("1") <= 4:
                used.add(j)
                same.append(seen[j][1:])
        if len(same) > 1:
            top = max(x[0] for x in same)               # the biggest file of the sharp ones is the one to keep
            groups.append([p for *_, p in sorted(same, key=lambda x: (x[0] < top * .7, -x[1]))])
    double = [p for g in groups for p in g[1:]]
    if not (blurry or dark or double):
        return {"looked_at": len(seen), "result": "No blurry, dark or double photos."}
    page = _photo_page([p for _, p in sorted(blurry, key=lambda x: x[0])][:120], dark[:60], groups[:80])
    size = sum(p.stat().st_size for p in {*(p for _, p in blurry), *dark, *double})
    return {"looked_at": len(seen), "blurry": len(blurry), "too_dark": len(dark), "nearly_the_same": len(double), "could_free": f"{size / 1e6:.0f} MB", "page": page,
            "examples_double": [str(p) for p in double[:20]], "note": "They're on screen as a page with numbers. A blurry look can be on purpose, so the user decides which go. The button on the page does it."}


def _photo_page(blurry: list[Path], dark: list[Path], groups: list[list[Path]]) -> str:
    import base64
    import io
    from html import escape

    from PIL import Image, ImageOps

    def tile(p: Path, checked: bool, tag: str = "") -> str:
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((260, 200))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=70)
        except Exception:
            return ""
        return f'<label><input type="checkbox" value="{escape(str(p))}"{" checked" if checked else ""}><img src="data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}" alt="{escape(p.name)}"><span>{escape(tag or p.name)}</span></label>'

    parts = []
    if groups:
        parts.append("<h2>Nearly the same</h2>" + "".join('<div class="g">' + "".join(tile(p, i > 0, "best one" if i == 0 else "") for i, p in enumerate(g[:8])) + "</div>" for g in groups))
    if blurry:
        parts.append('<h2>Probably blurry</h2><div class="g">' + "".join(tile(p, False) for p in blurry) + "</div>")
    if dark:
        parts.append('<h2>Almost black</h2><div class="g">' + "".join(tile(p, False) for p in dark) + "</div>")
    d = projects.new("Photo cleaner", "app", "photo cleaner")
    projects.write(d, "index.html", '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Photo cleaner</title><style>body{margin:0;background:#101116;color:#eceef3;font:15px/1.5 "Segoe UI",system-ui,sans-serif;padding:24px 24px 110px}h2{margin:30px 0 12px}.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px;margin-bottom:14px;padding-bottom:14px;border-bottom:1px solid #2a2c36}'
                   'label{position:relative;cursor:pointer;border-radius:12px;overflow:hidden;background:#1b1d25}img{width:100%;height:130px;object-fit:cover;display:block}span{display:block;padding:6px 10px;font-size:12.5px;color:#9aa1b0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}input{position:absolute;left:10px;top:10px;width:22px;height:22px;accent-color:#ffd640}label:has(:checked){outline:3px solid #ffd640}'
                   'footer{position:fixed;inset:auto 0 0;padding:14px 24px;background:#17181d;display:flex;gap:16px;align-items:center;flex-wrap:wrap}button{padding:12px 22px;border:0;border-radius:12px;background:#e4e9f1;color:#0a0a0c;font:600 15px inherit;cursor:pointer}textarea{position:absolute;left:-9999px}</style></head><body><h1>Which photos can go?</h1>' + "".join(parts) +
                   '<footer><button>Move them to the recycle bin</button><b id="n"></b><span id="m">Nasko asks once more before he does it.</span></footer><textarea id="t"></textarea><script>const c=()=>[...document.querySelectorAll("input:checked")].map(i=>i.value),u=()=>{n.textContent=c().length+" chosen"};document.onchange=u;u();document.querySelector("button").onclick=()=>{if(!c().length)return;if(parent!==window){parent.postMessage({nasko:"photos",files:c()},"*");m.textContent="Nasko is asking you now.";return}t.value="Remove these photos:\\n"+c().join("\\n");t.select();document.execCommand("copy");m.textContent="Copied. Paste it to Nasko."}</script></body></html>')
    projects.save(d, ok=True, tested=time.time(), problems=[])
    from .maker_tools import _show

    projects.step(d, "Photo cleaner", "Pick the photos that can go", 100, done=True)
    _show(d)
    return d.name


# ------------------------------------------------------------------ prices

def note_price(target: str, price: float) -> None:
    last = next((p for p in reversed(PRICES.all()) if p["url"] == target), None)
    if not last or last["price"] != price or time.time() - last["ts"] > 20 * 3600:
        PRICES.add({"url": target, "price": price, "ts": time.time()})


@tool(category="web", timeout=60)
def price_tracker(action: str = "chart", url: str = "", below: float = 0) -> dict:
    """Follow a product's price: Nasko looks every half hour, tells the user when it drops, and draws a chart of how it changed.

    Args:
        action: add, chart or stop.
        url: The product page. For chart and stop: part of the address, or empty for all.
        below: add: tell them when it costs less than this. 0 means: any drop of 5 percent.
    """
    from .. import automation

    watched = [w for w in automation.WATCHES.all() if w["kind"] == "price"]
    if action == "add":
        if not url:
            return {"error": "Which product page?"}
        w = automation.add_watch("price", url, str(below) if below else "")
        price = float(w["state"]["price"])
        limit = below or round(price * .95, 2)
        if not below:
            automation.WATCHES.update(w["id"], value=str(limit))
        return {"result": f"It costs {price:g} now. I'll tell you when it's {limit:g} or less."}
    if action == "stop":
        gone = [w for w in watched if url.lower() in w["target"].lower()]
        for w in gone:
            automation.WATCHES.remove(w["id"])
        return {"result": f"I stopped following {len(gone)} prices."}
    rows = [p for p in PRICES.all() if url.lower() in p["url"].lower()]
    if not rows:
        return {"error": "I have no prices yet. Add a product page first."}
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["url"], []).append(r)
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=130)
    fig.patch.set_facecolor("#101116")
    ax.set_facecolor("#101116")
    for (u, items), c in zip(list(by.items())[:5], ("#ffd640", "#7bdff2", "#f78fb3", "#9be564", "#c4a1ff")):
        ax.step([datetime.fromtimestamp(i["ts"]) for i in items] + [datetime.now()], [i["price"] for i in items] + [items[-1]["price"]], where="post", color=c, lw=2.4, label=re.sub(r"https?://(www\.)?", "", u)[:48])
    ax.tick_params(colors="#9aa1b0")
    for s in ax.spines.values():
        s.set_visible(False)
    ax.grid(color="#2a2c36", lw=.8)
    ax.legend(facecolor="#17181d", edgecolor="#17181d", labelcolor="#eceef3")
    fig.autofmt_xdate()
    dest = _resolve("pictures") / "Nasko" / f"prices_{stamp()}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    open_file(dest)
    return {"saved": str(dest), "prices": [f"{re.sub(r'https?://(www.)?', '', u)[:50]}: now {i[-1]['price']}, lowest {min(x['price'] for x in i)}, highest {max(x['price'] for x in i)}" for u, i in by.items()]}


# ------------------------------------------------------------------ night work
_night: dict = {"task": None}


@tool(category="brain", timeout=30)
def night_work(action: str = "add", job: str = "") -> dict:
    """Give Nasko big jobs for the night: he does them after 23:00 when nobody uses the PC, keeps it awake, and has a report in the morning. The PC has to stay on.

    Args:
        action: add, list, remove, now (start at once) or report.
        job: add: the whole job with every detail. remove: words from it.
    """
    a = action.lower().strip()
    if a == "add":
        if len(job.split()) < 3:
            return {"error": "Tell me the whole job."}
        NIGHT.add({"job": job, "state": "waiting", "ts": time.time(), "result": ""})
        return {"result": "It's on my list for tonight. Leave the PC on and plugged in, the screen can go off. Things that need your OK I leave for the morning."}
    waiting = [n for n in NIGHT.all() if n["state"] == "waiting"]
    if a == "remove":
        gone = [n for n in waiting if job and job.lower() in n["job"].lower()]
        for n in gone:
            NIGHT.remove(n["id"])
        return {"result": f"Removed {len(gone)}."}
    if a == "now":
        return {"result": "I'm starting."} if waiting and _night_start() else {"error": "Nothing is waiting." if not waiting else "I'm already working."}
    if a == "report":
        done = [n for n in NIGHT.all() if n["state"] in ("done", "failed")][-8:]
        return {"report": [f"{n['state']}: {n['job'][:100]} -> {n['result'][:600]}" for n in done] or ["nothing done yet"]}
    return {"tonight": [n["job"][:160] for n in waiting] or ["nothing"], "working": bool(_night["task"] and not _night["task"].done())}


def _night_start() -> bool:
    from ..events import bus

    if (_night["task"] and not _night["task"].done()) or not bus._loop:
        return False
    _night["task"] = asyncio.run_coroutine_threadsafe(_night_run(), bus._loop)
    return True


async def _night_run() -> None:
    from .. import brain

    async def nobody(*_, **__) -> bool:         # everyone is asleep: whatever needs an OK stays undone
        return False

    try:
        REGISTRY["keep_awake"].func(300)
    except Exception:
        pass
    for n in [x for x in NIGHT.all() if x["state"] == "waiting"]:
        NIGHT.update(n["id"], state="working")
        try:
            _, text = await asyncio.wait_for(brain.run_task(n["job"], nobody, "\nYou work alone at night. Nobody can answer questions or allow anything. Do as much as possible, save results as files, and say clearly what is left for the morning."), 3600)
            NIGHT.update(n["id"], state="done", result=text[:3000], finished=time.time())
        except Exception as exc:
            NIGHT.update(n["id"], state="failed", result=str(exc)[:400], finished=time.time())
    try:
        REGISTRY["keep_awake"].func(off=True)
    except Exception:
        pass


def night_tick(now: float) -> None:
    items = NIGHT.all()
    h = datetime.now().hour
    if any(n["state"] == "waiting" for n in items) and (h >= 23 or h < 6) and proactive.idle_seconds() > 900:
        _night_start()
    if 6 <= h < 13 and proactive.idle_seconds() < 60:
        fresh = [n for n in items if n["state"] in ("done", "failed") and not n.get("told") and now - n.get("finished", 0) < 20 * 3600]
        if fresh:
            for n in fresh:
                NIGHT.update(n["id"], told=True)
            popups.show("What I did last night", "\n\n".join(f"{'Done' if n['state'] == 'done' else 'Not done'}: {n['job'][:120]}\n{n['result'][:700]}" for n in fresh))
            proactive.say(f"Good morning! I finished {sum(n['state'] == 'done' for n in fresh)} of {len(fresh)} jobs last night. The report is on screen.", "happy")


# ------------------------------------------------------------------ moments

@tool(category="companion", timeout=60)
def moments(action: str = "list", text: str = "", mood: str = "") -> dict:
    """The user's special moments and how they felt ('I passed my exam!', 'today was hard'). Nasko remembers them, and little Nasko reminds the user of a good one after a year.

    Args:
        action: add, list or remove.
        text: What happened. For remove: words from it.
        mood: great, good, okay, sad or angry.
    """
    if action == "add":
        if not text:
            return {"error": "What happened?"}
        MOMENTS.add({"text": text[:400], "mood": mood.lower() or "good", "ts": time.time()})
        if mood.lower() in ("great", "good", ""):
            growth.add(3, "a good moment")
        return {"result": "I'll remember that.", "note": "Answer warmly in one sentence, about what they told you. If they're sad, listen first and don't cheer them up at once."}
    if action == "remove":
        gone = [m for m in MOMENTS.all() if text and text.lower() in m["text"].lower()]
        for m in gone:
            MOMENTS.remove(m["id"])
        return {"result": f"Forgot {len(gone)}."}
    return {"moments": [f"{time.strftime('%d %b %Y', time.localtime(m['ts']))} ({m['mood']}): {m['text']}" for m in MOMENTS.all()[-25:]] or ["none yet"]}


def moment_tick(now: float) -> None:
    today = datetime.now().strftime("%m-%d")
    for m in MOMENTS.all():
        d = datetime.fromtimestamp(m["ts"])
        if d.strftime("%m-%d") == today and d.year < datetime.now().year and m["mood"] in ("great", "good") and m.get("told") != datetime.now().year:
            MOMENTS.update(m["id"], told=datetime.now().year)
            proactive.say(f"{datetime.now().year - d.year} year{'s' if datetime.now().year - d.year > 1 else ''} ago today: {m['text']}", "happy")
            return


# ------------------------------------------------------------------ skill packs

def _pack_question(a: dict) -> str | None:
    if a.get("action") != "load":
        return None
    pack = _read_pack(need_file(a.get("path", ""), {".nasko"}))
    return (f"Load the skill pack '{pack['name']}'?\nFrom: {pack.get('by') or 'unknown'}\n" + "\n".join([f"Routine: {n}: " + ", ".join(str(s.get('tool', 'wait')) for s in r.get('steps', []))[:160] for n, r in pack["routines"].items()] + [f"Study cards: {d}" for d in sorted({c['deck'] for c in pack['cards']})]
            + [f"Own tool: {t['name']} (I show you its code before I keep it)" for t in pack["tools"]]) + "\n\nOnly load packs from people you trust.")


def _read_pack(p: Path) -> dict:
    with zipfile.ZipFile(p) as z:
        info = z.getinfo("pack.json")
        if info.file_size > 5_000_000:
            raise ValueError("That pack is too big.")
        d = json.loads(z.read(info))
    if d.get("kind") != "nasko-skills":
        raise ValueError("That isn't a skill pack.")
    return {"name": str(d.get("name", ""))[:60], "by": str(d.get("by", ""))[:40], "routines": {str(k)[:60].lower(): v for k, v in (d.get("routines") or {}).items() if isinstance(v, dict) and isinstance(v.get("steps"), list)},
            "cards": [{"deck": str(c["deck"])[:60], "q": str(c["q"])[:400], "a": str(c["a"])[:400]} for c in d.get("cards") or [] if isinstance(c, dict) and {"deck", "q", "a"} <= set(c)][:3000],
            "tools": [{"name": str(t["name"]), "goal": str(t.get("goal", ""))[:300], "code": str(t["code"])} for t in d.get("tools") or [] if isinstance(t, dict) and re.fullmatch(r"[a-z][a-z0-9_]{2,40}", str(t.get("name"))) and t.get("code")][:30]}


@tool(confirm=_pack_question, category="app", timeout=900)
async def skill_pack(action: str = "save", name: str = "My skills", path: str = "") -> dict:
    """Share Nasko's own tools, routines and study cards with a friend as one file, or load such a file. Private things (memory, chats, keys) are never inside.

    Args:
        action: save or load.
        name: save: name of the pack.
        path: load: the .nasko file.
    """
    from . import forge_tools as forge
    from . import routine_tools as routines
    from .growth_tools import CARDS

    if action != "load":
        tools = [{"name": m["name"], "goal": m["goal"], "code": (forge._folder() / f"{m['name']}.py").read_text(encoding="utf-8")} for m in forge.MINE.all() if (forge._folder() / f"{m['name']}.py").exists()]
        own = {k: v for k, v in routines._load().items() if v != routines._DEFAULTS.get(k)}
        cards = [{k: c[k] for k in ("deck", "q", "a")} for c in CARDS.all()]
        if not (tools or own or cards):
            return {"error": "There is nothing of your own to share yet: no own tools, routines or cards."}
        dest = _resolve("documents") / f"{projects.slug(name)}.nasko"
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("pack.json", json.dumps({"kind": "nasko-skills", "name": name, "by": config.USER_NAME, "tools": tools, "routines": own, "cards": cards}, ensure_ascii=False))
        return {"saved": str(dest), "inside": f"{len(tools)} tools, {len(own)} routines, {len(cards)} cards", "note": "Look through routines first if they contain addresses or names."}
    pack, kept, no = _read_pack(need_file(path, {".nasko"})), [], []
    have = routines._load()
    for k, v in pack["routines"].items():
        steps = [s for s in v["steps"] if isinstance(s, dict) and ("wait" in s or s.get("tool") in REGISTRY)]
        if steps:
            have[k if k not in have else f"{k} (new)"] = {"description": str(v.get("description", ""))[:200], "steps": steps}
            kept.append(f"routine {k}")
    routines._FILE.write_text(json.dumps(have, indent=2, ensure_ascii=False), encoding="utf-8")
    old = {(c["deck"], c["q"]) for c in CARDS.all()}
    new = [c for c in pack["cards"] if (c["deck"], c["q"]) not in old]
    for c in new:
        CARDS.add({**c, "box": 0, "due": 0.0})
    if new:
        kept.append(f"{len(new)} cards")
    confirm = _CONFIRM.get() or popups.ask_user
    for t in pack["tools"]:
        if t["name"] in REGISTRY:
            no.append(f"{t['name']}: I already have one with that name")
            continue
        try:
            info = forge.inspect_code(t["code"], t["name"])
        except ValueError as exc:
            no.append(f"{t['name']}: {exc}")
            continue
        can = f"It can {', '.join(info['risks'])}. It will ask you every time." if info["risks"] else "It only reads and calculates."
        if not await confirm(f"Keep the tool {t['name']} from this pack?\n{info['description']}\n{can}\n\n----- the code -----\n{t['code']}"):
            no.append(f"{t['name']}: you said no")
            continue
        f = forge._folder() / f"{t['name']}.py"
        f.write_text(t["code"], encoding="utf-8")
        forge.register(forge.MINE.add({"name": t["name"], "goal": t["goal"], "sha": forge._digest(f.read_text(encoding="utf-8")), "ts": time.time()}))
        kept.append(f"tool {t['name']}")
    return {"loaded": kept or ["nothing"], **({"left_out": no} if no else {})}


def tick(now: float) -> None:
    for job in (snapshot_tick, battery_tick, night_tick, moment_tick):
        try:
            job(now)
        except Exception:
            log.exception("care")


