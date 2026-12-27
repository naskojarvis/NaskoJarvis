"""Telegram and WhatsApp messaging plus a tiny contacts book."""
from __future__ import annotations

import io
import json
import re
import time
import webbrowser
from urllib.parse import quote

from .. import config
from .registry import tool

_CONTACTS = config.DATA_DIR / "contacts.json"


def _contacts() -> dict:
    try:
        return json.loads(_CONTACTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@tool(category="messaging")
def save_contact(name: str, phone: str) -> str:
    """Save a contact's phone number so you can message them by name.

    Args:
        name: Contact name, e.g. 'Mom'.
        phone: Number in international format, e.g. +359888123456.
    """
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 8:
        return "That doesn't look like a full international number."
    book = _contacts()
    book[name.lower().strip()] = digits
    _CONTACTS.write_text(json.dumps(book, indent=2), encoding="utf-8")
    return f"Saved {name}."


@tool(category="messaging")
def list_contacts() -> dict:
    """List saved contact names."""
    return {"contacts": sorted(_contacts())}


@tool(confirm=lambda a: f"Send WhatsApp to {a['contact']}:\n\n{a['message']}", category="messaging", timeout=45)
def whatsapp_send(contact: str, message: str) -> str:
    """Send a WhatsApp message through WhatsApp Desktop/Web (opens the chat and presses Send).

    Args:
        contact: A saved contact name, or a phone number in international format.
        message: The message text.
    """
    import pyautogui

    book = _contacts()
    number = book.get(contact.lower().strip()) or re.sub(r"\D", "", contact)
    if len(number) < 8:
        return f"I don't have a number for '{contact}'. Ask the user for it and use save_contact."
    webbrowser.open(f"https://wa.me/{number}?text={quote(message)}")
    time.sleep(9)  # let WhatsApp open the chat with the text prefilled
    pyautogui.press("enter")
    return f"Sent the WhatsApp message to {contact}. (If the chat wasn't ready it may still be waiting for Enter.)"


def _need_telegram() -> None:
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        raise RuntimeError("Telegram isn't set up. Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to .env (see README).")


@tool(category="messaging")
def telegram_send(text: str) -> str:
    """Send a message to the user's own phone through Telegram (notes, reminders, links).

    Args:
        text: The message.
    """
    _need_telegram()
    from ..telegram_bot import send_message

    res = send_message(text)
    return "Sent to your phone." if res.get("ok") else f"Telegram error: {res.get('description')}"


@tool(category="messaging")
def telegram_send_screenshot() -> str:
    """Send a screenshot of the PC to the user's phone through Telegram."""
    _need_telegram()
    from PIL import ImageGrab

    from ..telegram_bot import send_photo

    buf = io.BytesIO()
    ImageGrab.grab().save(buf, format="PNG")
    res = send_photo(buf.getvalue(), "Your screen")
    return "Screenshot sent to your phone." if res.get("ok") else f"Telegram error: {res.get('description')}"
