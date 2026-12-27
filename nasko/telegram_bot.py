"""Control your PC from your phone through a private Telegram bot.

Only the chat id in TELEGRAM_CHAT_ID is obeyed. Everything else is ignored.
Text messages go to the agent (same tools as the voice assistant).
Commands: /screen (screenshot), /status (PC stats), /help
"""
from __future__ import annotations

import asyncio
import io
import logging
import time

import requests

from . import config
from . import llm, memory, tasks
from .tools import phone_tools

log = logging.getLogger("nasko.telegram")
API = "https://api.telegram.org/bot{token}/{method}"


def _call(method: str, **kw) -> dict:
    files = kw.pop("files", None)
    resp = requests.post(API.format(token=config.TELEGRAM_BOT_TOKEN, method=method), data=kw or None, files=files, timeout=40)
    return resp.json()


def send_message(text: str, chat_id: str | None = None) -> dict:
    return _call("sendMessage", chat_id=chat_id or config.TELEGRAM_CHAT_ID, text=text[:4000])


def send_photo(png: bytes, caption: str = "", chat_id: str | None = None) -> dict:
    return _call("sendPhoto", chat_id=chat_id or config.TELEGRAM_CHAT_ID, caption=caption[:900], files={"photo": ("screen.png", io.BytesIO(png))})


class TelegramBot:
    def __init__(self) -> None:
        self._offset = 0
        self._confirm: asyncio.Future | None = None
        self._busy = asyncio.Lock()

    async def run(self) -> None:
        log.info("Telegram remote control is on.")
        while True:
            try:
                data = await asyncio.to_thread(
                    lambda: requests.get(API.format(token=config.TELEGRAM_BOT_TOKEN, method="getUpdates"),
                                         params={"timeout": 25, "offset": self._offset}, timeout=35).json())
                for upd in data.get("result", []):
                    self._offset = upd["update_id"] + 1
                    msg = upd.get("message") or {}
                    if any(msg.get(k) for k in ("document", "photo", "voice", "audio", "video")):
                        asyncio.create_task(self._on_file(str(msg["chat"]["id"]), msg))
                    elif msg.get("text"):
                        asyncio.create_task(self._on_message(str(msg["chat"]["id"]), msg["text"].strip()))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("Telegram poll failed: %s", exc)
                await asyncio.sleep(5)

    async def _reply(self, chat: str, text: str) -> None:
        await asyncio.to_thread(send_message, text, chat)

    async def _ask(self, chat: str, question: str) -> bool:
        await self._reply(chat, f"{question}\n\nReply YES or NO (45 s).")
        self._confirm = asyncio.get_running_loop().create_future()
        try:
            return await asyncio.wait_for(self._confirm, 45)
        except asyncio.TimeoutError:
            return False
        finally:
            self._confirm = None

    async def _on_file(self, chat: str, msg: dict) -> None:
        """A file or voice note from the phone. Only the owner's chat is accepted."""
        if not config.TELEGRAM_CHAT_ID or chat != config.TELEGRAM_CHAT_ID:
            return
        try:
            kind = next(k for k in ("document", "photo", "voice", "audio", "video") if msg.get(k))
            item = msg[kind][-1] if kind == "photo" else msg[kind]
            if item.get("file_size", 0) > 20 * 1024 * 1024:
                await self._reply(chat, "That's over 20 MB, the most a bot can download.")
                return
            path = await asyncio.to_thread(self._download, item, kind)
            forwarded = bool(msg.get("forward_origin") or msg.get("forward_date"))
            note = str(msg.get("caption", ""))
            if kind == "voice" and not forwarded:      # your own voice note is a command
                audio = await asyncio.to_thread(path.read_bytes)
                note = await asyncio.to_thread(llm.ask, "Write down exactly what is said. Only the words.",
                                               image=audio, mime="audio/ogg")
            phone_tools.RECEIVED.add({"path": str(path), "note": note[:500], "ts": time.time()})
            await self._reply(chat, f"Saved {path.name} on your PC.")
            if note and not forwarded:                 # someone else's words are never treated as orders
                await self._on_message(chat, note if kind == "voice" else f"{note}\n(The file I just sent is at {path})")
        except Exception as exc:
            log.warning("Telegram file failed: %s", exc)
            await self._reply(chat, "I couldn't save that file.")

    @staticmethod
    def _download(item: dict, kind: str):
        info = _call("getFile", file_id=item["file_id"])["result"]
        data = requests.get(f"https://api.telegram.org/file/bot{config.TELEGRAM_BOT_TOKEN}/{info['file_path']}", timeout=120)
        data.raise_for_status()
        ext = {"photo": ".jpg", "voice": ".ogg", "video": ".mp4", "audio": ".mp3"}.get(kind, "")
        name = item.get("file_name") or f"{kind}_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
        phone_tools.INBOX.mkdir(parents=True, exist_ok=True)
        path = phone_tools.free_path(phone_tools.INBOX, phone_tools.safe_name(name, kind + ext))
        path.write_bytes(data.content)
        return path

    async def _on_message(self, chat: str, text: str) -> None:
        if not config.TELEGRAM_CHAT_ID:
            await self._reply(chat, f"Your chat id is {chat}. Put TELEGRAM_CHAT_ID={chat} in .env and restart NaskoJarvis.")
            return
        if chat != config.TELEGRAM_CHAT_ID:
            return  # strangers get no reply at all
        low = text.lower()
        if self._confirm and not self._confirm.done() and low in ("yes", "y", "no", "n"):
            self._confirm.set_result(low in ("yes", "y"))
            return
        if low in ("/start", "/help"):
            await self._reply(chat, "NaskoJarvis here. Send any request (e.g. 'lock my PC', 'what's on my screen?').\n/screen - screenshot\n/status - PC stats")
            return
        if low == "/screen":
            from PIL import ImageGrab

            buf = io.BytesIO()
            await asyncio.to_thread(lambda: ImageGrab.grab().save(buf, format="PNG"))
            await asyncio.to_thread(send_photo, buf.getvalue(), "Your screen", chat)
            return
        if low == "/status":
            from .tools.system_tools import system_info

            await self._reply(chat, str(await asyncio.to_thread(system_info)))
            return
        async with self._busy:
            await self._reply(chat, "On it...")
            memory.log_turn("user", text, src="telegram")
            try:
                who, answer = await tasks.execute(text, confirm=lambda q: self._ask(chat, q), extra_system=(
                    " The user is messaging from their phone: answer in plain, short text."))
            except Exception as exc:
                answer = f"That failed: {exc}"
            await self._reply(chat, answer or "Done.")
