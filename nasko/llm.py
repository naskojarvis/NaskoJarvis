"""One-off questions to Gemini (not the live voice session), with stand-in models when one is busy, over its limit or retired."""
from __future__ import annotations

import asyncio
import logging
import time

from google import genai
from google.genai import types

from . import config, usage

log = logging.getLogger("nasko.llm")
_BUSY = ("503", "unavailable", "overloaded", "high demand", "500 internal", "deadline", "timed out", "timeout")
_LIMIT = ("429", "resource_exhausted", "quota")
_GONE = ("404", "not found", "not_found", "is not supported", "no longer available", "deprecated")


_resting: dict[str, float] = {}         # model -> until when it is only a last resort, because it was just busy, slow or over its limit


def _kind(exc: Exception) -> str:
    text = f"{type(exc).__name__} {exc}".lower()
    return "limit" if any(w in text for w in _LIMIT) else "gone" if any(w in text for w in _GONE) else "busy" if any(w in text for w in _BUSY) else ""


def models_for(model: str) -> list[str]:
    """The model asked for, then the ones that can stand in for it."""
    if model in (config.FAST_MODEL, config.VISION_MODEL):
        return list(dict.fromkeys(m for m in (model, config.FALLBACK_MODEL, "gemini-3.1-flash-lite", config.STRONG_MODEL, *config.TEXT_FALLBACKS[:1]) if m))
    return list(dict.fromkeys(m for m in (model, *config.TEXT_FALLBACKS, config.STRONG_MODEL, config.FALLBACK_MODEL, config.FAST_MODEL) if m))


def tuned(cfg: types.GenerateContentConfig | None, model: str, think: str) -> types.GenerateContentConfig:
    """How long to think, for the models that have levels (Gemini 3 and newer), and how long to wait for an answer."""
    cfg = cfg.model_copy() if cfg else types.GenerateContentConfig()
    cfg.http_options = types.HttpOptions(timeout={"high": 150_000, "medium": 45_000}.get(think, 20_000))
    if think and not model.startswith(("gemini-2", "gemini-1", "gemma")):
        cfg.thinking_config = types.ThinkingConfig(thinking_level=think.upper())
    return cfg


_again: dict[str, int] = {}             # how often in a row a model was busy: it rests longer each time


def _steps(model: str, think: str = ""):
    """Which models to try, in order. A busy one makes room for the next at once, and gets one more chance at the end. Big jobs go round once more."""
    names, now = models_for(model), time.time()
    names.sort(key=lambda m: _resting.get(m, 0) > now)
    yield from names
    if think in ("medium", "high"):
        yield from reversed(names)
    else:
        yield names[0]


def generate(gemini: genai.Client, *, model: str, contents, config=None, think: str = ""):      # noqa: A002
    """generate_content that doesn't give up at the first problem."""
    last: Exception | None = None
    gone: set[str] = set()
    for n, name in enumerate(_steps(model, think)):
        if name in gone:
            continue
        if n and n >= len(models_for(model)):
            time.sleep(2 if n == len(models_for(model)) else 7)
        try:
            resp = gemini.models.generate_content(model=name, contents=contents, config=tuned(config, name, think))
            usage.add(name, getattr(resp, "usage_metadata", None))
            _again.pop(name, None)
            return resp
        except Exception as exc:
            last = exc
            if _problem(name, exc):
                gone.add(name)
    raise last  # type: ignore[misc]


async def agenerate(gemini: genai.Client, *, model: str, contents, config=None, think: str = ""):      # noqa: A002
    last: Exception | None = None
    gone: set[str] = set()
    for n, name in enumerate(_steps(model, think)):
        if name in gone:
            continue
        if n and n >= len(models_for(model)):
            await asyncio.sleep(2 if n == len(models_for(model)) else 7)
        try:
            resp = await gemini.aio.models.generate_content(model=name, contents=contents, config=tuned(config, name, think))
            usage.add(name, getattr(resp, "usage_metadata", None))
            _again.pop(name, None)
            return resp
        except Exception as exc:
            last = exc
            if _problem(name, exc):
                gone.add(name)
    raise last  # type: ignore[misc]


def _problem(name: str, exc: Exception) -> bool:
    """Raises if another model can't help. True: don't ask this one again now."""
    kind = _kind(exc)
    if not kind:
        raise exc
    log.warning("%s: %s", name, kind)
    if kind == "limit":
        usage.limit_hit(name)
    _again[name] = _again.get(name, 0) + 1
    _resting[name] = time.time() + {"busy": min(1800, 180 * 2 ** (_again[name] - 1)), "limit": min(3600, 600 * _again[name]), "gone": 86400}[kind]
    return kind != "busy"


def client() -> genai.Client:
    if not config.GEMINI_API_KEY:
        raise RuntimeError("No GEMINI_API_KEY set in .env")
    return genai.Client(api_key=config.GEMINI_API_KEY)


def ask(prompt: str, *, system: str | None = None, image: bytes | None = None, mime: str = "image/jpeg",
        json_mode: bool = False, model: str | None = None, think: str = "low") -> str:
    contents: list = []
    if image:
        contents.append(types.Part.from_bytes(data=image, mime_type=mime))
    contents.append(prompt)
    cfg = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json" if json_mode else None,
    )
    # Keep the client in a variable for the whole call. Writing client().models.generate_content(...) lets Python throw the
    # temporary Client away first, and newer google-genai versions then fail with "client has been closed".
    # The best model has a small free limit, so quick questions go to the fast one and bigger ones (think medium or high) to the best.
    gemini = client()
    resp = generate(gemini, model=model or (config.TEXT_MODEL if think in ("medium", "high") else config.FAST_MODEL), contents=contents, config=cfg, think=think)
    return (resp.text or "").strip()
