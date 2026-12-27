"""Opens a page in a hidden browser and reports what is really wrong with it: photos that don't show, script errors, an empty page, a layout that breaks on phones."""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests

from . import guard

_JS = """async () => {
  document.querySelectorAll('img[loading]').forEach(i => i.loading = 'eager');
  for (let y = 0; y < Math.min(document.body.scrollHeight, 20000); y += 700) { scrollTo(0, y); await new Promise(r => setTimeout(r, 60)); }
  scrollTo(0, 0);
  await Promise.race([Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; }))), new Promise(r => setTimeout(r, 8000))]);
  return { images: [...document.images].map(i => ({ src: (i.getAttribute('src') || '').slice(0, 300), alt: i.alt, ok: i.complete && i.naturalWidth > 1 })), text: (document.body.innerText || '').trim().length,
           title: document.title, wide: document.documentElement.scrollWidth - innerWidth, canvas: document.querySelectorAll('canvas, svg, video').length };
}"""


def browser(pw):
    """A hidden Chrome or Edge."""
    why = ""
    for how in ([{"executable_path": os.environ["NASKO_CHROME"]}] if os.getenv("NASKO_CHROME") else []) + [{"channel": "chrome"}, {"channel": "msedge"}, {}]:
        try:
            return pw.chromium.launch(headless=True, **how)
        except Exception as exc:
            why = str(exc).splitlines()[0][:160]
    raise RuntimeError("I need Google Chrome or Edge to test pages. " + why)


def _run(target: str, shot: Path | None, box: dict) -> None:
    from playwright.sync_api import sync_playwright

    errors, failed = [], []
    with sync_playwright() as pw:
        chrome = browser(pw)
        try:
            page = chrome.new_page(viewport={"width": 1280, "height": 800})
            page.route("**/*", lambda r: r.abort() if guard.is_own_server(r.request.url) else r.continue_())        # a page must never reach Nasko himself
            page.on("pageerror", lambda e: errors.append(str(e)[:240]))
            page.on("requestfailed", lambda r: failed.append((r.resource_type, r.url[:200])))
            page.on("response", lambda r: failed.append((r.request.resource_type, r.url[:200])) if r.status >= 400 else None)
            page.on("dialog", lambda d: d.dismiss())
            page.goto(target, timeout=25_000, wait_until="load")
            page.wait_for_timeout(600)
            seen = page.evaluate(_JS)
            if shot:
                page.screenshot(path=str(shot), type="jpeg", quality=80)
            page.set_viewport_size({"width": 390, "height": 800})
            page.wait_for_timeout(300)
            box.update(seen=seen, errors=errors, failed=failed, phone_wide=page.evaluate("document.documentElement.scrollWidth - innerWidth"))
        finally:
            chrome.close()


def check(where: str | Path, shot: Path | None = None) -> dict:
    """{ok, problems, photos_shown, broken, ...}. `ok` is only true when the page was really opened and nothing was wrong."""
    target = where if str(where).startswith(("http://", "https://")) else Path(where).resolve().as_uri()
    box: dict = {}

    def work() -> None:
        try:
            _run(str(target), shot, box)
        except Exception as exc:
            box["crash"] = str(exc).splitlines()[0][:240] if str(exc) else type(exc).__name__

    t = threading.Thread(target=work, daemon=True)          # Playwright wants a thread without a running event loop
    t.start()
    t.join(90)
    if "seen" not in box:
        return {"ok": False, "tested": False, "problems": ["I couldn't test it: " + box.get("crash", "the browser didn't answer.")], "broken": [], "photos_shown": 0}
    s, problems = box["seen"], []
    broken = [i for i in s["images"] if not i["ok"]]
    if broken:
        problems.append(f"{len(broken)} of {len(s['images'])} photos don't show: " + "; ".join((i["alt"] or i["src"])[:70] for i in broken[:6]))
    backs = sorted({u for kind, u in box["failed"] if kind == "image"} - {i["src"] for i in broken})
    if backs and not broken:
        problems.append("a background picture doesn't load: " + backs[0][:120])
    if any(kind in ("script", "stylesheet") for kind, u in box["failed"] if "fonts.g" not in u):
        problems.append("a script or style file doesn't load: " + next(u for kind, u in box["failed"] if kind in ("script", "stylesheet") and "fonts.g" not in u)[:120])
    problems += [f"script error: {e}" for e in dict.fromkeys(box["errors"])][:4]
    if s["text"] < 5 and not s["canvas"] and not s["images"]:
        problems.append("the page is empty")
    if box["phone_wide"] > 6:
        problems.append(f"on a phone it is {box['phone_wide']} pixels too wide")
    return {"ok": not problems, "tested": True, "problems": problems, "broken": broken, "bad_backgrounds": backs, "photos_shown": len(s["images"]) - len(broken), "title": s["title"], "letters": s["text"]}


# ------------------------------------------------------------------ the quick check, without a browser

_SRC = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*["']([^"']+)["']|url\(\s*["']?([^"')]+\.(?:jpe?g|png|webp|gif)[^"')]*)""", re.I)


def quick(path: Path) -> list[str]:
    """Photo addresses in an HTML file that lead nowhere."""
    try:
        html = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    srcs = list(dict.fromkeys(a or b for a, b in _SRC.findall(html)))[:20]

    def dead(src: str) -> bool:
        if src.startswith(("data:", "blob:", "{", "$")):
            return False
        if src.startswith("//"):
            src = "https:" + src
        if src.startswith(("http://", "https://")):
            if guard.is_own_server(src):
                return True
            try:
                with requests.get(src, headers={"User-Agent": "Mozilla/5.0 Chrome/140 Safari/537.36"}, timeout=6, stream=True) as r:
                    return r.status_code >= 400 or not r.headers.get("content-type", "image").startswith("image")
            except requests.RequestException:
                return True
        p = Path(unquote(urlparse(src).path.lstrip("/"))) if src.startswith("file:") else path.parent / unquote(src.split("?")[0].split("#")[0])
        return not p.is_file()

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(6) as pool:
        return [s for s, bad in zip(srcs, pool.map(dead, srcs)) if bad]

