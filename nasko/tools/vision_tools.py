"""Screen vision: Nasko can look at your screen and click things by description."""
from __future__ import annotations

import io
import json
import re
import time
from pathlib import Path

from .. import config, guard, llm, popups
from .registry import tool


def _grab() -> tuple[bytes, tuple[int, int]]:
    from PIL import ImageGrab

    img = ImageGrab.grab()
    size = img.size
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=82)
    return buf.getvalue(), size


def _ask_model(image: bytes, prompt: str, as_json: bool = False) -> str:
    from google.genai import types

    client = llm.client()
    cfg = types.GenerateContentConfig(response_mime_type="application/json") if as_json else None
    resp = llm.generate(
        client,
        model=config.VISION_MODEL,
        contents=[types.Part.from_bytes(data=image, mime_type="image/jpeg"), prompt],
        config=cfg,
    )
    return (resp.text or "").strip()


@tool(category="vision")
def describe_screen(question: str = "What is on the screen right now?") -> str:
    """Look at the user's screen and answer a question about it (read text, explain errors, find things).

    Args:
        question: What to look for or explain.
    """
    image, _ = _grab()
    return _ask_model(image, f"This is a screenshot of the user's computer screen. Answer briefly and concretely: {question}")


@tool(category="vision")
def click_on_screen(description: str, double: bool = False) -> str:
    """Find a button, link, icon or text on screen by description and click it.

    Args:
        description: What to click, e.g. 'the Send button' or 'the search box'.
        double: Double-click instead of a single click.
    """
    import pyautogui

    image, _ = _grab()
    prompt = (
        f"Find this UI element in the screenshot: {description!r}. "
        'Reply with JSON only: {"found": true, "point": [y, x]} where y and x are the element\'s center '
        'normalised to 0-1000 (top-left is 0,0). If it is not visible reply {"found": false}.'
    )
    raw = _ask_model(image, prompt, as_json=True)
    match = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(match.group(0)) if match else {}
    except ValueError:
        data = {}
    if not data.get("found") or not data.get("point"):
        return f"I can't see '{description}' on the screen."
    y_n, x_n = data["point"][:2]
    width, height = pyautogui.size()
    x, y = int(x_n / 1000 * width), int(y_n / 1000 * height)
    if popups.confirmation_open() or guard.is_own_window(guard.title_at(x, y)):
        return "I don't click while a confirmation is open or on my own windows. That part is yours."
    pyautogui.moveTo(x, y, duration=0.3)
    pyautogui.click(clicks=2 if double else 1)
    return f"Clicked '{description}'."


@tool(category="vision")
def save_screenshot() -> str:
    """Take a screenshot and save it to the Pictures folder."""
    from PIL import ImageGrab

    folder = Path.home() / "Pictures" / "NaskoScreenshots"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screenshot_{time.strftime('%Y%m%d_%H%M%S')}.png"
    ImageGrab.grab().save(path)
    return f"Saved a screenshot as {path.name} in Pictures/NaskoScreenshots."
