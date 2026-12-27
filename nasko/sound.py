"""What the PC is playing right now (its speaker output), as a short rolling memory. Used for clips and live captions."""
from __future__ import annotations

import threading
import time
from collections import deque

from . import config


class Loopback:
    """Keeps the last `seconds` of the PC's own sound as 16-bit samples, with the time each piece was heard."""

    def __init__(self, rate: int, channels: int, seconds: int) -> None:
        self.rate, self.channels, self.keep = rate, channels, seconds
        self.parts: deque = deque()                 # (end time, numpy int16 frames x channels)
        self.error = ""
        self._stop, self._lock = threading.Event(), threading.Lock()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        try:
            if config.IS_WINDOWS:
                import ctypes

                ctypes.windll.ole32.CoInitializeEx(None, 0)  # type: ignore[attr-defined]
            import numpy as np
            import soundcard as sc

            mic = sc.get_microphone(id=str(sc.default_speaker().name), include_loopback=True)
            block = self.rate // 5
            with mic.recorder(samplerate=self.rate, channels=self.channels, blocksize=block) as rec:
                while not self._stop.is_set():
                    data = (np.clip(rec.record(numframes=block), -1, 1) * 32767).astype("<i2")
                    now = time.time()
                    with self._lock:
                        self.parts.append((now, data))
                        while self.parts and self.parts[0][0] < now - self.keep:
                            self.parts.popleft()
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"

    def between(self, start: float, end: float):
        """Samples for that stretch of time; silence where nothing was heard."""
        import numpy as np

        out = np.zeros((max(0, round((end - start) * self.rate)), self.channels), dtype="<i2")
        with self._lock:
            parts = list(self.parts)
        for at, data in parts:
            pos = round((at - start) * self.rate) - len(data)
            a, b = max(0, pos), min(len(out), pos + len(data))
            if b > a:
                out[a:b] = data[a - pos:b - pos]
        return out

    def stop(self) -> None:
        self._stop.set()


def wav_bytes(samples, rate: int) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(samples.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return buf.getvalue()
