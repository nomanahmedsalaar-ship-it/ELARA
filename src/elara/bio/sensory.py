"""SENSORY cell — voice perception for the ELARA colony (Phase 11).

The SensoryCell is the colony's voice/perception organ (``kind="sensory"``).
It owns the three stages of the voice pipeline and speaks the same
WebSocket protocol as the standalone Hermes voice server:

  - STT:  faster-whisper (small, int8, CPU) — PCM16 16 kHz mono -> text
  - TTS:  Edge TTS (en / ur voices) via ffmpeg -> PCM16 16 kHz mono
  - Gateway: POST /v1/runs (Bearer) -> SSE message.delta stream -> text

Pipeline code is **reused**, not duplicated: at runtime the cell imports
the live voice server module (``C:/HermesDesktop/server/voice_server.py``)
and borrows its ``transcribe()``, ``tts_stream_chunks()``, and
``run_gateway()``. If the server module is not importable, the cell falls
back to local implementations using the same libraries (faster-whisper,
edge_tts + ffmpeg, aiohttp SSE client) with identical behaviour.

Components
----------
STTOrganelle
    Owns the speech-to-text pipeline (lazy model load, PCM16 -> text).
TTSAganelle
    Owns the text-to-speech pipeline (Edge TTS -> PCM16 chunks).
VoiceSession
    The WebSocket voice protocol: JSON text frames for control/events
    (start / stop / barge_in / voice / ping / health) and binary frames
    for audio. Server-side handler semantics match voice_server.py.
SensoryCell
    BioCell subclass (kind="sensory") wiring the organelles to the
    CellOrchestrator, ImmuneSystem, EnergyBudget, MorphogenesisEngine
    and the cell communication bus.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import math
import os
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable

from elara.bio.cell import BioCell, CellKind, CellRegistry, CellState
from elara.bio.energy import EnergyBudget
from elara.bio.immune import ImmuneSystem
from elara.bio.morphogenesis import MorphogenesisEngine
from elara.bio.organelle import CommunicationOrganelle, Organelle


# ===========================================================================
# Voice pipeline configuration (mirrors voice_server.py defaults)
# ===========================================================================

SAMPLE_RATE = 16000
CHUNK_BYTES = 960  # 30 ms of 16-bit mono 16 kHz audio

GATEWAY = os.environ.get("HERMES_VOICE_GATEWAY", "http://192.168.1.3:8642")
RUNS_URL = GATEWAY + "/v1/runs"
EVENTS_URL = GATEWAY + "/v1/runs/{run_id}/events"

#: Default location of the live Hermes voice server (source of reused code).
DEFAULT_VOICE_SERVER_PATH = r"C:\HermesDesktop\server\voice_server.py"

VOICES: dict[str, str] = {
    "en": "en-US-ChristopherNeural",   # default English voice
    "ur-asad": "ur-PK-AsadNeural",      # Urdu (Pakistan) male
    "ur-gul": "ur-PK-GulNeural",        # Urdu (Pakistan) female
}
DEFAULT_VOICE = "en"

MAX_RECORDING_SECONDS = 15
MIN_UTTERANCE_SECONDS = 0.15

WHISPER_MODEL = "small"
WHISPER_COMPUTE = "int8"
MODEL_DIR = r"C:\hermesremote\voice_server\models"
FFMPEG = (
    r"C:\Users\skull\AppData\Local\hermes\tools\ffmpeg-9.0.1-win32-x64\bin\ffmpeg.exe"
)


def _api_key() -> str:
    return os.environ.get(
        "HERMES_API_KEY",
        "25f5e56dd1cbfb6422db0ef2410c1f422b15f6dd9bed0d0104f1be8020430197",
    )


# ===========================================================================
# Voice server module reuse (real code, lazy-loaded once)
# ===========================================================================

_voice_server_cache: dict[str, Any] | None = None


def load_voice_server_module(
    path: str | None = None,
) -> dict[str, Any] | None:
    """Import the live voice server module for code reuse.

    Loads ``voice_server.py`` (default: the Hermes Desktop server) as a
    standalone module. Returns the module namespace, or None if the file
    is missing or fails to import (e.g. in a test environment).

    The result is cached: the module (and therefore the whisper model
    global inside it) is loaded at most once per process.
    """
    global _voice_server_cache
    if _voice_server_cache is not None:
        return _voice_server_cache
    target = Path(path or DEFAULT_VOICE_SERVER_PATH)
    if not target.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("elara_voice_server", target)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        # Register before exec so the module can import itself recursively
        sys.modules.setdefault("elara_voice_server", mod)
        spec.loader.exec_module(mod)
        _voice_server_cache = vars(mod)
    except Exception:
        _voice_server_cache = {}
    return _voice_server_cache or None


# ===========================================================================
# Audio helpers (same maths as voice_server.py RMS silence detector)
# ===========================================================================

RMS_SILENCE_THRESHOLD = 80    # RMS below this = silence (16-bit PCM)
RMS_SPEECH_THRESHOLD = 120    # RMS above this = speech detected


def rms_of_bytes(pcm: bytes) -> float:
    """Compute the RMS energy of 16-bit little-endian PCM bytes."""
    if len(pcm) < 2:
        return 0.0
    sum_sq = 0.0
    count = 0
    for i in range(0, len(pcm) - 1, 2):
        val = int.from_bytes(pcm[i:i + 2], byteorder="little", signed=True)
        sum_sq += val * val
        count += 1
    if count == 0:
        return 0.0
    return math.sqrt(sum_sq / count)


def has_speech(pcm: bytes) -> bool:
    """Whether the buffer contains any speech-energy windows."""
    if not pcm:
        return False
    return rms_of_bytes(pcm) > 0.0 and any(
        rms_of_bytes(pcm[i:i + CHUNK_BYTES]) >= RMS_SILENCE_THRESHOLD
        for i in range(0, max(1, len(pcm) - CHUNK_BYTES + 1), CHUNK_BYTES)
    )


def sentence_chunks(text: str, limit: int = 320) -> list[str]:
    """Split a reply into speakable chunks on sentence boundaries.

    Same algorithm as ``voice_server.sentence_chunks``.
    """
    import re

    parts = re.split(r"(?<=[.!?。\n])\s+", text)
    chunks: list[str] = []
    cur = ""
    for p in parts:
        if len(cur) + len(p) > limit and cur:
            chunks.append(cur.strip())
            cur = p
        else:
            cur = (cur + " " + p).strip()
    if cur:
        chunks.append(cur)
    return [c for c in chunks if c]


# ===========================================================================
# STT — faster-whisper pipeline (lazy-loaded model)
# ===========================================================================

_whisper_model_cache: Any = None


def _get_whisper(model_dir: str | None = None):
    """Lazily load (and cache) the faster-whisper model."""
    global _whisper_model_cache
    if _whisper_model_cache is None:
        from faster_whisper import WhisperModel

        _whisper_model_cache = WhisperModel(
            WHISPER_MODEL,
            device="cpu",
            compute_type=WHISPER_COMPUTE,
            download_root=model_dir or MODEL_DIR,
        )
    return _whisper_model_cache


def transcribe(pcm: bytes) -> str:
    """Transcribe 16 kHz 16-bit mono PCM to text (faster-whisper, int8).

    Real implementation — mirrors ``voice_server.transcribe`` exactly.
    """
    model = _get_whisper()
    import numpy as np

    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    segments, _info = model.transcribe(audio, beam_size=1, vad_filter=False)
    return " ".join(s.text.strip() for s in segments).strip()


# ===========================================================================
# TTS — Edge TTS -> ffmpeg -> 16 kHz PCM chunks
# ===========================================================================

async def tts_stream_chunks(
    text: str,
    voice_name: str,
    cancel: asyncio.Event,
) -> AsyncIterator[bytes]:
    """Yield PCM16 16 kHz mono chunks for *text* (Edge TTS via ffmpeg).

    Real implementation — mirrors ``voice_server.tts_stream_chunks``.
    """
    import edge_tts

    voice = VOICES.get(voice_name, VOICES[DEFAULT_VOICE])
    communicate = edge_tts.Communicate(text, voice)

    mp3_pipe = await asyncio.create_subprocess_exec(
        FFMPEG,
        "-hide_banner", "-loglevel", "error",
        "-y", "-f", "mp3", "-i", "pipe:0",
        "-ar", str(SAMPLE_RATE), "-ac", "1", "-sample_fmt", "s16",
        "-f", "s16le", "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stdin=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    async def pump_mp3():
        try:
            async for chunk in communicate.stream():
                if cancel.is_set():
                    return
                if chunk.get("type") == "audio":
                    mp3_pipe.stdin.write(chunk["data"])
                    await mp3_pipe.stdin.drain()
        except Exception:
            pass
        finally:
            try:
                mp3_pipe.stdin.close()
            except Exception:
                pass

    async def pump_pcm():
        try:
            while True:
                if cancel.is_set():
                    mp3_pipe.kill()
                    break
                pcm = await mp3_pipe.stdout.read(4096)
                if not pcm:
                    break
                yield pcm
        finally:
            try:
                await asyncio.wait_for(mp3_pipe.wait(), timeout=10)
            except asyncio.TimeoutError:
                mp3_pipe.kill()

    pump_task = asyncio.create_task(pump_mp3())
    try:
        async for pcm in pump_pcm():
            yield pcm
    finally:
        pump_task.cancel()
        try:
            await pump_task
        except asyncio.CancelledError:
            pass


# ===========================================================================
# Gateway — POST run -> consume SSE deltas
# ===========================================================================

async def run_gateway(prompt: str, on_delta) -> str:
    """Start a gateway run, stream ``message.delta`` to *on_delta*.

    Real implementation — mirrors ``voice_server.run_gateway``.
    """
    import aiohttp

    headers = {
        "Authorization": f"Bearer {_api_key()}",
        "Content-Type": "application/json",
    }
    full: list[str] = []
    timeout = aiohttp.ClientTimeout(total=300, sock_read=120)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
            RUNS_URL, json={"input": prompt, "stream": True}, headers=headers
        ) as resp:
            if resp.status != 202:
                body = await resp.text()
                raise RuntimeError(f"gateway POST {resp.status}: {body[:300]}")
            run_data = await resp.json()
        run_id = run_data["run_id"]
        async with session.get(
            EVENTS_URL.format(run_id=run_id), headers=headers
        ) as resp:
            if resp.status != 200:
                raise RuntimeError(
                    f"gateway SSE {resp.status}: {(await resp.text())[:300]}"
                )
            buf_event = None
            async for raw in resp.content:
                line = raw.decode("utf-8", "replace").strip()
                if line.startswith("event:"):
                    buf_event = line[6:].strip()
                elif line.startswith("data:"):
                    payload = line[5:].strip()
                    try:
                        ev = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    etype = ev.get("event") or buf_event
                    if etype == "message.delta":
                        d = ev.get("delta", "")
                        full.append(d)
                        await on_delta(d)
                    elif etype == "run.completed":
                        out = ev.get("output")
                        if out and not "".join(full).strip():
                            full.append(out)
                        break
                    elif etype == "run.failed":
                        raise RuntimeError(f"run.failed: {json.dumps(ev)[:300]}")
    return "".join(full).strip()


# ===========================================================================
# Organelles
# ===========================================================================

TranscribeFn = Callable[[bytes], str]
TTSShunkFn = Callable[[str, str, asyncio.Event], AsyncIterator[bytes]]
GatewayFn = Callable[[str, Callable[[str], Awaitable[None]]], Awaitable[str]]


@dataclass
class STTOrganelle(Organelle):
    """Speech-to-text organelle.

    Owns the faster-whisper pipeline. The transcribe callable is
    resolved lazily: prefer the live voice server's ``transcribe``
    (reuse, single model instance across the machine) and fall back
    to the local :func:`transcribe` if the server module is absent.
    """

    kind: str = "stt"
    transcribe_fn: TranscribeFn | None = field(default=None, repr=False)
    server_path: str | None = field(default=None, repr=False)

    def _resolve_fn(self) -> TranscribeFn:
        if self.transcribe_fn is None:
            server = load_voice_server_module(self.server_path)
            if server is not None and callable(server.get("transcribe")):
                self.transcribe_fn = server["transcribe"]
            else:
                self.transcribe_fn = transcribe
        return self.transcribe_fn

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "transcribe")
        if action == "transcribe":
            pcm = payload.get("pcm", b"")
            if len(pcm) < SAMPLE_RATE * 2 * MIN_UTTERANCE_SECONDS:
                self._adjust_workload(0.05)
                return {"status": "error", "error": "audio too short", "text": ""}
            self._adjust_workload(0.3)
            t0 = time.time()
            try:
                text = self._resolve_fn()(pcm)
            except Exception as exc:
                return {"status": "error", "error": str(exc), "text": ""}
            return {
                "status": "ok" if text else "no_speech",
                "text": text,
                "stt_ms": int((time.time() - t0) * 1000),
            }
        if action == "status":
            return {
                "status": "ok",
                "model": WHISPER_MODEL,
                "compute": WHISPER_COMPUTE,
            }
        return {"status": "unknown_action", "action": action}


@dataclass
class TTSAganelle(Organelle):
    """Text-to-speech organelle (Edge TTS -> 16 kHz PCM16 chunks).

    The stream callable is resolved lazily from the live voice server
    first, then the local :func:`tts_stream_chunks`.
    """

    kind: str = "tts"
    stream_fn: TTSShunkFn | None = field(default=None, repr=False)
    server_path: str | None = field(default=None, repr=False)

    def _resolve_fn(self) -> TTSShunkFn:
        if self.stream_fn is None:
            server = load_voice_server_module(self.server_path)
            if server is not None and callable(server.get("tts_stream_chunks")):
                self.stream_fn = server["tts_stream_chunks"]
            else:
                self.stream_fn = tts_stream_chunks
        return self.stream_fn

    async def stream(
        self,
        text: str,
        voice: str = DEFAULT_VOICE,
        cancel: asyncio.Event | None = None,
    ) -> AsyncIterator[bytes]:
        """Yield PCM16 16 kHz mono audio chunks for *text*."""
        if not text.strip():
            return
        self._adjust_workload(0.2)
        cancel = cancel or asyncio.Event()
        stream_fn = self._resolve_fn()
        async for chunk in stream_fn(text, voice, cancel):
            yield chunk

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "status")
        if action == "voices":
            return {"status": "ok", "voices": dict(VOICES),
                    "default": DEFAULT_VOICE}
        if action == "status":
            return {"status": "ok", "default_voice": DEFAULT_VOICE}
        return {"status": "unknown_action", "action": action}


@dataclass
class NucleusOrganelle(Organelle):
    """Identity/coordination organelle (cell identity + session config)."""

    kind: str = "nucleus"
    voice: str = DEFAULT_VOICE

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "identity")
        if action == "identity":
            return {
                "status": "ok",
                "cell_id": self.metadata.get("cell_id", ""),
                "cell_name": self.metadata.get("cell_name", ""),
                "kind": self.metadata.get("cell_kind", "sensory"),
            }
        if action == "set_voice":
            voice = payload.get("voice", DEFAULT_VOICE)
            if voice not in VOICES:
                return {"status": "error",
                        "error": f"unknown voice: {voice}"}
            self.voice = voice
            self._adjust_workload(0.02)
            return {"status": "ok", "voice": voice,
                    "voice_id": VOICES[voice]}
        if action == "get_voice":
            return {"status": "ok", "voice": self.voice,
                    "voice_id": VOICES[self.voice]}
        return {"status": "unknown_action", "action": action}


# ===========================================================================
# VoiceSession — the WebSocket voice protocol (voice_server.py semantics)
# ===========================================================================

class VoiceSession:
    """Server-side handler for one voice client connection.

    Implements the exact protocol of ``voice_server.handler``:

    Inbound (client -> cell):
      - binary frames: PCM16 16 kHz mono audio (only buffered while recording)
      - JSON text frames:
          {"type": "start"}                 begin a recording buffer
          {"type": "stop"}                  end recording -> run pipeline
          {"type": "barge_in"}              cancel TTS playback in flight
          {"type": "voice", "voice": "en"}  switch TTS voice
          {"type": "ping"}                  liveness probe
          {"type": "health"}                health probe

    Outbound (cell -> client):
      - JSON text frames:
          {"type": "status", "state": recording|stt|thinking|tts|idle|voice}
          {"type": "transcript", "text": ..., "stt_ms": ...}
          {"type": "reply_delta", "delta": ...}   live agent text deltas
          {"type": "reply_done", "text": ...}     full reply text
          {"type": "audio_done", "cancelled": ..., "audio_bytes": ...}
          {"type": "error", "message": ...}
          {"type": "pong"} / {"type": "health", "ok": ..., ...}
      - binary frames: PCM16 16 kHz mono TTS audio, streamed as produced

    The session receives an *async iterator* of inbound messages (what
    ``async for message in websocket`` yields) and an *async send*
    coroutine used for outbound JSON and binary frames. This keeps the
    protocol logic transport-agnostic: it runs unchanged on a real
    ``websockets`` connection or on a test double.
    """

    def __init__(
        self,
        session_id: str,
        stt_organelle: STTOrganelle,
        tts_organelle: TTSAganelle,
        gateway_fn: GatewayFn | None = None,
        immune: ImmuneSystem | None = None,
        energy_budget: EnergyBudget | None = None,
        cell_id: str = "",
    ) -> None:
        self.session_id = session_id
        self.stt = stt_organelle
        self.tts = tts_organelle
        self.cell_id = cell_id or f"sensory_{session_id}"
        self._gateway_fn = gateway_fn
        self._immune = immune
        self._energy = energy_budget

        self.recording = False
        self.voice = DEFAULT_VOICE
        self.rec_buf = bytearray()
        self.cancel_event = asyncio.Event()
        self._job_task: asyncio.Task | None = None
        self.transcript: str = ""
        self.reply: str = ""
        self.state = "idle"
        self.outbound: list[Any] = []

    # ------------------------------------------------------------------ send
    async def send_json(self, obj: dict[str, Any]) -> None:
        """Outbound JSON text frame (logged into ``outbound``)."""
        if obj.get("type") == "status" and "state" in obj:
            self.state = obj["state"]
        self.outbound.append(("json", obj))
        if self._on_send_json is not None:
            await self._on_send_json(obj)

    async def send_audio(self, pcm: bytes) -> None:
        """Outbound binary PCM16 frame."""
        self.outbound.append(("audio", pcm))
        if self._on_send_audio is not None:
            await self._on_send_audio(pcm)

    # Transport hooks — set by SensoryCell when attaching a websocket.
    _on_send_json: Callable[[dict[str, Any]], Awaitable[None]] | None = None
    _on_send_audio: Callable[[bytes], Awaitable[None]] | None = None

    # ------------------------------------------------------------------ energy
    def _energy_cost(self, pcm_len: int) -> float:
        """Energy cost of an utterance, scaled by audio duration."""
        seconds = pcm_len / (SAMPLE_RATE * 2)
        return max(0.1, min(seconds, MAX_RECORDING_SECONDS) * 0.5)

    # ------------------------------------------------------------------ control
    def set_voice(self, voice_name: str) -> str:
        """Switch the TTS voice; falls back to the default voice."""
        if voice_name in VOICES:
            self.voice = voice_name
        else:
            self.voice = DEFAULT_VOICE
        return self.voice

    def barge_in(self) -> None:
        """Cancel any TTS playback in flight (client interrupted)."""
        self.cancel_event.set()
        if self._job_task is not None and not self._job_task.done():
            self._job_task.cancel()

    # ------------------------------------------------------------------ pipeline
    async def _utterance_job(self, continue_recording: bool = False) -> None:
        """STT -> gateway -> TTS for one buffered utterance."""
        pcm = bytes(self.rec_buf)
        self.rec_buf.clear()
        self.recording = False
        if len(pcm) < SAMPLE_RATE * 2 * MIN_UTTERANCE_SECONDS:
            await self.send_json({"type": "status", "state": "idle",
                                  "note": "audio too short"})
            if continue_recording:
                self.recording = True
            return

        cost = self._energy_cost(len(pcm))
        if self._energy is not None:
            if not self._energy.allocate(self.cell_id, cost):
                await self.send_json({"type": "error",
                                      "message": "energy budget exhausted"})
                return

        try:
            # ---- STT ----
            await self.send_json({"type": "status", "state": "stt"})
            stt_result = await asyncio.to_thread(
                self.stt.process, {"action": "transcribe", "pcm": pcm}
            )
            text = stt_result.get("text", "")
            if not text:
                await self.send_json({"type": "status", "state": "idle",
                                      "note": "no speech detected"})
                if continue_recording:
                    self.recording = True
                return

            self.transcript = text
            await self.send_json({
                "type": "transcript",
                "text": text,
                "stt_ms": stt_result.get("stt_ms", 0),
            })

            # ---- Gateway (thinking) ----
            await self.send_json({"type": "status", "state": "thinking"})

            async def on_delta(d: str) -> None:
                await self.send_json({"type": "reply_delta", "delta": d})

            reply = await self._run_gateway(text, on_delta)
            if not reply:
                await self.send_json({"type": "status", "state": "idle",
                                      "note": "empty reply"})
                return
            self.reply = reply
            await self.send_json({"type": "reply_done", "text": reply})

            # ---- TTS ----
            self.cancel_event.clear()
            await self.send_json({
                "type": "status", "state": "tts",
                "voice": VOICES.get(self.voice, VOICES[DEFAULT_VOICE]),
            })
            audio_bytes = 0
            for chunk_text in sentence_chunks(reply):
                if self.cancel_event.is_set():
                    break
                async for pcm_chunk in self.tts.stream(
                    chunk_text, self.voice, self.cancel_event
                ):
                    if self.cancel_event.is_set():
                        break
                    await self.send_audio(pcm_chunk)
                    audio_bytes += len(pcm_chunk)
            cancelled = self.cancel_event.is_set()
            await self.send_json({
                "type": "audio_done",
                "cancelled": cancelled,
                "audio_bytes": audio_bytes,
            })
            await self.send_json({"type": "status", "state": "idle"})
            if self._immune is not None:
                self._immune.record_message(self.cell_id, is_error=cancelled)
            if continue_recording:
                self.recording = True
        except asyncio.CancelledError:
            # barge-in killed the job mid-flight
            raise
        except Exception as exc:
            if self._immune is not None:
                self._immune.record_message(self.cell_id, is_error=True)
            try:
                await self.send_json({"type": "error", "message": str(exc)})
                await self.send_json({"type": "status", "state": "idle"})
            except Exception:
                pass
        finally:
            if self._energy is not None:
                self._energy.release(self.cell_id, cost)
            if self._job_task is not None and self._job_task.done():
                self._job_task = None

    async def _run_gateway(self, text: str, on_delta) -> str:
        fn = self._gateway_fn or run_gateway
        return await fn(text, on_delta)

    # ------------------------------------------------------------------ protocol
    async def handle_message(self, message: Any) -> None:
        """Handle one inbound frame (binary PCM or JSON control)."""
        if isinstance(message, (bytes, bytearray)):
            if not self.recording:
                return
            self.rec_buf.extend(message)
            if len(self.rec_buf) > SAMPLE_RATE * 2 * MAX_RECORDING_SECONDS:
                self.recording = False
                await self.send_json({"type": "status", "state": "idle",
                                      "note": "max recording length"})
                if len(self.rec_buf) > SAMPLE_RATE * 2 * 0.5:
                    self._job_task = asyncio.create_task(
                        self._utterance_job())
                else:
                    self.rec_buf.clear()
            return

        try:
            msg = json.loads(message)
        except (json.JSONDecodeError, TypeError):
            return
        mtype = msg.get("type")
        if mtype == "start":
            self.rec_buf.clear()
            self.recording = True
            self.barge_in()  # new utterance preempts any in-flight TTS
            await self.send_json({"type": "status", "state": "recording"})
        elif mtype == "stop":
            if not self.recording:
                return
            self.recording = False
            self._job_task = asyncio.create_task(self._utterance_job())
        elif mtype == "barge_in":
            self.barge_in()
        elif mtype == "voice":
            voice = self.set_voice(msg.get("voice", DEFAULT_VOICE))
            await self.send_json({"type": "status", "state": "voice",
                                  "voice": voice})
        elif mtype == "ping":
            await self.send_json({"type": "pong"})
        elif mtype == "health":
            await self.send_json({
                "type": "health", "ok": True,
                "gateway": GATEWAY, "model": WHISPER_MODEL,
            })
        # unknown types are ignored, same as voice_server.py

    async def serve(self, incoming: AsyncIterator[Any]) -> None:
        """Run the protocol over an inbound message stream.

        *incoming* yields raw frames exactly like
        ``async for message in websocket`` (str/bytes).
        """
        try:
            async for message in incoming:
                await self.handle_message(message)
        finally:
            # Do NOT cancel the background job here — allow it to complete
            # naturally so callers can inspect session state (transcript,
            # reply, audio_done) after serve() returns.
            pass

    # ------------------------------------------------------------------ snapshot
    def snapshot(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "state": self.state,
            "recording": self.recording,
            "voice": self.voice,
            "buffered_bytes": len(self.rec_buf),
            "transcript": self.transcript,
            "reply": self.reply,
        }


# ===========================================================================
# SensoryCell
# ===========================================================================

class SensoryCell(BioCell):
    """Voice perception cell for the ELARA colony.

    Extends BioCell (kind="sensory") with STT and TTS organelles, the
    voice WebSocket protocol (:class:`VoiceSession`), and full colony
    wiring: CellRegistry, CellOrchestrator capability routing,
    ImmuneSystem reporting, EnergyBudget consumption, and scaling
    requests through the MorphogenesisEngine.

    Parameters
    ----------
    cell_id:
        Unique cell identifier (auto-generated if not provided).
    name:
        Display name.
    stt / tts:
        Pre-configured organelles (created if None).
    gateway_fn:
        Gateway callable ``async (text, on_delta) -> str``. Defaults
        to the real :func:`run_gateway` (injected in tests).
    immune / energy_budget / morphogenesis:
        Colony subsystems (all optional).
    energy_priority:
        Priority for the energy allocation (higher survives pressure).
    comm_bus:
        Optional ``CellCommunicationBus`` for inter-cell messaging.
    """

    def __init__(
        self,
        cell_id: str | None = None,
        name: str = "sensory",
        stt: STTOrganelle | None = None,
        tts: TTSAganelle | None = None,
        gateway_fn: GatewayFn | None = None,
        immune: ImmuneSystem | None = None,
        energy_budget: EnergyBudget | None = None,
        morphogenesis: MorphogenesisEngine | None = None,
        energy_priority: int = 6,
        comm_bus: Any | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        cid = cell_id or f"sensory_{uuid.uuid4().hex[:8]}"
        super().__init__(
            id=cid,
            name=name,
            kind=CellKind.SENSORY.value,
            metadata=metadata or {},
        )

        self._stt = stt or STTOrganelle(id=f"{cid}_stt", name="stt_organelle")
        self._tts = tts or TTSAganelle(id=f"{cid}_tts", name="tts_organelle")
        self._nucleus = NucleusOrganelle(
            id=f"{cid}_nucleus",
            name="nucleus_organelle",
            metadata={
                "cell_id": cid,
                "cell_name": name,
                "cell_kind": CellKind.SENSORY.value,
            },
        )
        self._comm = CommunicationOrganelle(
            id=f"{cid}_comm", name="comm_organelle"
        )
        for org in (self._nucleus, self._stt, self._tts, self._comm):
            self.add_organelle(org)

        self._gateway_fn = gateway_fn
        self._immune = immune
        self._energy = energy_budget
        self._morphogenesis = morphogenesis
        self._energy_priority = energy_priority
        self._comm_bus = comm_bus

        self._sessions: dict[str, VoiceSession] = {}
        self._perception_log: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ properties
    @property
    def stt(self) -> STTOrganelle:
        return self._stt

    @property
    def tts(self) -> TTSAganelle:
        return self._tts

    @property
    def nucleus(self) -> NucleusOrganelle:
        return self._nucleus

    @property
    def perception_log(self) -> list[dict[str, Any]]:
        return list(self._perception_log)

    # ------------------------------------------------------------------ registration
    def register_with_colony(
        self,
        registry: CellRegistry | None = None,
        orchestrator: Any | None = None,
    ) -> None:
        """Register the cell with the colony registry / orchestrator."""
        if orchestrator is not None:
            orchestrator.register_cell(self)
            registry = getattr(orchestrator, "registry", None)
        if registry is not None:
            registry.register(self)
        if self._energy is not None:
            self._energy.register(self.id, priority=self._energy_priority)
        if self._comm_bus is not None:
            from elara.bio.cell import get_capabilities_for_cell_kind

            self._comm_bus.register_cell(
                self.id,
                get_capabilities_for_cell_kind(CellKind.SENSORY),
            )

    def startup(self) -> None:
        """Activate + register (idempotent)."""
        if self.state is not CellState.ACTIVE:
            self.activate()
        self.register_with_colony()

    # ------------------------------------------------------------------ sessions
    def open_session(
        self,
        session_id: str | None = None,
        on_send_json: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        on_send_audio: Callable[[bytes], Awaitable[None]] | None = None,
    ) -> VoiceSession:
        """Open a voice session (one per connected client)."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot open sessions on a deceased cell")
        sid = session_id or f"sess_{uuid.uuid4().hex[:8]}"
        session = VoiceSession(
            session_id=sid,
            stt_organelle=self._stt,
            tts_organelle=self._tts,
            gateway_fn=self._gateway_fn,
            immune=self._immune,
            energy_budget=self._energy,
            cell_id=self.id,
        )
        if on_send_json is not None:
            session._on_send_json = on_send_json
        if on_send_audio is not None:
            session._on_send_audio = on_send_audio
        self._sessions[sid] = session
        return session

    def close_session(self, session_id: str) -> bool:
        self._sessions.pop(session_id, None)
        return True

    def list_sessions(self) -> dict[str, VoiceSession]:
        return dict(self._sessions)

    # ------------------------------------------------------------------ perception
    async def listen(self, session_id: str, pcm: bytes) -> dict[str, Any]:
        """Drive one full voice turn over a session (protocol frames).

        Sends ``start``, the audio frames (CHUNK_BYTES-sized), ``stop``,
        then waits for the utterance job to finish and returns the
        outcome: transcript + agent reply + audio byte count.
        """
        session = self._sessions.get(session_id)
        if session is None:
            return {"status": "error", "error": f"unknown session: {session_id}"}
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot perceive on a deceased cell")

        await session.handle_message(json.dumps({"type": "start"}))
        for i in range(0, len(pcm), CHUNK_BYTES):
            await session.handle_message(pcm[i:i + CHUNK_BYTES])
        await session.handle_message(json.dumps({"type": "stop"}))

        # Wait for the utterance job to settle (poll job completion).
        deadline = time.time() + 60.0
        while session._job_task is not None and not session._job_task.done():
            if time.time() > deadline:
                return {"status": "error", "error": "utterance timeout"}
            await asyncio.sleep(0.01)
        if session._job_task is not None and not session._job_task.done():
            session._job_task.cancel()

        self._record_perception(session)
        if self._immune is not None:
            self._immune.record_message(self.id, is_error=not session.reply and not session.transcript)

        return {
            "status": "ok" if session.transcript else "no_speech",
            "transcript": session.transcript,
            "reply": session.reply,
            "session": session.snapshot(),
        }

    def _record_perception(self, session: VoiceSession) -> None:
        entry = {
            "session_id": session.session_id,
            "transcript": session.transcript,
            "reply": session.reply,
            "voice": session.voice,
            "timestamp": time.time(),
        }
        self._perception_log.append(entry)
        if len(self._perception_log) > 100:
            self._perception_log.pop(0)
        # Broadcast the perception to the colony (e.g. Cortex consumes
        # voice_input to feed Scout/Artisan/Creator/Hippocampus).
        if self._comm is not None:
            self._comm.outgoing.append({
                "to": "colony",
                "capability": "voice_input",
                "payload": entry,
            })

    # ------------------------------------------------------------------ speech
    async def speak(
        self,
        text: str,
        voice: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """Speak *text* via TTS; streams PCM over the session if given.

        Returns the reply metadata plus total audio bytes.
        """
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot speak on a deceased cell")
        if not text.strip():
            return {"status": "error", "error": "no text to speak"}
        voice = voice or self._nucleus.voice
        cancel = asyncio.Event()
        t0 = time.time()
        audio_bytes = 0

        session = self._sessions.get(session_id) if session_id else None
        if session is not None:
            await session.send_json({"type": "status", "state": "tts",
                                     "voice": VOICES.get(voice, VOICES[DEFAULT_VOICE])})
        try:
            async for chunk in self._tts.stream(text, voice, cancel):
                if session is not None:
                    await session.send_audio(chunk)
                audio_bytes += len(chunk)
        except Exception as exc:
            if self._immune is not None:
                self._immune.record_message(self.id, is_error=True)
            return {"status": "error", "error": str(exc)}

        if session is not None:
            await session.send_json({
                "type": "audio_done", "cancelled": cancel.is_set(),
                "audio_bytes": audio_bytes,
            })
            await session.send_json({"type": "status", "state": "idle"})
        return {
            "status": "ok",
            "voice": voice,
            "audio_bytes": audio_bytes,
            "tts_ms": int((time.time() - t0) * 1000),
        }

    # ------------------------------------------------------------------ transcribe / tts direct
    def transcribe(self, pcm: bytes) -> dict[str, Any]:
        """Direct STT (no WebSocket session needed)."""
        return self._stt.process({"action": "transcribe", "pcm": pcm})

    async def synthesize(
        self, text: str, voice: str | None = None
    ) -> bytes:
        """Direct TTS: full PCM16 16 kHz mono for *text*."""
        voice = voice or self._nucleus.voice
        buf = bytearray()
        async for chunk in self._tts.stream(text, voice):
            buf.extend(chunk)
        return bytes(buf)

    # ------------------------------------------------------------------ energy
    def request_energy(self, amount: float, timestamp: float | None = None) -> bool:
        if self._energy is None:
            return True
        return self._energy.allocate(self.id, amount, timestamp=timestamp)

    def release_energy(self, amount: float, timestamp: float | None = None) -> None:
        if self._energy is not None:
            self._energy.release(self.id, amount, timestamp=timestamp)

    def energy_pressure(self) -> float:
        return self._energy.pressure() if self._energy is not None else 0.0

    # ------------------------------------------------------------------ immune
    def report_anomaly(self, note: str, is_error: bool = True) -> None:
        if self._immune is None:
            return
        self._immune.record_message(self.id, is_error=is_error)

    def is_quarantined(self) -> bool:
        if self._immune is None:
            return False
        return self._immune.is_quarantined(self.id)

    # ------------------------------------------------------------------ morphogenesis
    def request_scaling(self, load: float) -> dict[str, Any]:
        """Ask the morphogenesis engine to scale for voice workload."""
        if self._morphogenesis is None:
            return {"success": False,
                    "error": "No morphogenesis engine configured"}
        t = self._morphogenesis._current_time + 1.0
        self._morphogenesis.record_load(
            timestamp=t, workload_profile={self.id: load}
        )
        decision = self._morphogenesis.decide_reconfiguration(timestamp=t)
        return {
            "success": True,
            "action": decision.action.name,
            "target": decision.target,
            "reason": decision.reason,
        }

    # ------------------------------------------------------------------ health
    def colony_report(self) -> dict[str, Any]:
        """Monitoring snapshot for the colony."""
        return {
            "cell_id": self.id,
            "kind": self.kind,
            "state": self.state.value,
            "health": self.health(),
            "sessions": {
                sid: s.snapshot() for sid, s in self._sessions.items()
            },
            "active_sessions": len(self._sessions),
            "perceptions": len(self._perception_log),
            "energy_pressure": round(self.energy_pressure(), 3),
            "quarantined": self.is_quarantined(),
            "voice": self._nucleus.voice,
            "organelles": [o.kind for o in self.list_organelles()],
        }

    # ------------------------------------------------------------------ message routing
    def process_message(
        self,
        payload: dict[str, Any],
        organelle_kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Route sensory actions; delegate everything else to parent."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot process messages on a deceased cell")
        action = payload.get("action", "")

        if action == "identity":
            return [self._nucleus.process({"action": "identity"})]
        if action == "set_voice":
            return [self._nucleus.process({"action": "set_voice",
                                           "voice": payload.get("voice", DEFAULT_VOICE)})]
        if action == "transcribe":
            return [self._stt.process({"action": "transcribe",
                                       "pcm": payload.get("pcm", b"")})]
        if action == "voices":
            return [self._tts.process({"action": "voices"})]
        if action == "report":
            return [self.colony_report()]
        if action == "perceptions":
            return [{"status": "ok", "perceptions": self.perception_log}]
        return super().process_message(payload, organelle_kind)


# ===========================================================================
# Orchestrator integration
# ===========================================================================

def register_sensory_with_orchestrator(
    orchestrator: Any,
    cell: SensoryCell | None = None,
    immune: ImmuneSystem | None = None,
    energy_budget: EnergyBudget | None = None,
    morphogenesis: MorphogenesisEngine | None = None,
) -> SensoryCell:
    """Create (or accept) a SensoryCell, activate it, and register it
    with the CellOrchestrator for capability-based routing.

    After this call, ``orchestrator.route_task("perception", ...)`` and
    ``route_task("voice_input", ...)`` resolve to the sensory cell.

    Returns the registered, active cell.
    """
    if cell is None:
        cell = SensoryCell(
            immune=immune,
            energy_budget=energy_budget,
            morphogenesis=morphogenesis,
        )
    cell.activate() if cell.state is not CellState.ACTIVE else None
    orchestrator.register_cell(cell)
    registry = getattr(orchestrator, "registry", None)
    if registry is not None:
        registry.register(cell)
    if energy_budget is not None:
        energy_budget.register(cell.id, priority=cell._energy_priority)
    return cell


__all__ = [
    "SensoryCell",
    "STTOrganelle",
    "TTSAganelle",
    "NucleusOrganelle",
    "VoiceSession",
    "VOICES",
    "DEFAULT_VOICE",
    "GATEWAY",
    "SAMPLE_RATE",
    "CHUNK_BYTES",
    "transcribe",
    "tts_stream_chunks",
    "run_gateway",
    "rms_of_bytes",
    "has_speech",
    "sentence_chunks",
    "load_voice_server_module",
    "register_sensory_with_orchestrator",
]
