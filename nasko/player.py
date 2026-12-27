"""Nasko's own media player. The server keeps the queue; the page (web/player.html) makes the sound.

Songs and videos play in YouTube's official player, so nothing is downloaded or copied. Radio, podcasts and the user's own files play directly.
Whoever talks to Nasko hears the music get quieter, not the other way round.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import requests

from . import config, desktop, llm
from .events import bus
from .store import JsonList

log = logging.getLogger("nasko.player")
UA = {"User-Agent": "NaskoJarvis/12 (personal assistant)", "Accept-Language": "en"}
_BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36", "Accept-Language": "en"}
AUDIO = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus"}
MOVIE = {".mp4", ".webm", ".m4v", ".mov"}
LISTS = JsonList("playlists.json", keep=200)
PLAYED = JsonList("played.json", keep=600)
SAVED = JsonList("player.json", keep=1)
LIKED = "Liked"


# ------------------------------------------------------------------ finding things

def _runs(d) -> str:
    if not isinstance(d, dict):
        return ""
    return d.get("simpleText") or "".join(r.get("text", "") for r in d.get("runs", []))


def _seconds(text: str) -> int:
    n = 0
    for part in re.findall(r"\d+", text or "")[:3]:
        n = n * 60 + int(part)
    return n


def _videos(page: str) -> list[dict]:
    """The results on a YouTube search page."""
    m = re.search(r"ytInitialData\s*=\s*(\{.*?\});\s*</script>", page, re.S)
    if not m:
        return []
    out: list[dict] = []

    def walk(d) -> None:
        if isinstance(d, dict):
            v = d.get("videoRenderer")
            if isinstance(v, dict) and v.get("videoId"):
                live = "LIVE" in json.dumps(v.get("badges", ""))
                out.append({"src": v["videoId"], "title": _runs(v.get("title")), "artist": _runs(v.get("ownerText") or v.get("longBylineText")), "seconds": 0 if live else _seconds(_runs(v.get("lengthText"))),
                            "views": int(re.sub(r"\D", "", _runs(v.get("viewCountText"))) or 0)})
                return
            for x in d.values():
                walk(x)
        elif isinstance(d, list):
            for x in d:
                walk(x)

    try:
        walk(json.loads(m[1]))
    except ValueError:
        return []
    return out


def _by_search_engine(query: str) -> list[dict]:
    from ddgs import DDGS

    out = []
    for r in DDGS().videos(f"{query} youtube", max_results=15) or []:
        m = re.search(r"(?:v=|youtu\.be/|embed/)([\w-]{11})", str(r.get("content") or r.get("embed_url") or ""))
        if m:
            views = (r.get("statistics") or {}).get("viewCount") or 0
            out.append({"src": m[1], "title": str(r.get("title", "")), "artist": str(r.get("uploader") or ""), "seconds": _seconds(str(r.get("duration", ""))), "views": int(views)})
    return out


_ODD = re.compile(r"\b(?:karaoke|cover|reaction|react|tutorial|lesson|how to play|nightcore|sped ?up|slowed|8d|instrumental|remix|live|1 ?hour|10 ?hours?|loop|mashup|parody|trailer|teaser|shorts?|"
                  r"караоке|кавър|на живо|инструментал)\b", re.I)


def score(v: dict, query: str, video: bool = False) -> float:
    """How likely this is what was meant: the words fit, it is the original, and it is as long as a song."""
    name, ask = f"{v['title']} {v['artist']}".lower(), query.lower()
    words = [w for w in re.findall(r"\w+", ask) if len(w) > 1]
    s = 6.0 * sum(w in name for w in words) / max(1, len(words))
    s -= 2.2 * len({w.lower() for w in _ODD.findall(name)} - {w.lower() for w in _ODD.findall(ask)})
    s += min(2.0, len(str(v["views"])) / 5) if v["views"] else 0
    if not video:
        s += 1.2 * bool(re.search(r"official (?:audio|music|video|lyric)|official$| - topic|vevo|official", name))
        s -= 2.5 * (v["seconds"] > 900 or 0 < v["seconds"] < 60)
    return s


def allowed(video_id: str) -> bool:
    """May this video play outside youtube.com? The owner decides that."""
    try:
        r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"}, headers=UA, timeout=6)
        return r.status_code not in (401, 403, 404)
    except requests.RequestException:
        return True


def youtube(query: str, video: bool = False, n: int = 5) -> list[dict]:
    """The best fitting videos that may be played here, best first."""
    found: list[dict] = []
    for way in (lambda: _videos(requests.get("https://www.youtube.com/results", params={"search_query": query}, headers=_BROWSER, timeout=12).text), lambda: _by_search_engine(query)):
        try:
            found = way()
        except Exception as exc:
            log.warning("search: %s", str(exc)[:120])
        if found:
            break
    ranked = sorted({v["src"]: v for v in reversed(found)}.values(), key=lambda v: -score(v, query, video))[:n + 3]
    with ThreadPoolExecutor(8) as pool:
        ok = list(pool.map(lambda v: allowed(v["src"]), ranked))
    return [track("youtube", v["src"], v["title"], v["artist"], v["seconds"], f"https://i.ytimg.com/vi/{v['src']}/hqdefault.jpg") for v, y in zip(ranked, ok) if y][:n]


def radio(query: str = "", country: str = "", tag: str = "", n: int = 12) -> list[dict]:
    """Live stations from the free Radio Browser directory."""
    params = {"hidebroken": "true", "order": "clickcount", "reverse": "true", "limit": n, **({"name": query} if query else {}), **({"countrycode": country} if country else {}), **({"tag": tag.lower()} if tag else {})}
    last: Exception | None = None
    for host in ("de1", "de2", "fi1", "all"):
        try:
            rows = requests.get(f"https://{host}.api.radio-browser.info/json/stations/search", params=params, headers=UA, timeout=8).json()
            return [track("radio", r.get("url_resolved") or r["url"], r["name"].strip()[:80], ", ".join(x for x in (r.get("country"), (r.get("tags") or "").split(",")[0]) if x), 0, r.get("favicon") or "")
                    for r in rows if str(r.get("url_resolved") or r.get("url") or "").startswith("http")]
        except (requests.RequestException, ValueError) as exc:
            last = exc
    raise RuntimeError(f"The radio directory doesn't answer: {last}")


def podcast(query: str, n: int = 8) -> list[dict]:
    """The newest episodes of the podcast that fits best."""
    from xml.etree import ElementTree

    rows = requests.get("https://itunes.apple.com/search", params={"media": "podcast", "term": query, "limit": 3}, headers=UA, timeout=10).json().get("results", [])
    for show in rows:
        if not str(show.get("feedUrl", "")).startswith("http"):
            continue
        try:
            raw = requests.get(show["feedUrl"], headers=UA, timeout=15).content[:12_000_000]
            if b"<!ENTITY" in raw[:4000]:
                continue
            out = []
            for item in ElementTree.fromstring(raw).iter("item"):
                e = item.find("enclosure")
                if e is not None and str(e.get("url", "")).startswith("http"):
                    long = item.findtext("{http://www.itunes.com/dtds/podcast-1.0.dtd}duration") or ""
                    out.append(track("podcast", e.get("url"), (item.findtext("title") or "Episode").strip()[:140], show.get("collectionName", ""), _seconds(long) if ":" in long else int(long) if long.isdigit() else 0,
                                     show.get("artworkUrl600", "")))
                if len(out) >= n:
                    break
            if out:
                return out
        except (requests.RequestException, ElementTree.ParseError):
            continue
    return []


_files: dict = {"at": 0.0, "all": []}


def own_files(query: str = "", n: int = 40) -> list[dict]:
    """Music and films on this PC: the Music, Videos and Downloads folders."""
    from .tools.file_tools import _resolve

    if time.time() - _files["at"] > 300:
        found: list[Path] = []
        for name in ("music", "videos", "downloads"):
            root = _resolve(name)
            todo, looked = [root], 0
            while todo and looked < 800:
                d, looked = todo.pop(), looked + 1
                try:
                    for p in d.iterdir():
                        if p.name.startswith((".", "$")):
                            continue
                        if p.is_dir():
                            todo.append(p) if len(p.relative_to(root).parts) < 5 else None
                        elif p.suffix.lower() in AUDIO | (MOVIE if name != "downloads" else set()):
                            found.append(p)
                except OSError:
                    continue
        _files.update(at=time.time(), all=found)
    words = re.findall(r"\w+", query.lower())
    hits = [p for p in _files["all"] if all(w in f"{p.parent.name} {p.stem}".lower() for w in words)]
    return [track("file", str(p), re.sub(r"[_]+", " ", p.stem).strip(), p.parent.name, 0, "") for p in hits[:n]]


def track(kind: str, src: str, title: str, artist: str = "", seconds: int = 0, picture: str = "") -> dict:
    """kind: youtube, radio, podcast, file, or wish (a song that is only looked for when its turn comes)."""
    return {"id": uuid.uuid4().hex[:8], "kind": kind, "src": src, "title": title, "artist": re.sub(r" - Topic$", "", artist), "seconds": seconds, "picture": picture if picture.startswith("http") else ""}


def wish(title: str, artist: str = "") -> dict:
    return track("wish", f"{artist} {title}".strip(), title, artist)


def suggest(about: str, n: int = 12, leave_out: list[str] | None = None) -> list[dict]:
    """Real songs that fit a mood, an artist or what was just played."""
    d = json.loads(llm.ask(f"List {n} real, well-known songs for: {about[:600]}\nMix it nicely, at most 2 per artist unless one artist was asked for. Only songs you are sure exist. "
                           f"Not these: {(leave_out or [])[-40:]}\nJSON: [{{\"title\": \"...\", \"artist\": \"...\"}}]", json_mode=True))
    rows = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), [])
    return [wish(str(r["title"]), str(r.get("artist", ""))) for r in rows if isinstance(r, dict) and r.get("title")][:n]


# ------------------------------------------------------------------ the player itself

class Player:
    def __init__(self) -> None:
        self.pages: list = []               # connected player windows, the newest one makes the sound
        self.queue: list[dict] = []
        self.at, self.playing, self.position, self.length = -1, False, 0.0, 0.0
        self.endless, self.shuffle, self.repeat = True, False, "off"        # repeat: off, all, one
        self.volume, self.quiet = 80, False
        self.spare: dict[str, list[dict]] = {}          # other finds for a song, in case the first one refuses to play
        self.note = ""
        self._loaded, self._filling, self._turn = False, False, 0
        self._opened = 0.0

    # ---------------------------------------------------- state

    def load(self) -> None:
        if not self._loaded:
            self._loaded = True
            s = (SAVED.all() or [{}])[-1]
            self.volume, self.endless = int(s.get("volume", 80)), bool(s.get("endless", True))
            self.queue, self.at = [t for t in s.get("queue", []) if isinstance(t, dict) and t.get("src")], int(s.get("at", -1))
            if not 0 <= self.at < len(self.queue):
                self.at = -1

    def save(self) -> None:
        SAVED.save([{"id": "p", "volume": self.volume, "endless": self.endless, "queue": self.queue[-200:], "at": max(-1, self.at - max(0, len(self.queue) - 200))}])

    @property
    def now(self) -> dict | None:
        return self.queue[self.at] if 0 <= self.at < len(self.queue) else None

    def active(self) -> bool:
        return bool(self.pages and self.now)

    def state(self) -> dict:
        self.load()
        return {"queue": self.queue, "at": self.at, "playing": self.playing, "position": round(self.position, 1), "length": round(self.length, 1), "volume": self.volume, "quiet": self.quiet, "endless": self.endless,
                "shuffle": self.shuffle, "repeat": self.repeat, "note": self.note, "liked": [t["src"] for t in playlist(LIKED)], "lists": [{"name": x["name"], "n": len(x["tracks"])} for x in LISTS.all()], "open": bool(self.pages)}

    def small(self) -> dict:
        t = self.now
        return {"on": bool(t and self.pages), "playing": self.playing, "title": t["title"] if t else "", "artist": t["artist"] if t else "", "picture": t["picture"] if t else "", "note": self.note}

    async def tell(self, **msg) -> None:
        """To the window that makes the sound."""
        if self.pages:
            try:
                await self.pages[-1].send_text(json.dumps(msg))
            except Exception:
                pass

    async def changed(self) -> None:
        text = json.dumps({"type": "state", **self.state()})
        for ws in list(self.pages):
            try:
                await ws.send_text(text)
            except Exception:
                pass
        bus.emit("music", **self.small())
        self.save()

    # ---------------------------------------------------- playing

    async def ensure_open(self) -> bool:
        if self.pages:
            return True
        if time.time() - self._opened > 12:
            self._opened = time.time()
            desktop.open_app("player")
        for _ in range(80):
            await asyncio.sleep(0.15)
            if self.pages:
                return True
        return False

    async def start(self, tracks: list[dict], how: str = "now") -> bool:
        """how: now (instead of the queue), next, or last."""
        self.load()
        if how == "now" or not self.now:
            self.queue, self.at = list(tracks), 0
            if self.shuffle:
                random.shuffle(self.queue)
        elif how == "next":
            self.queue[self.at + 1:self.at + 1] = tracks
        else:
            self.queue += tracks
        started = how == "now" or not self.playing and len(self.queue) == len(tracks)
        ok = await self.ensure_open()
        await (self.play_at(self.at) if started else self.changed())
        return ok

    async def play_at(self, i: int, position: float = 0.0) -> None:
        if not 0 <= i < len(self.queue):
            return
        self._turn += 1
        turn, self.at, self.playing, self.position, self.length, self.note = self._turn, i, True, position, 0.0, ""
        t = self.queue[i]
        if t["kind"] == "wish":
            self.note = f"Looking for {t['title']}"
            await self.changed()
            hits = await asyncio.to_thread(youtube, t["src"])
            if turn != self._turn:
                return
            if not hits:
                self.note = f"I couldn't find {t['title']}."
                await self.go(1)
                return
            t = self.queue[i] = {**hits[0], "id": t["id"], "title": t["title"], "artist": t["artist"] or hits[0]["artist"]}
            self.spare[t["id"]] = hits[1:]
            self.note = ""
        if t["kind"] == "file" and not Path(t["src"]).is_file():
            self.note = f"{t['title']} isn't there any more."
            await self.go(1)
            return
        if not PLAYED.all() or PLAYED.all()[-1].get("src") != t["src"]:
            PLAYED.add({**{k: t[k] for k in ("kind", "src", "title", "artist", "picture", "seconds")}, "ts": time.time()})
        await self.changed()
        await self.tell(type="play", track=self.outside(t), position=position)
        asyncio.ensure_future(self._ahead())

    def outside(self, t: dict) -> dict:
        """What the page gets: files by number, never by path."""
        return {**t, "src": f"/player/file/{t['id']}"} if t["kind"] == "file" else t

    async def _ahead(self) -> None:
        """Look the next song up early, and keep the music going when the queue ends."""
        nxt = self.at + 1
        if nxt < len(self.queue) and self.queue[nxt]["kind"] == "wish":
            t = self.queue[nxt]
            hits = await asyncio.to_thread(youtube, t["src"])
            if hits and nxt < len(self.queue) and self.queue[nxt] is t:
                self.queue[nxt] = {**hits[0], "id": t["id"], "title": t["title"], "artist": t["artist"] or hits[0]["artist"]}
                self.spare[t["id"]] = hits[1:]
                await self.changed()
        if self.endless and not self._filling and self.now and self.now["kind"] == "youtube" and len(self.queue) - self.at <= 2 and self.repeat == "off" and self.now["seconds"] < 900:
            self._filling = True
            try:
                heard = [f"{t['artist']} - {t['title']}" for t in self.queue[-30:]]
                more = await asyncio.to_thread(suggest, f"someone who is listening to {heard[-1]} (before that: {heard[-6:-1]}). Same language as {heard[-1]} (Bulgarian is not Russian: after a Bulgarian song come Bulgarian ones), same mood, as a radio would go on", 6, heard)
                self.queue += more
                await self.changed()
            except Exception as exc:
                log.warning("more songs: %s", str(exc)[:120])
            finally:
                self._filling = False

    async def go(self, step: int) -> None:
        i = self.at + step
        if self.repeat == "all" and self.queue:
            i %= len(self.queue)
        if 0 <= i < len(self.queue):
            await self.play_at(i)
        else:
            self.playing = False
            await self.tell(type="pause")
            await self.changed()

    async def command(self, action: str, value: float | str = 0) -> str:
        """From the voice, the keyboard or the page. Returns what to say."""
        self.load()
        a = action.lower().strip()
        if a in ("play", "resume", "play_pause", "pause", "stop"):
            if not self.now:
                return "Nothing is in the queue. Tell me a song."
            want = not self.playing if a == "play_pause" else a in ("play", "resume")
            if want and not self.pages:
                await self.ensure_open()
                await self.play_at(self.at, self.position)
                return f"Playing {self.now['title']}."
            self.playing = want
            await self.tell(type="resume" if want else "pause")
            await self.changed()
            return "Playing." if want else "Paused."
        if a in ("next", "previous", "prev"):
            if a != "next" and self.position > 8:
                await self.tell(type="seek", to=0)
                return "From the beginning."
            await self.go(1 if a == "next" else -1)
            return f"Now: {self.now['title']}." if self.now else "That was the last one."
        if a == "seek":
            await self.tell(type="seek", to=max(0.0, float(value)))
            return "Done."
        if a in ("volume", "louder", "quieter"):
            self.volume = max(0, min(100, int(float(value)) if a == "volume" else self.volume + (15 if a == "louder" else -15)))
            await self.tell(type="volume", volume=self.volume, quiet=self.quiet)
            await self.changed()
            return f"Music at {self.volume}%."
        if a in ("shuffle", "endless"):
            on = not getattr(self, a) if value in (0, "", "toggle") else str(value).lower() in ("1", "1.0", "on", "true")
            setattr(self, a, on)
            if a == "shuffle" and on:
                rest = self.queue[self.at + 1:]
                random.shuffle(rest)
                self.queue[self.at + 1:] = rest
            await self.changed()
            return f"{a.title()} is {'on' if on else 'off'}."
        if a == "repeat":
            self.repeat = str(value) if str(value) in ("off", "all", "one") else {"off": "all", "all": "one", "one": "off"}[self.repeat]
            await self.changed()
            return f"Repeat: {self.repeat}."
        if a == "like":
            t = self.now
            if not t:
                return "Nothing is playing."
            on = like(t)
            await self.changed()
            return f"{'Added to' if on else 'Removed from'} your liked songs: {t['title']}."
        if a == "clear":
            self.queue, self.at, self.playing = [], -1, False
            await self.tell(type="stop")
            await self.changed()
            return "The queue is empty."
        if a == "remove":
            i = next((n for n, t in enumerate(self.queue) if t["id"] == value), -1)
            if i < 0 or i == self.at:
                return "I can't remove that one."
            self.queue.pop(i)
            self.at -= i < self.at
            await self.changed()
            return "Removed."
        if a == "jump":
            i = next((n for n, t in enumerate(self.queue) if t["id"] == value), -1)
            await self.play_at(i)
            return "Done."
        return "I can play, pause, next, previous, volume, louder, quieter, shuffle, repeat, endless, like or clear."

    async def voice(self, busy: bool) -> None:
        """Someone is talking with Nasko: the music makes room."""
        if self.quiet != busy:
            self.quiet = busy
            await self.tell(type="volume", volume=self.volume, quiet=busy)

    # ---------------------------------------------------- the page

    async def serve(self, ws) -> None:
        self.load()
        for old in self.pages:
            try:
                await old.send_text(json.dumps({"type": "elsewhere"}))
            except Exception:
                pass
        self.pages.append(ws)
        try:
            await ws.send_text(json.dumps({"type": "state", **self.state()}))
            if self.playing and self.now and self.now["kind"] != "wish":
                await self.tell(type="play", track=self.outside(self.now), position=self.position)
            while True:
                m = json.loads(await ws.receive_text())
                if isinstance(m, dict) and (ws is self.pages[-1] or m.get("type") == "do"):
                    await self._page(m)
        except Exception:
            pass
        finally:
            if ws in self.pages:
                self.pages.remove(ws)
            if not self.pages:
                self.playing = False
                bus.emit("music", **self.small())

    async def _page(self, m: dict) -> None:
        kind, t = m.get("type"), self.now
        if kind == "do":
            text = await self.command(str(m.get("action", "")), m.get("value", 0))
            if m.get("action") in ("like",):
                await self.tell(type="say", text=text)
        elif kind == "at" and t and m.get("id") == t["id"]:
            self.position, self.length = float(m.get("position") or 0), float(m.get("length") or 0)
            if bool(m.get("playing")) != self.playing:          # paused inside YouTube's own player
                self.playing = bool(m.get("playing"))
                await self.changed()
        elif kind == "ended" and t and m.get("id") == t["id"]:
            await (self.play_at(self.at) if self.repeat == "one" else self.go(1))
        elif kind == "failed" and t and m.get("id") == t["id"]:
            other = self.spare.get(t["id"])
            if other is None and t["kind"] == "youtube":
                other = [x for x in await asyncio.to_thread(youtube, f"{t['artist']} {t['title']}") if x["src"] != t["src"]]
            if other:
                self.queue[self.at] = {**other[0], "id": t["id"]}
                self.spare[t["id"]] = other[1:]
                await self.play_at(self.at)
            else:
                self.note = f"{t['title']} can't be played here."
                await (self.go(1) if self.at + 1 < len(self.queue) else self.changed())
        elif kind == "sort":
            order = {i: n for n, i in enumerate(m.get("ids") or [])}
            now = self.now
            self.queue.sort(key=lambda x: order.get(x["id"], 9999))
            self.at = self.queue.index(now) if now in self.queue else -1
            await self.changed()


player = Player()


# ------------------------------------------------------------------ playlists

def playlist(name: str) -> list[dict]:
    hit = _list(name)
    return hit["tracks"] if hit else []


def _list(name: str) -> dict | None:
    rows, q = LISTS.all(), name.lower().strip()
    return next((x for x in rows if x["name"].lower() == q), None) or next((x for x in rows if q and q in x["name"].lower()), None)


def keep(name: str, tracks: list[dict]) -> int:
    """Add to a playlist, or make it. Doubles are left out."""
    clean = [{k: t.get(k, "") for k in ("kind", "src", "title", "artist", "seconds", "picture")} for t in tracks]
    hit = next((x for x in LISTS.all() if x["name"].lower() == name.lower().strip()), None)
    if not hit:
        hit = LISTS.add({"name": name.strip()[:60], "tracks": []})
    have = {t["src"] for t in hit["tracks"]}
    new = [t for t in clean if t["src"] not in have]
    LISTS.update(hit["id"], tracks=(hit["tracks"] + new)[:1000])
    return len(new)


def like(t: dict) -> bool:
    hit = next((x for x in LISTS.all() if x["name"] == LIKED), None)
    if hit and any(x["src"] == t["src"] for x in hit["tracks"]):
        LISTS.update(hit["id"], tracks=[x for x in hit["tracks"] if x["src"] != t["src"]])
        return False
    keep(LIKED, [t])
    return True


def fresh(tracks: list[dict]) -> list[dict]:
    return [track(t["kind"], t["src"], t["title"], t.get("artist", ""), t.get("seconds", 0), t.get("picture", "")) for t in tracks]


def favourites(n: int = 24) -> list[dict]:
    """What was played most lately."""
    count: dict[str, list] = {}
    for t in PLAYED.all():
        if t["kind"] != "radio":
            count.setdefault(t["src"], [0, t])[0] += 1
    return [t for _, t in sorted(count.values(), key=lambda x: (-x[0], -x[1]["ts"]))][:n]


def youtube_page(query: str) -> str:
    return "https://www.youtube.com/results?search_query=" + quote(query)
