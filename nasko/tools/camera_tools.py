"""Look through the webcam."""
from __future__ import annotations

import asyncio

from .. import camera, llm
from .registry import tool


@tool(category="vision", timeout=45)
async def look_through_camera(question: str = "What do you see?") -> str:
    """Take a photo with the webcam and describe it or answer a question about it (hold things up to the camera).

    Args:
        question: What to look for, e.g. 'what is this object?' or 'read the label'.
    """
    jpeg = await camera.capture()
    return await asyncio.to_thread(
        llm.ask, f"This is a webcam photo. Answer briefly and concretely: {question}", image=jpeg)
