"""Files to and from the phone through Telegram, and saving email attachments."""
from __future__ import annotations

import base64
import re
import time
from email import message_from_bytes, policy
from pathlib import Path

import requests

from .. import config, guard, undo
from ..secrets_guard import is_secret_path
from ..store import JsonList
from .file_tools import _resolve
from .registry import tool

RECEIVED = JsonList("received.json", keep=100)
INBOX = Path.home() / "Downloads" / "Nasko"
_MAX_UP = 49 * 1024 * 1024      # Telegram bot limit


def safe_name(name: str, fallback: str = "file") -> str:
    name = str(name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(". ")
    return name[:120] or fallback


def free_path(folder: Path, name: str) -> Path:
    """A path in `folder` that doesn't overwrite anything."""
    p = folder / name
    n = 2
    while p.exists():
        p = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    return p


def send_document(path: Path, caption: str = "") -> dict:
    with path.open("rb") as fh:
        return requests.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendDocument",
                             data={"chat_id": config.TELEGRAM_CHAT_ID, "caption": caption[:900]},
                             files={"document": (path.name, fh)}, timeout=180).json()


@tool(category="messaging", timeout=200)
def telegram_send_file(path: str, caption: str = "") -> str:
    """Send a file from this PC to the user's own phone through Telegram.

    Args:
        path: The file to send.
        caption: Optional message with it.
    """
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        return "Telegram isn't set up (see README)."
    p = _resolve(path)
    if not p.is_file():
        return f"No file at '{p}'."
    if is_secret_path(p):
        return "That file holds Nasko's secrets, so I won't send it."
    if p.stat().st_size > _MAX_UP:
        return "Telegram bots can't send files over 49 MB."
    res = send_document(p, caption)
    return f"Sent {p.name} to your phone." if res.get("ok") else f"Telegram error: {res.get('description')}"


@tool(category="messaging")
def telegram_receive_file(limit: int = 5) -> dict:
    """Find files and voice notes the user sent from their phone (newest first). They are saved in Downloads/Nasko.

    Args:
        limit: How many to list.
    """
    items = [r for r in RECEIVED.all() if Path(r["path"]).exists()]
    return {"files": [{"name": Path(r["path"]).name, "path": r["path"], "note": r.get("note", ""),
                       "received": time.strftime("%d %b %H:%M", time.localtime(r["ts"]))}
                      for r in reversed(items[-max(1, limit):])]}


def _attachments(message_id: str) -> list[tuple[str, bytes]]:
    from . import gmail_tools as g

    if g._use_smtp():
        m = g._imap()
        try:
            g._select(m)
            typ, data = m.uid("fetch", message_id, "(BODY.PEEK[])")
            if typ != "OK" or not data or not isinstance(data[0], tuple):
                raise LookupError("No email with that id.")
            raw = data[0][1]
        finally:
            try:
                m.logout()
            except Exception:
                pass
    else:
        got = g._gsvc().users().messages().get(userId="me", id=message_id, format="raw").execute()
        raw = base64.urlsafe_b64decode(got["raw"])
    msg = message_from_bytes(raw, policy=policy.default)
    return [(p.get_filename(), p.get_payload(decode=True) or b"") for p in msg.iter_attachments() if p.get_filename()]


@tool(confirm=lambda a: (f"Save email attachments into {a['folder']}? Files there can run by themselves."
                         if guard.risky_write(_resolve(a.get("folder") or "downloads") / "x.txt") else None),
      category="email", timeout=180)
def gmail_save_attachment(message_id: str, folder: str = "downloads", filename: str = "") -> str:
    """Save the attachments of an email to this PC. Nothing is opened or overwritten.

    Args:
        message_id: The email id from gmail_unread or gmail_search.
        folder: Where to save, default Downloads.
        filename: Save only the attachment whose name contains this, or empty for all.
    """
    found = [(n, d) for n, d in _attachments(message_id) if filename.lower() in n.lower()]
    if not found:
        return "That email has no matching attachment."
    dest = _resolve(folder)
    dest.mkdir(parents=True, exist_ok=True)
    saved = []
    for name, data in found:
        p = free_path(dest, safe_name(name, "attachment"))
        if is_secret_path(p) or guard.risky_write(p) and not guard.is_runnable(p):
            continue        # never drop things like a .bashrc from an email
        undo.before_write(p)
        p.write_bytes(data)
        saved.append(p.name)
    warn = " Careful: some of these are programs or scripts." if any(guard.is_runnable(dest / n) for n in saved) else ""
    return f"Saved to {dest}: {', '.join(saved)}.{warn}" if saved else "I didn't save those: unsafe file names."
