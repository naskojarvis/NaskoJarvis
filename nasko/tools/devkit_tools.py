"""Small developer helpers: JSON, encodings, hashes, regex, and watching a build."""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import quote, unquote

from .common import ask_output, need_file, need_folder, target
from .registry import tool


@tool(confirm=ask_output, category="code")
def convert_data(path: str, to: str, output: str = "") -> str:
    """Tidy up JSON or convert between JSON, CSV and Excel.

    Args:
        path: The .json, .csv or .xlsx file.
        to: json (tidy or from CSV), csv or xlsx.
        output: Where to save, or empty for a new file.
    """
    src, to = need_file(path, {".json", ".csv", ".xlsx"}), to.lower().strip(". ")
    if to not in ("json", "csv", "xlsx"):
        return "I can convert to json, csv or xlsx."
    if src.suffix.lower() == ".json":
        data = json.loads(src.read_text(encoding="utf-8-sig"))
    elif src.suffix.lower() == ".csv":
        text = src.read_text(encoding="utf-8-sig")
        data = list(csv.DictReader(io.StringIO(text), delimiter=";" if text[:2000].count(";") > text[:2000].count(",") else ","))
    else:
        from openpyxl import load_workbook

        rows = list(load_workbook(src, read_only=True, data_only=True).active.iter_rows(values_only=True))
        data = [dict(zip(map(str, rows[0]), r)) for r in rows[1:]] if rows else []
    if to == "json":
        dest = target(src, output, "tidy", ".json")
        dest.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        return f"Saved {dest}"
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    items = [d if isinstance(d, dict) else {"value": d} for d in data]
    cols = list(dict.fromkeys(k for d in items for k in d))
    rows = [cols] + [["" if d.get(c) is None else d[c] if isinstance(d[c], (int, float)) else str(d[c]) if not isinstance(d[c], (dict, list))
                      else json.dumps(d[c], ensure_ascii=False) for c in cols] for d in items]
    dest = target(src, output, "table", f".{to}")
    if to == "csv":
        with dest.open("w", newline="", encoding="utf-8-sig") as fh:
            csv.writer(fh).writerows(rows)
    else:
        from .office_tools import _write_xlsx

        _write_xlsx(dest, src.stem, json.dumps(rows, ensure_ascii=False))
    return f"Saved {dest} ({len(items)} rows)"


@tool(category="code")
def dev_utils(action: str, text: str = "", pattern: str = "") -> dict:
    """Quick developer conversions.

    Args:
        action: base64_encode, base64_decode, url_encode, url_decode, sha256, md5, uuid, timestamp, regex or count.
        text: The input. timestamp: a unix time or 'YYYY-MM-DD HH:MM' (empty = now).
        pattern: regex: the pattern to test on text.
    """
    a = action.lower().strip()
    if a == "uuid":
        return {"result": str(uuid.uuid4())}
    if a == "timestamp":
        if not text.strip():
            t = datetime.now().astimezone()
        elif re.fullmatch(r"\d{9,13}", text.strip()):
            n = int(text)
            t = datetime.fromtimestamp(n / 1000 if n > 10 ** 11 else n).astimezone()
        else:
            t = datetime.fromisoformat(text.strip()).astimezone()
        return {"unix": int(t.timestamp()), "local": t.isoformat(timespec="seconds"), "utc": t.astimezone(timezone.utc).isoformat(timespec="seconds")}
    if a == "regex":
        hits = [m.group(0) for m in re.finditer(pattern, text[:2000])] if len(pattern) < 200 else []
        return {"matches": hits[:50], "count": len(hits)}
    if a == "count":
        return {"characters": len(text), "words": len(text.split()), "lines": len(text.splitlines())}
    raw = text.encode()
    done = {"base64_encode": lambda: base64.b64encode(raw).decode(), "base64_decode": lambda: base64.b64decode(text + "=" * (-len(text) % 4)).decode(errors="replace"),
            "url_encode": lambda: quote(text, safe=""), "url_decode": lambda: unquote(text),
            "sha256": lambda: hashlib.sha256(raw).hexdigest(), "md5": lambda: hashlib.md5(raw).hexdigest()}.get(a)
    return {"result": done()} if done else {"error": "I don't know that one."}


@tool(confirm=lambda a: f"Run this and tell you when it's done?\n{a['command']}\nin {need_folder(a['folder'])}", category="code")
def watch_build(command: str, folder: str) -> str:
    """Run a build or test command in the background and tell the user if it passed or failed.

    Args:
        command: e.g. 'npm run build' or 'mvn test'.
        folder: The project folder.
    """
    cwd = need_folder(folder)

    def work() -> None:
        from .. import automation

        began = time.time()
        try:
            res = subprocess.run(command, shell=True, cwd=str(cwd), capture_output=True, text=True, errors="replace", timeout=3600,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            tail = "\n".join((res.stdout + res.stderr).strip().splitlines()[-6:])[-500:]
            ok = res.returncode == 0
        except subprocess.TimeoutExpired:
            ok, tail = False, "It ran for an hour, so I stopped it."
        automation.alert("Passed" if ok else "Failed", f"{command} in {cwd.name}, {round(time.time() - began)}s." + ("" if ok else f"\n{tail}"))

    threading.Thread(target=work, daemon=True).start()
    return "Running. I'll tell you how it went."
