"""The bridge between the browser (mic + speakers) and Gemini Live.

browser mic  --PCM16 16 kHz-->  LiveBridge  --realtime audio-->  Gemini
browser spk  <--PCM16 24 kHz--  LiveBridge  <--audio + tool calls-- Gemini
                                    |
                                    +--> runs your PC tools, sends results back
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from typing import Any, Awaitable, Callable

from google import genai
from google.genai import types

from . import config, memory, screenwatch, usage
from .store import JsonList
from .persona import build_system_prompt
from .safety import Confirmer
from .tools.capture_tools import LISTENING
from .tools import core_declarations, run_tool, unwrap

log = logging.getLogger("nasko.live")

SendJson = Callable[[dict], Awaitable[None]]
SendAudio = Callable[[bytes], Awaitable[None]]

MIC_RATE = 16000
MAX_RETRIES = 4


class FatalError(Exception):
    """An error that retrying will not fix (bad key, unknown model...)."""


def _is_fatal(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(s in text for s in ("api key", "api_key", "permission_denied", "unauthenticated", "not found", "invalid argument"))


WORKS = JsonList("live_model.json", keep=1)         # the model and settings that connected last time


def _model_problem(exc: Exception) -> bool:
    """This model (or how we ask for it) is the trouble, so another one may work."""
    text = str(exc).lower()
    return any(s in text for s in ("not found", "404", "not supported", "unsupported", "invalid argument", "invalid_argument", "1007", "1008", "unknown", "deprecated",
                                   "no longer", "quota", "resource_exhausted", "429")) and "api key" not in text


def _quota(exc: Exception) -> bool:
    return any(s in str(exc).lower() for s in ("quota", "resource_exhausted", "429"))


_resting: dict[str, float] = {}         # live model -> don't knock again before this, because its limit is used up


def variants() -> list[tuple[str, bool]]:
    """(model, wait for tools before talking on), best first. What worked last time goes to the front if it belongs to the wanted model."""
    out = [(m, b) for m in dict.fromkeys([config.LIVE_MODEL, *config.LIVE_FALLBACKS]) for b in (True, False)]
    last = (WORKS.all() or [{}])[-1]
    good = (last.get("model"), last.get("blocking"))
    return [good, *[v for v in out if v != good]] if good in out and good[0] == config.LIVE_MODEL else out


# "I've opened the map" without any tool having run: that is how he used to lie.
CLAIM = re.compile(r"\bI(?:'ve|’ve| have|'m| am| just)? ?(?:just |now |already |also )?(?:opened|pressed|pinned|pinged|placed|put|clicked|sent|set|saved|started|closed|turned|switched|moved|deleted|created|added|downloaded|installed|changed|fixed|tested|marked|updated|written|wrote|booked|muted|played|renamed|copied)\b"
                   r"|\b(?:отворих|натиснах|сложих|поставих|изпратих|запазих|пуснах|спрях|затворих|включих|изключих|преместих|изтрих|създадох|добавих|изтеглих|инсталирах|промених|оправих|поправих|тествах|проверих|маркирах|отбелязах|кликнах|щракнах|записах|обнових|копирах)\b", re.I)
_NOT_DONE = re.compile(r"\b(?:I haven't|I didn't|not yet|couldn't|can't|не съм|не успях|не мога|would have|if I)\b", re.I)


class LiveBridge:
    def __init__(self, send_json: SendJson, send_audio: SendAudio, confirmer: Confirmer, voice: str | None = None,
                 opening_text: str | None = None) -> None:
        self.send_json = send_json
        self.send_audio = send_audio
        self.confirmer = confirmer
        self.opening_text = opening_text
        self.voice = voice if voice in config.VOICES else config.VOICE
        self._mic: asyncio.Queue[bytes] = asyncio.Queue(maxsize=250)
        self._session: Any = None
        self._stop = asyncio.Event()
        self._resume_handle: str | None = None
        self._tool_tasks: set[asyncio.Task] = set()
        self._said: dict[str, str] = {"user": "", "nasko": ""}
        self._speaking = False
        self._acted, self._corrected = 0.0, 0.0         # when a tool last ran, when he was last reminded to be honest
        self.model = config.LIVE_MODEL

    # ----------------------------------------------------------- public API

    def push_audio(self, chunk: bytes) -> None:
        """Called for every mic frame coming from the browser."""
        if LISTENING.is_set():      # the user is dictating into another window, not talking to Nasko
            chunk = bytes(len(chunk))
        if self._mic.full():
            try:
                self._mic.get_nowait()  # drop the oldest rather than lag behind
            except asyncio.QueueEmpty:
                pass
        self._mic.put_nowait(chunk)

    async def send_text(self, text: str) -> None:
        if self._session is not None and text.strip():
            await self._session.send_realtime_input(text=text)

    async def send_frame(self, jpeg: bytes) -> None:
        """One picture of the screen, while the user lets Nasko watch."""
        if self._session is not None:
            await self._session.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))

    async def mic_paused(self) -> None:
        """The user muted: tell Gemini the audio stream paused so it flushes what it has."""
        if self._session is not None:
            try:
                await self._session.send_realtime_input(audio_stream_end=True)
            except Exception:
                pass

    def stop(self) -> None:
        self._stop.set()

    # --------------------------------------------------------------- config

    def _config(self, blocking: bool = True) -> types.LiveConnectConfig:
        decls = [{**d, "behavior": "BLOCKING"} if blocking else d for d in core_declarations()]     # BLOCKING: wait for the result, then speak
        tools: list[types.Tool] = [types.Tool(function_declarations=decls)]
        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=build_system_prompt(),
            tools=tools,
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.voice))
            ),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity=(types.StartSensitivity.START_SENSITIVITY_LOW if config.START_SENSITIVITY == "low"
                                                 else types.StartSensitivity.START_SENSITIVITY_HIGH),
                    end_of_speech_sensitivity=(types.EndSensitivity.END_SENSITIVITY_HIGH if config.END_SENSITIVITY == "high"
                                               else types.EndSensitivity.END_SENSITIVITY_LOW),
                    prefix_padding_ms=config.PREFIX_PADDING_MS,  # audio kept from just BEFORE speech starts, so first words aren't clipped
                    silence_duration_ms=config.SILENCE_MS,
                )
            ),
            # Lets conversations run longer than the default session limit.
            # Forgets old pictures of the screen sooner: every answer is charged for everything he still remembers.
            context_window_compression=types.ContextWindowCompressionConfig(trigger_tokens=config.LIVE_MEMORY, sliding_window=types.SlidingWindow(target_tokens=config.LIVE_MEMORY // 2)),
            session_resumption=types.SessionResumptionConfig(handle=self._resume_handle),
        )

    @contextlib.asynccontextmanager
    async def open(self, client: genai.Client):
        """Connect with the newest model that works. Remembers which one that was."""
        last, limited = None, False
        for model, blocking in variants():
            if _resting.get(model, 0) > time.time():
                limited = True
                continue
            if model != self.model:             # a conversation can't be carried over to another model
                self._resume_handle = None
            cm = client.aio.live.connect(model=model, config=self._config(blocking))
            try:
                session = await cm.__aenter__()
            except Exception as exc:
                last = exc
                if _quota(exc):
                    usage.limit_hit(model)
                    _resting[model] = time.time() + 900
                    limited = True
                if not _model_problem(exc):
                    raise
                log.warning("%s (%s) didn't start: %s", model, "blocking" if blocking else "async tools", str(exc)[:200])
                continue
            self.model = model
            now = (WORKS.all() or [{}])[-1]
            if (now.get("model"), now.get("blocking")) != (model, blocking):
                WORKS.save([{"id": "m", "model": model, "blocking": blocking}])
            usage.add(model)
            try:
                yield session
            finally:
                await cm.__aexit__(None, None, None)
            return
        if not limited:
            raise last or RuntimeError("No voice model is set.")
        from . import backup_voice

        self.model = backup_voice.NAME
        self._resume_handle = None
        session = backup_voice.BackupSession(self._config(), self.voice)
        await self.send_json({"type": "toast", "text": "The live voice is over its free limit. I talk on with the simple voice: a bit slower."})
        try:
            yield session
        finally:
            session.close()

    # ------------------------------------------------------------ main loop

    async def run(self) -> None:
        if not config.GEMINI_API_KEY:
            await self.send_json({"type": "error", "fatal": True,
                                  "text": "No API key. Put your Gemini key in the .env file (GEMINI_API_KEY=...) and restart."})
            return
        client = genai.Client(
            api_key=config.GEMINI_API_KEY,
            http_options=types.HttpOptions(api_version="v1beta"),
        )
        failures = 0
        await self.send_json({"type": "status", "state": "connecting"})
        while not self._stop.is_set():
            try:
                async with self.open(client) as session:
                    self._session = session
                    failures = 0
                    await self.send_json({"type": "status", "state": "listening", "model": self.model})
                    if self.opening_text:  # e.g. a timer fired while Nasko was asleep
                        await session.send_realtime_input(text=self.opening_text)
                        self.opening_text = None
                    await self._run_session(session)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if _is_fatal(exc):
                    await self.send_json({"type": "error", "fatal": True, "text": self._friendly(exc)})
                    return
                failures += 1
                if _quota(exc) and self._session is not None:
                    usage.limit_hit(self.model)
                    _resting[self.model] = time.time() + 900
                    failures = 1
                log.warning("Live session dropped: %s", exc)
                if failures > MAX_RETRIES:
                    await self.send_json({"type": "error", "fatal": True, "text": f"Lost the connection to Gemini: {exc}"})
                    return
                await self.send_json({"type": "status", "state": "connecting"})
                await self.send_json({"type": "toast", "text": f"Reconnecting ({failures}/{MAX_RETRIES})..."})
                await asyncio.sleep(min(2 * failures, 8))
            finally:
                self._session = None
        await self._cancel_tools()

    @staticmethod
    def _friendly(exc: Exception) -> str:
        text = str(exc)
        low = text.lower()
        if "api key" in low or "unauthenticated" in low or "permission_denied" in low:
            return "Gemini rejected the API key. Check GEMINI_API_KEY in your .env file."
        if "not found" in low:
            return "None of the voice models could be started. Set LIVE_MODEL in .env to one from AI Studio's model list."
        return text[:300]

    async def _run_session(self, session: Any) -> None:
        tasks = [asyncio.create_task(self._send_loop(session)), asyncio.create_task(self._receive_loop(session))]
        stopper = asyncio.create_task(self._stop.wait())
        done, pending = await asyncio.wait([*tasks, stopper], return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            if task is not stopper and task.exception():
                raise task.exception()  # type: ignore[misc]

    async def _send_loop(self, session: Any) -> None:
        while True:
            chunk = await self._mic.get()
            await session.send_realtime_input(audio=types.Blob(data=chunk, mime_type=f"audio/pcm;rate={MIC_RATE}"))

    async def _receive_loop(self, session: Any) -> None:
        idle_rounds = 0
        while True:
            got_any = False
            async for message in session.receive():
                got_any = True
                await self._handle(message)
            idle_rounds = 0 if got_any else idle_rounds + 1
            if idle_rounds > 20:
                raise ConnectionError("Gemini closed the stream.")
            await asyncio.sleep(0)

    # ------------------------------------------------------------- handlers

    async def _handle(self, msg: types.LiveServerMessage) -> None:
        if msg.session_resumption_update and msg.session_resumption_update.new_handle:
            self._resume_handle = msg.session_resumption_update.new_handle
        if msg.usage_metadata:
            usage.add(self.model, msg.usage_metadata, calls=0)
        if msg.go_away is not None:
            raise ConnectionError("Server asked us to reconnect.")

        if msg.data:  # raw audio from Nasko
            if not self._speaking:
                self._speaking = True
                await self.send_json({"type": "status", "state": "speaking"})
            await self.send_audio(msg.data)

        sc = msg.server_content
        if sc:
            if sc.interrupted:
                self._speaking = False
                await self.send_json({"type": "interrupted"})
                await self._flush_said("nasko")
            if sc.input_transcription and sc.input_transcription.text:
                await self._partial("user", sc.input_transcription.text)
            if sc.output_transcription and sc.output_transcription.text:
                await self._partial("nasko", sc.output_transcription.text)
            if sc.turn_complete:
                self._speaking = False
                spoken = self._said["nasko"]
                await self._flush_said("user")
                await self._flush_said("nasko")
                await self._honest(spoken)
                await self.send_json({"type": "turn_end"})
                await self.send_json({"type": "status", "state": "listening"})

        if msg.tool_call and msg.tool_call.function_calls:
            task = asyncio.create_task(self._handle_tool_call(msg.tool_call.function_calls))
            self._tool_tasks.add(task)
            task.add_done_callback(self._tool_tasks.discard)

    async def _honest(self, spoken: str) -> None:
        """He says he did something, but no tool ran: make him do it or take it back."""
        now = time.time()
        if self._tool_tasks or now - self._acted < 45 or now - self._corrected < 40 or not CLAIM.search(spoken) or _NOT_DONE.search(spoken):
            return
        self._corrected = now
        log.warning("claimed without a tool: %s", spoken[:160])
        await self.send_text(f'[System] You just told {config.USER_NAME}: "{spoken.strip()[:200]}". But no tool has run, so nothing was done. Do it now with a tool if you have one. If you have none for it (for example steering or marking something inside a game), '
                             "say in one short sentence that you didn't really do it and what they can press themselves. Don't mention this message.")

    async def _partial(self, role: str, text: str) -> None:
        if role == "user" and not self._said["user"]:       # he starts talking: show Nasko what is on screen right now
            screenwatch.look_now()
        self._said[role] += text
        await self.send_json({"type": "transcript", "role": role, "text": text})

    async def _flush_said(self, role: str) -> None:
        text, self._said[role] = self._said[role], ""
        if text.strip():
            memory.log_turn(role, text)

    async def _handle_tool_call(self, calls: list[types.FunctionCall]) -> None:
        await self.send_json({"type": "status", "state": "thinking"})

        async def one(fc: types.FunctionCall) -> types.FunctionResponse:
            name, args = unwrap(fc.name or "", dict(fc.args or {}))
            await self.send_json({"type": "tool", "id": fc.id, "name": name, "args": args, "status": "running"})
            result = await run_tool(name, args, self.confirmer.ask)
            self._acted = time.time()
            ok = "error" not in result
            summary = str(result.get("error") or next(iter(result.values()), ""))[:220]
            await self.send_json({"type": "tool", "id": fc.id, "name": name, "status": "done" if ok else "error", "result": summary})
            return types.FunctionResponse(id=fc.id, name=fc.name, response=result)

        responses = await asyncio.gather(*(one(fc) for fc in calls))
        if self._session is not None:
            await self._session.send_tool_response(function_responses=list(responses))

    async def _cancel_tools(self) -> None:
        for task in list(self._tool_tasks):
            task.cancel()
        await asyncio.gather(*self._tool_tasks, return_exceptions=True)
        self.confirmer.deny_all()