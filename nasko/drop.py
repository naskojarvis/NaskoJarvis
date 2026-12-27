"""Phone drop: for 15 minutes a small page on the home network where the phone can send files to this PC. Every link is new and works only once it is opened from the code."""
from __future__ import annotations

import html
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .events import bus

MAX = 2 * 2**30
_s: dict = {"server": None, "key": "", "until": 0.0, "got": []}
_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Send to the PC</title><style>body{margin:0;min-height:100vh;display:grid;place-content:center;gap:18px;padding:24px;background:#0a0a0c;color:#e6e9f0;font:18px/1.5 system-ui;text-align:center}
h1{font-size:28px;margin:0}label{display:block;padding:22px 34px;border-radius:18px;background:#e4e9f1;color:#0a0a0c;font-weight:700}input{display:none}p{color:#878e9c;margin:0}#l{color:#5fe0a2}</style><h1>Send to the PC</h1><label>Choose photos or files<input type=file multiple></label><p id=l></p><p>They land in Downloads, folder "From phone".</p>
<script>const l=document.querySelector('#l');document.querySelector('input').onchange=async e=>{let n=0;for(const f of e.target.files){l.textContent='Sending '+f.name;const r=await fetch(location.pathname+'?name='+encodeURIComponent(f.name),{method:'POST',body:f});if(!r.ok){l.textContent=f.name+' did not arrive.';return}n++}l.textContent=n+(n==1?' file':' files')+' arrived.'}</script>"""


def folder() -> Path:
    from .tools.file_tools import _resolve

    d = _resolve("downloads") / "From phone"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Handler(BaseHTTPRequestHandler):
    def _ok(self) -> bool:
        good = time.time() < _s["until"] and _s["key"] and secrets.compare_digest(self.path.split("?")[0].strip("/").encode(), _s["key"].encode())
        if not good:
            self.send_error(404)
        return bool(good)

    def _answer(self, text: str, kind: str = "text/html; charset=utf-8") -> None:
        raw = text.encode()
        self.send_response(200)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(raw))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self._ok():
            self._answer(_PAGE)

    def do_POST(self) -> None:  # noqa: N802
        from urllib.parse import parse_qs, urlparse

        if not self._ok():
            return
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= MAX:
            self.send_error(413)
            return
        raw = parse_qs(urlparse(self.path).query).get("name", ["file"])[0]
        name = re.sub(r"[^\w.\- ()]", "_", raw.replace("\\", "/").split("/")[-1]).strip(" .")[:120] or "file"
        dest, n = folder() / name, 2
        while dest.exists():
            dest, n = folder() / f"{Path(name).stem} {n}{Path(name).suffix}", n + 1
        part, left = dest.with_name(dest.name + ".part"), size
        try:
            with part.open("wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        raise OSError("cut off")
                    f.write(chunk)
                    left -= len(chunk)
            part.replace(dest)
        except OSError:
            part.unlink(missing_ok=True)
            self.send_error(500)
            return
        _s["got"].append({"name": dest.name, "path": str(dest), "size": size, "ts": time.time()})
        bus.emit("dropped", name=dest.name)
        bus.emit("toast", text=f"From your phone: {dest.name}")
        self._answer("ok", "text/plain")

    def log_message(self, *a) -> None:
        pass


def start(minutes: int = 15) -> str:
    from .remote import lan_ip

    stop()
    _s.update(key=secrets.token_urlsafe(9), until=time.time() + minutes * 60, got=[])
    server = _s["server"] = ThreadingHTTPServer((lan_ip(), 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    t = threading.Timer(minutes * 60, stop)
    t.daemon = True
    t.start()
    return url()


def url() -> str:
    s = _s["server"]
    return f"http://{s.server_address[0]}:{s.server_address[1]}/{_s['key']}" if s and time.time() < _s["until"] else ""


def stop() -> None:
    s, _s["server"], _s["key"] = _s["server"], None, ""
    if s:
        s.shutdown()
        s.server_close()


def status() -> dict:
    import segno

    u = url()
    return {"on": bool(u), "url": html.escape(u), "qr": segno.make(u).svg_inline(scale=6, dark="#0a0a0c", light="#ffffff", border=2) if u else "", "minutes": max(0, round((_s["until"] - time.time()) / 60)) if u else 0, "got": [x["name"] for x in _s["got"]][-12:]}
