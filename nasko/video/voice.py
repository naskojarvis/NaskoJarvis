"""Turns a script into speech and works out when every word is heard."""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

from .. import config, usage

log = logging.getLogger("nasko.video.voice")
RATE = 24_000
MODELS = ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview")
VOICES = ["Charon", "Puck", "Kore", "Fenrir", "Aoede", "Orus", "Zephyr", "Leda", "Sulafat", "Achird", "Algieba", "Despina", "Enceladus", "Gacrux", "Iapetus", "Laomedeia", "Sadaltager", "Umbriel"]


def _pcm(raw: bytes, mime: str = "") -> np.ndarray:
    """int16 mono at RATE from a WAV file or bare samples."""
    rate = int(m[1]) if (m := re.search(r"rate=(\d+)", mime or "")) else RATE
    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw)) as w:
            rate, ch = w.getframerate(), w.getnchannels()
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
            data = data.reshape(-1, ch).mean(axis=1).astype("<i2") if ch > 1 else data
    else:
        data = np.frombuffer(raw[:len(raw) // 2 * 2], dtype="<i2")
    if rate != RATE and len(data):
        data = np.interp(np.arange(0, len(data), rate / RATE), np.arange(len(data)), data).astype("<i2")
    return data


def _find_audio(d) -> tuple[bytes, str] | None:
    """The last sound in an answer, wherever it sits."""
    hit = None
    if isinstance(d, dict):
        inline = d.get("inlineData") or d.get("inline_data")
        if isinstance(inline, dict) and inline.get("data"):
            return base64.b64decode(inline["data"]), str(inline.get("mimeType") or inline.get("mime_type") or "")
        if d.get("type") == "audio" and isinstance(d.get("data"), str):
            return base64.b64decode(d["data"]), str(d.get("mime_type") or "")
    for v in d.values() if isinstance(d, dict) else d if isinstance(d, list) else []:
        hit = _find_audio(v) or hit
    return hit


def _gemini(text: str, voice: str, style: str) -> np.ndarray:
    """Google's speech models. Asked directly, because the library's own names for the voice settings change between versions."""
    import requests

    if not config.GEMINI_API_KEY:
        raise RuntimeError("No GEMINI_API_KEY set in .env")
    style, last = style or "lively and natural, like a good video narrator, with a clear pause between paragraphs", "no answer"
    base = "https://generativelanguage.googleapis.com/v1beta/"
    for model in MODELS:
        for path, body in (("interactions", {"model": model, "input": [{"type": "user_input", "content": [{"type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": style}]}]}], "response_format": {"type": "audio"},
                                             "generation_config": {"speech_config": [{"voice": voice}]}}),
                           (f"models/{model}:generateContent", {"contents": [{"role": "user", "parts": [{"text": text}]}], "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"voice": voice}}}})):
            try:
                r = requests.post(base + path, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY}, timeout=150)
                d = r.json()
            except (requests.RequestException, ValueError) as exc:
                last = type(exc).__name__
                continue
            if not r.ok:
                e = d.get("error") if isinstance(d, dict) else None
                last = f"{r.status_code} {str(e.get('message') if isinstance(e, dict) else e)[:220]}"
                log.warning("%s %s: %s", model, path.split("/")[0], last)
                if r.status_code in (429, 503, 500):
                    usage.limit_hit(model) if r.status_code == 429 else None
                    break                   # this model is out for now: the other way of asking won't help
                continue
            sound = _find_audio(d)
            data = _pcm(*sound) if sound else np.zeros(0, "<i2")
            if len(data) > RATE // 2:
                usage.add(model)
                return data
            last = "the voice came back empty"
    raise RuntimeError(last)


def _windows(text: str, dest: Path) -> np.ndarray:
    """The PC's own voice. Only used when one for this language is installed: an English voice can't read Bulgarian."""
    if not config.IS_WINDOWS:
        raise RuntimeError("no voice on this computer")
    lang = "bg" if re.search("[а-яА-Я]", text) else "en"
    script = ("[Console]::InputEncoding=[Text.Encoding]::UTF8;Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
              f"$v=$s.GetInstalledVoices()|?{{$_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq '{lang}'}}|select -First 1;if(!$v){{exit 3}};$s.SelectVoice($v.VoiceInfo.Name);"
              "$s.SetOutputToWaveFile($env:NASKO_WAV);$s.Speak([Console]::In.ReadToEnd());$s.Dispose()")
    import os

    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], input=text.encode("utf-8"), capture_output=True, timeout=180, env={**os.environ, "NASKO_WAV": str(dest)},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode or not dest.exists():
        raise RuntimeError("this PC has no voice for that language")
    return _pcm(dest.read_bytes())


def save(data: np.ndarray, path: Path, rate: int = RATE, channels: int = 1) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.asarray(data, dtype="<i2").tobytes())


def speak(text: str, voice: str = "Charon", style: str = "", cache: Path | None = None) -> tuple[np.ndarray, str]:
    """(samples, which voice did it). The same words with the same voice are only asked for once."""
    text = text.strip()
    folder = cache or config.DATA_DIR / "voices"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / (hashlib.sha1(f"{voice}|{style}|{text}".encode()).hexdigest()[:20] + ".wav")
    if f.exists():
        return _pcm(f.read_bytes()), "saved"
    try:
        data, who = _gemini(text, voice, style), "gemini"
    except Exception as exc:
        try:
            data, who = _windows(text, f.with_suffix(".tmp.wav")), "windows"
        except Exception:
            raise RuntimeError(f"I couldn't get a voice right now ({str(exc)[:110]}).") from exc
    save(data, f)
    return data, who


# ------------------------------------------------------------------ when is what said

def loudness(data: np.ndarray, step: int = RATE // 100) -> np.ndarray:
    """One value for every hundredth of a second."""
    n = len(data) // step
    return np.sqrt(np.mean(data[:n * step].reshape(n, step).astype(np.float32) ** 2, axis=1)) if n else np.zeros(0, np.float32)


def pauses(data: np.ndarray, shortest: float = 0.12) -> list[tuple[float, float]]:
    """(start, end) in seconds of every quiet stretch."""
    level = loudness(data)
    if not len(level):
        return []
    quiet = level < max(60.0, float(np.percentile(level, 90)) * 0.07)
    out, begin = [], None
    for i, q in enumerate([*quiet, False]):
        if q and begin is None:
            begin = i
        elif not q and begin is not None:
            if (i - begin) / 100 >= shortest:
                out.append((begin / 100, i / 100))
            begin = None
    return out


def split(data: np.ndarray, texts: list[str]) -> list[tuple[float, float]]:
    """Which part of the recording belongs to which text. The cuts are the pauses that fit the length of the texts best."""
    total, n = len(data) / RATE, len(texts)
    if n <= 1:
        return [(0.0, total)] * n
    weights = np.cumsum([max(1, len(t)) for t in texts]) / max(1, sum(max(1, len(t)) for t in texts))
    gaps = [(a, b) for a, b in pauses(data, 0.2) if a > 0.15 and b < total - 0.1]
    cuts, last = [], 0.0
    for k in range(n - 1):
        want, room = weights[k] * total, total / n
        near = [(a, b) for a, b in gaps if (a + b) / 2 > last + 0.4 and abs((a + b) / 2 - want) < room * 0.75]
        if near:                                    # a long pause close to where the text says it should be
            a, b = max(near, key=lambda g: min(1.2, g[1] - g[0]) * 2.2 - abs((g[0] + g[1]) / 2 - want) / room)
            cut = (a + b) / 2
            gaps = [g for g in gaps if g[0] > b]
        else:
            cut = max(last + 0.4, want)
        cuts.append(cut)
        last = cut
    edges = [0.0, *cuts, total]
    return list(zip(edges[:-1], edges[1:]))


def words(data: np.ndarray, text: str, start: float, end: float) -> list[tuple[str, float, float]]:
    """(word, from, to) for a stretch of the recording: spread by length over the parts where someone speaks."""
    items = text.split()
    if not items:
        return []
    part = data[int(start * RATE):int(end * RATE)]
    level = loudness(part)
    if not len(level):
        return []
    talk = level >= max(60.0, float(np.percentile(level, 90)) * 0.07)
    pad = np.convolve(talk, np.ones(9), "same") > 0             # tiny gaps inside words still count as talking
    spoken = np.cumsum(pad) / max(1, pad.sum())
    cost = np.array([len(re.sub(r"\W", "", w)) + 1.6 + (2.2 if w[-1] in ".!?…:" else 1.0 if w[-1] in ",;" else 0) for w in items])
    edge = np.concatenate([[0], np.cumsum(cost) / cost.sum()])
    at = [start + float(np.searchsorted(spoken, min(0.9999, e))) / 100 for e in edge]
    return [(w, at[i], max(at[i] + 0.06, at[i + 1])) for i, w in enumerate(items)]
