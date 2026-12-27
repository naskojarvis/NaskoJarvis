"""Find files by what they are about, not by their name. Documents and photos become lists of numbers ("embeddings") through Gemini; those are kept
in data/meaning.db on this PC and compared there."""
from __future__ import annotations

import io
import sqlite3
import threading
import time
from pathlib import Path

import numpy as np

from .. import config, llm, proactive, usage
from ..store import JsonList
from .common import walk
from .file_tools import _resolve
from .registry import tool

DOCS = {".pdf", ".docx", ".txt", ".md", ".xlsx", ".pptx", ".csv", ".rtf", ".html", ".py", ".js", ".ts", ".java", ".cs", ".cpp", ".sql"}
PHOTOS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
PLACES = JsonList("meaning_places.json", keep=30)
DIM, CHUNK, MAX_CHUNKS = 768, 1800, 6
MAX_FILES = 4000
_job: dict = {"thread": None, "done": 0, "total": 0, "note": "", "stop": False}


def _db() -> sqlite3.Connection:
    db = sqlite3.connect(config.DATA_DIR / "meaning.db", timeout=20)
    db.execute("create table if not exists parts(path text, mtime real, kind text, text text, vec blob)")
    db.execute("create index if not exists by_path on parts(path)")
    db.execute("create table if not exists meta(k text primary key, v text)")
    return db


def _embed(items: list, query: bool = False) -> list[np.ndarray]:
    """items: (title, text) for documents, bytes for photos, or a plain string for a question."""
    from google.genai import types

    gemini, model = llm.client(), config.EMBED_MODEL
    if "embedding-2" in model:
        contents = []
        for it in items:
            if isinstance(it, bytes):
                part = types.Part.from_bytes(data=it, mime_type="image/jpeg")
            else:
                part = types.Part.from_text(text=f"task: search result | query: {it}" if query else f"title: {it[0]} | text: {it[1]}")
            contents.append(types.Content(parts=[part]))
        cfg = types.EmbedContentConfig(output_dimensionality=DIM)
    else:
        contents = [it if isinstance(it, str) else f"{it[0]}\n{it[1]}" for it in items if not isinstance(it, bytes)]
        cfg = types.EmbedContentConfig(output_dimensionality=DIM, task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT")
    for attempt in range(5):
        try:
            res = gemini.models.embed_content(model=model, contents=contents, config=cfg)
            usage.add(model)
            break
        except Exception as exc:
            if attempt == 4 or not any(w in str(exc).lower() for w in ("429", "resource_exhausted", "503", "unavailable")):
                raise
            _job["note"] = "Waiting for Gemini's limit"
            time.sleep(1 if query else 20 * (attempt + 1))
    vecs = [np.asarray(e.values, dtype=np.float32) for e in res.embeddings]
    if len(vecs) != len(contents):
        raise RuntimeError("Gemini returned a different number of answers than files.")
    return [v / (np.linalg.norm(v) or 1) for v in vecs]


def _text(p: Path) -> str:
    if p.suffix.lower() == ".pptx":
        import re
        import zipfile

        with zipfile.ZipFile(p) as z:
            slides = [n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            return "\n".join(" ".join(re.findall(r"<a:t>([^<]*)</a:t>", z.read(n).decode("utf-8", "replace"))) for n in slides)
    from .doc_tools import _extract

    return _extract(p)


def _photo(p: Path) -> bytes:
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
    img.thumbnail((512, 512))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


def _pieces(text: str) -> list[str]:
    text = " ".join(text.split())
    return [text[i:i + CHUNK] for i in range(0, min(len(text), CHUNK * MAX_CHUNKS), CHUNK - 150)][:MAX_CHUNKS]


def _wanted(place: dict) -> list[Path]:
    kinds = (DOCS if place["what"] != "photos" else set()) | (PHOTOS if place["what"] != "documents" else set())
    out = []
    for p in walk(Path(place["path"]), seconds=60):
        if p.suffix.lower() in kinds and not p.name.startswith("~$"):
            try:
                if 0 < p.stat().st_size < 20_000_000:
                    out.append(p)
            except OSError:
                continue
        if len(out) >= MAX_FILES:
            break
    return out


def refresh() -> str:
    """Bring the index up to date: new and changed files in, deleted ones out."""
    db = _db()
    if dict(db.execute("select k, v from meta")).get("model", config.EMBED_MODEL) != config.EMBED_MODEL:
        db.execute("delete from parts")              # another model's numbers can't be compared
    db.execute("insert or replace into meta values('model', ?)", (config.EMBED_MODEL,))
    db.commit()
    known = dict(db.execute("select path, max(mtime) from parts group by path"))
    files = {str(p): p for place in PLACES.all() for p in _wanted(place)}
    for gone in set(known) - set(files):
        db.execute("delete from parts where path = ?", (gone,))
    todo = [p for k, p in files.items() if abs(known.get(k, -1) - p.stat().st_mtime) > 1]
    _job.update(done=0, total=len(todo), note="")
    batch: list[tuple[Path, float, str, str, object]] = []
    failed = 0

    def send() -> None:
        nonlocal failed
        if not batch:
            return
        try:
            vecs = _embed([b[4] for b in batch])
        except Exception as exc:
            if any(w in str(exc).lower() for w in ("429", "resource_exhausted", "api key", "not found", "permission")):
                raise                       # it won't get better by going on
            failed += len({b[0] for b in batch})
            vecs = []
        for (p, mtime, kind, text, _), v in zip(batch, vecs):
            db.execute("insert into parts values(?,?,?,?,?)", (str(p), mtime, kind, text, v.tobytes()))
        db.commit()
        batch.clear()

    try:
        for p in todo:
            if _job["stop"]:
                break
            db.execute("delete from parts where path = ?", (str(p),))
            try:
                mtime, photo = p.stat().st_mtime, p.suffix.lower() in PHOTOS
                items = [("", _photo(p))] if photo else [(t, (p.name, t)) for t in _pieces(_text(p)) or [p.stem]]
            except Exception:
                failed += 1
                items = []
            if items and batch and (len(batch) + len(items) > 16 or isinstance(batch[0][4], bytes) != photo or (photo and len(batch) >= 5)):
                send()
            for text, payload in items:
                batch.append((p, mtime, "photo" if photo else "document", text[:400], payload))
            _job["done"] += 1
        send()
        note = ""
    except Exception as exc:
        note = f" I had to stop early: {str(exc)[:160]}"
    db.execute("insert or replace into meta values('at', ?)", (str(time.time()),))
    db.commit()
    n = db.execute("select count(distinct path) from parts").fetchone()[0]
    db.close()
    return f"I know {n} files by meaning now{f' ({failed} could not be read)' if failed else ''}.{note}"


def _background(tell: bool) -> None:
    def job() -> None:
        try:
            text = refresh()
        except Exception as exc:
            text = f"Learning your files failed: {exc}"
        _job.update(thread=None, note=text)
        if tell:
            proactive.say(text, "happy")

    if not _job["thread"]:
        _job.update(stop=False, note="", thread=threading.Thread(target=job, daemon=True))
        _job["thread"].start()


def daily() -> None:
    """Called now and then by proactive.tick(): refresh once a day while the user is away."""
    if not PLACES.all() or _job["thread"] or proactive.idle_seconds() < 300 or not config.GEMINI_API_KEY:
        return
    db = _db()
    at = float(dict(db.execute("select k, v from meta")).get("at", 0))
    db.close()
    if time.time() - at > 86400:
        _background(False)


def _index_question(a: dict) -> str | None:
    if a.get("action", "add") != "add":
        return "Forget everything I know about your files' contents?" if a.get("action") == "forget" else None
    p = _resolve(a.get("folder") or "documents")
    what = a.get("what") or "documents"
    return (f"Learn what your {what if what != 'both' else 'documents and photos'} are about?\n{p}\n\nThe text{' and small copies of the photos' if what != 'documents' else ''} in there "
            "is sent to Google Gemini once, and again when a file changes. On Gemini's free plan Google may use it to improve its products, so leave out private folders.")


@tool(confirm=_index_question, category="files", timeout=60)
def learn_files(folder: str = "documents", what: str = "documents", action: str = "add") -> str:
    """Prepare a folder so its files can be found by meaning. Runs in the background and stays up to date.

    Args:
        folder: documents, desktop, downloads, pictures or a path.
        what: documents, photos or both.
        action: add, status or forget (everything).
    """
    if action == "status":
        t = _job["thread"]
        return f"Reading file {_job['done']} of {_job['total']}. {_job['note']}" if t else (_job["note"] or f"{len(PLACES.all())} folders are ready.")
    if action == "forget":
        _job["stop"] = True
        PLACES.save([])
        db = _db()
        db.execute("delete from parts")
        db.commit()
        db.close()
        return "Forgotten."
    p = _resolve(folder)
    if not p.is_dir():
        return f"'{p}' is not a folder."
    if p == Path(p.anchor) or p == Path.home():
        return "That's too much at once. Pick a folder, like Documents."
    what = what if what in ("documents", "photos", "both") else "documents"
    if what != "documents" and "embedding-2" not in config.EMBED_MODEL:
        return "Photos need EMBED_MODEL=gemini-embedding-2."
    for old in PLACES.all():
        if old["path"] == str(p):
            PLACES.remove(old["id"])
    PLACES.add({"path": str(p), "what": what})
    _background(True)
    return "Started. I'll tell you when I'm done. You can already search the files I've read."


@tool(category="files", timeout=60)
def search_by_meaning(query: str, kind: str = "", limit: int = 6) -> dict:
    """Find documents or photos by what they're about, when the user doesn't know the file name ('that PDF about the school trip', 'the photo with the dog').

    Args:
        query: What it's about, in the user's words.
        kind: document, photo, or empty for both.
        limit: How many results.
    """
    if not PLACES.all():
        return {"error": "I haven't learned any folder yet. Offer to run learn_files for Documents or Pictures first, or use find_file for names."}
    db = _db()
    rows = db.execute("select path, kind, text, vec from parts" + (" where kind = ?" if kind in ("document", "photo") else ""), (kind,) if kind in ("document", "photo") else ()).fetchall()
    db.close()
    if not rows:
        return {"error": "Nothing is ready yet. " + _job["note"]}
    q = _embed([query], query=True)[0]
    scores = np.frombuffer(b"".join(r[3] for r in rows), dtype=np.float32).reshape(len(rows), -1) @ q
    best: dict[str, dict] = {}
    for i in np.argsort(-scores):
        path, k, text, _ = rows[i]
        if path not in best and Path(path).exists():
            best[path] = {"path": path, "kind": k, "match": round(float(scores[i]), 2), "about": text[:160]}
        if len(best) >= max(1, min(20, limit)):
            break
    return {"files": list(best.values()), "note": "Best match first. Offer to open the first one with open_path."}
