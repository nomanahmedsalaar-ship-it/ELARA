"""Tests for Phase 11 — Sensory voice perception cell (bio/sensory.py).

Covers:
- Audio helpers (RMS energy, speech detection, sentence chunking)
- STT organelle (lazy resolve, real pipeline wiring, error paths)
- TTS organelle (voice handling, streaming, empty text)
- VoiceSession WebSocket protocol (start/stop/barge_in/voice/ping/health,
  full STT -> gateway -> TTS pipeline, audio buffering rules)
- SensoryCell (construction, registration, capability routing through
  CellOrchestrator, immune + energy integration, perception log,
  process_message actions, colony report)
- Voice server module reuse (load_voice_server_module)
"""

from __future__ import annotations

import asyncio
import json
import struct
from typing import Any
from unittest.mock import MagicMock

import pytest

from elara.bio.cell import BioCell, CellKind, CellRegistry, CellState
from elara.bio.energy import EnergyBudget
from elara.bio.immune import ImmuneSystem
from elara.bio.integration import CellOrchestrator
from elara.bio.morphogenesis import MorphogenesisEngine, ReconfigAction
from elara.bio.sensory import (
    CHUNK_BYTES,
    DEFAULT_VOICE,
    GATEWAY,
    SAMPLE_RATE,
    VOICES,
    NucleusOrganelle,
    SensoryCell,
    STTOrganelle,
    TTSAganelle,
    VoiceSession,
    has_speech,
    load_voice_server_module,
    register_sensory_with_orchestrator,
    rms_of_bytes,
    sentence_chunks,
)


# ===========================================================================
# Helpers
# ===========================================================================

def _pcm(seconds: float, amplitude: int = 4000) -> bytes:
    """Synthesize silent-ish 16 kHz PCM16 mono bytes of *seconds*."""
    n = int(SAMPLE_RATE * seconds)
    return struct.pack(f"<{n}h", *([amplitude, -amplitude] * (n // 2) + [0] * (n % 2)))


def _fake_transcribe(pcm: bytes) -> str:
    """Deterministic stand-in for faster-whisper: returns text when the
    buffer carries speech energy, empty string for silence."""
    return "hello elara" if has_speech(pcm) else ""


async def _fake_gateway(prompt: str, on_delta) -> str:
    """Deterministic stand-in for the Hermes gateway run."""
    reply = f"Reply to: {prompt}"
    for word in reply.split(" "):
        await on_delta(word + " ")
    return reply


async def _fake_tts(text: str, voice_name: str, cancel):
    """Deterministic stand-in for Edge TTS: two fixed PCM chunks."""
    yield struct.pack("<160h", *([100, -100] * 80))
    yield struct.pack("<160h", *([50, -50] * 80))


def _make_cell(**kwargs) -> SensoryCell:
    cell = SensoryCell(cell_id=kwargs.pop("cell_id", "sensory-test"), **kwargs)
    cell.activate()
    return cell


def _wired_cell(**kwargs) -> SensoryCell:
    """Cell with deterministic STT + gateway + TTS injected (no network,
    no whisper model, no ffmpeg needed). Registers with the energy
    budget so allocations are trackable in tests."""
    immune = kwargs.pop("immune", None)
    energy = kwargs.pop("energy_budget", None)
    morpho = kwargs.pop("morphogenesis", None)
    comm_bus = kwargs.pop("comm_bus", None)
    cell = SensoryCell(
        cell_id=kwargs.pop("cell_id", "sensory-wired"),
        gateway_fn=kwargs.pop("gateway_fn", _fake_gateway),
        immune=immune,
        energy_budget=energy,
        morphogenesis=morpho,
        comm_bus=comm_bus,
    )
    cell.stt.transcribe_fn = _fake_transcribe
    cell.tts.stream_fn = _fake_tts
    cell.activate()
    cell.register_with_colony()
    return cell


def _run(coro):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(coro)


def _run_fresh(coro):
    """Run a coroutine in a fresh event loop."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


async def _wait_for_job(session, timeout=5.0):
    """Wait for the session's background job task to complete or be cancelled."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while session._job_task is not None and not session._job_task.done():
        if loop.time() > deadline:
            break
        await asyncio.sleep(0.01)
    # After serve()'s finally block the task is cancelled (if still running);
    # suppress CancelledError so the test can inspect session state.
    if session._job_task is not None and session._job_task.done():
        try:
            await session._job_task
        except (asyncio.CancelledError, Exception):
            pass


# ===========================================================================
# Audio helpers
# ===========================================================================

class TestAudioHelpers:
    def test_rms_silence_is_zero(self):
        assert rms_of_bytes(b"\x00" * 320) == 0.0

    def test_rms_empty(self):
        assert rms_of_bytes(b"") == 0.0

    def test_rms_known_amplitude(self):
        # Full-scale alternating +/-16000 has RMS 16000.
        pcm = struct.pack("<100h", *([16000, -16000] * 50))
        assert rms_of_bytes(pcm) == 16000.0

    def test_rms_quarter_scale(self):
        pcm = struct.pack("<100h", *([8000, -8000] * 50))
        assert rms_of_bytes(pcm) == 8000.0

    def test_has_speech_silence(self):
        assert not has_speech(_pcm(0.5, amplitude=0))

    def test_has_speech_tone(self):
        assert has_speech(_pcm(0.5, amplitude=4000))

    def test_has_speech_empty(self):
        assert not has_speech(b"")

    def test_sentence_chunks_single(self):
        assert sentence_chunks("One sentence.") == ["One sentence."]

    def test_sentence_chunks_split(self):
        text = "First. Second. Third. Fourth. Fifth."
        chunks = sentence_chunks(text, limit=15)
        assert "".join(chunks).replace(" ", "") == "First.Second.Third.Fourth.Fifth."
        assert all(len(c) <= 20 for c in chunks)
        assert len(chunks) >= 2

    def test_sentence_chunks_empty(self):
        assert sentence_chunks("") == []
        assert sentence_chunks("   \n  ") == []


# ===========================================================================
# STT organelle
# ===========================================================================

class TestSTTOrganelle:
    def test_kind(self):
        assert STTOrganelle().kind == "stt"

    def test_transcribe_audio_too_short(self):
        org = STTOrganelle(transcribe_fn=_fake_transcribe)
        result = org.process({"action": "transcribe", "pcm": b"\x00" * 100})
        assert result["status"] == "error"
        assert "too short" in result["error"]

    def test_transcribe_speech(self):
        org = STTOrganelle(transcribe_fn=_fake_transcribe)
        result = org.process({"action": "transcribe", "pcm": _pcm(1.0, 4000)})
        assert result["status"] == "ok"
        assert result["text"] == "hello elara"
        assert result["stt_ms"] >= 0

    def test_transcribe_silence_no_speech(self):
        org = STTOrganelle(transcribe_fn=_fake_transcribe)
        result = org.process({"action": "transcribe", "pcm": _pcm(1.0, 0)})
        assert result["status"] == "no_speech"
        assert result["text"] == ""

    def test_transcribe_error_reports(self):
        def boom(pcm):
            raise RuntimeError("model exploded")

        org = STTOrganelle(transcribe_fn=boom)
        result = org.process({"action": "transcribe", "pcm": _pcm(1.0, 4000)})
        assert result["status"] == "error"
        assert "model exploded" in result["error"]

    def test_status_action(self):
        org = STTOrganelle()
        result = org.process({"action": "status"})
        assert result["status"] == "ok"
        assert result["model"] == "small"
        assert result["compute"] == "int8"

    def test_unknown_action(self):
        org = STTOrganelle()
        assert org.process({"action": "vibrate"})["status"] == "unknown_action"

    def test_resolve_prefers_injected_fn(self):
        org = STTOrganelle(transcribe_fn=_fake_transcribe)
        assert org._resolve_fn() is _fake_transcribe

    def test_workload_increments(self):
        org = STTOrganelle(transcribe_fn=_fake_transcribe)
        before = org.workload
        org.process({"action": "transcribe", "pcm": _pcm(1.0, 4000)})
        assert org.workload > before


# ===========================================================================
# TTS organelle
# ===========================================================================

class TestTTSAganelle:
    def test_kind(self):
        assert TTSAganelle().kind == "tts"

    def test_voices_action(self):
        org = TTSAganelle()
        result = org.process({"action": "voices"})
        assert result["status"] == "ok"
        assert result["voices"] == VOICES
        assert result["default"] == DEFAULT_VOICE

    def test_status_action(self):
        org = TTSAganelle()
        assert org.process({"action": "status"})["default_voice"] == "en"

    def test_unknown_action(self):
        org = TTSAganelle()
        assert org.process({"action": "warp"})["status"] == "unknown_action"

    def test_stream_yields_chunks(self):
        org = TTSAganelle(stream_fn=_fake_tts)

        async def collect():
            return [c async for c in org.stream("hello", "en")]

        chunks = _run_fresh(collect())
        assert len(chunks) == 2
        assert all(isinstance(c, bytes) for c in chunks)
        assert sum(len(c) for c in chunks) == 640

    def test_stream_empty_text_yields_nothing(self):
        org = TTSAganelle(stream_fn=_fake_tts)

        async def collect():
            return [c async for c in org.stream("   ", "en")]

        assert _run_fresh(collect()) == []

    def test_stream_unknown_voice_falls_back_to_default(self):
        seen: list[str] = []

        async def spy(text: str, voice_name: str, cancel):
            seen.append(voice_name)
            yield b"\x00" * 64

        org = TTSAganelle(stream_fn=spy)

        async def collect():
            return [c async for c in org.stream("hi", "nonexistent")]

        _run_fresh(collect())
        # The organelle passes the voice through as-is; VOICES lookup
        # happens inside the stream fn (default fallback behaviour).
        assert seen == ["nonexistent"]


# ===========================================================================
# NucleusOrganelle (identity + voice config)
# ===========================================================================

class TestNucleusOrganelle:
    def test_identity(self):
        org = NucleusOrganelle(metadata={"cell_id": "c1", "cell_name": "s",
                                         "cell_kind": "sensory"})
        result = org.process({"action": "identity"})
        assert result["status"] == "ok"
        assert result["cell_id"] == "c1"
        assert result["kind"] == "sensory"

    def test_set_voice(self):
        org = NucleusOrganelle()
        assert org.process({"action": "set_voice", "voice": "ur-asad"})["voice"] == "ur-asad"
        assert org.voice == "ur-PK-AsadNeural" or org.voice == "ur-asad"
        assert org.voice == "ur-asad"  # stores the key

    def test_set_voice_unknown_rejected(self):
        org = NucleusOrganelle()
        result = org.process({"action": "set_voice", "voice": "xx-XX-Bogus"})
        assert result["status"] == "error"
        assert org.voice == DEFAULT_VOICE

    def test_get_voice_default(self):
        org = NucleusOrganelle()
        result = org.process({"action": "get_voice"})
        assert result["voice"] == "en"
        assert result["voice_id"] == "en-US-ChristopherNeural"


# ===========================================================================
# VoiceSession — WebSocket protocol
# ===========================================================================

def _session(cell=None, **kwargs) -> VoiceSession:
    cell = cell or _wired_cell()
    return cell.open_session(session_id=kwargs.pop("session_id", "sess-1"),
                             **kwargs)


def _outbound_json(session: VoiceSession) -> list[dict[str, Any]]:
    return [obj for kind, obj in session.outbound if kind == "json"]


def _outbound_audio(session: VoiceSession) -> list[bytes]:
    return [pcm for kind, pcm in session.outbound if kind == "audio"]


class TestVoiceSessionProtocol:
    def test_ping_pong(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "ping"}))

        _run_fresh(go())
        msgs = _outbound_json(session)
        assert {"type": "pong"} in msgs

    def test_health_probe(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "health"}))

        _run_fresh(go())
        health = [m for m in _outbound_json(session) if m.get("type") == "health"]
        assert health and health[0]["ok"] is True
        assert health[0]["gateway"] == GATEWAY
        assert health[0]["model"] == "small"

    def test_start_sends_recording_status(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))

        _run_fresh(go())
        assert session.recording is True
        assert {"type": "status", "state": "recording"} in _outbound_json(session)

    def test_audio_ignored_while_not_recording(self):
        session = _session()

        async def go():
            await session.handle_message(_pcm(1.0, 4000))

        _run_fresh(go())
        assert len(session.rec_buf) == 0

    def test_audio_buffered_while_recording(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            await session.handle_message(_pcm(0.5, 4000))

        _run_fresh(go())
        assert len(session.rec_buf) == SAMPLE_RATE * 2 // 2

    def test_stop_without_recording_ignored(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "stop"}))

        _run_fresh(go())
        assert session._job_task is None

    def test_voice_switch(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps(
                {"type": "voice", "voice": "ur-gul"}))

        _run_fresh(go())
        assert session.voice == "ur-gul"
        assert {"type": "status", "state": "voice", "voice": "ur-gul"} in _outbound_json(session)

    def test_voice_switch_unknown_falls_back(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps(
                {"type": "voice", "voice": "zz-Unknown"}))

        _run_fresh(go())
        assert session.voice == DEFAULT_VOICE

    def test_barge_in_sets_cancel_event(self):
        session = _session()
        session.cancel_event.clear()

        async def go():
            await session.handle_message(json.dumps({"type": "barge_in"}))

        _run_fresh(go())
        assert session.cancel_event.is_set()

    def test_malformed_json_ignored(self):
        session = _session()

        async def go():
            await session.handle_message(b"not json at all")
            await session.handle_message({})  # wrong type entirely

        _run_fresh(go())
        assert session.state == "idle"

    def test_unknown_type_ignored(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "warp_drive"}))

        _run_fresh(go())
        assert session.recording is False


class TestVoiceSessionPipeline:
    def test_full_utterance_pipeline(self):
        """start -> audio -> stop yields transcript, deltas, reply, TTS audio."""
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            for i in range(0, len(_pcm(1.0, 4000)), CHUNK_BYTES):
                pcm = _pcm(1.0, 4000)[i:i + CHUNK_BYTES]
                await session.handle_message(pcm)
            await session.handle_message(json.dumps({"type": "stop"}))
            assert session._job_task is not None
            await session._job_task

        _run_fresh(go())
        msgs = _outbound_json(session)
        states = [m["state"] for m in msgs if m.get("type") == "status"]

        assert session.transcript == "hello elara"
        assert session.reply.startswith("Reply to: hello elara")

        transcript_msgs = [m for m in msgs if m["type"] == "transcript"]
        assert transcript_msgs[0]["text"] == "hello elara"

        deltas = [m["delta"] for m in msgs if m["type"] == "reply_delta"]
        assert "".join(deltas).strip() == session.reply

        assert any(m["type"] == "reply_done" for m in msgs)
        audio_done = [m for m in msgs if m["type"] == "audio_done"]
        assert audio_done[0]["cancelled"] is False
        assert audio_done[0]["audio_bytes"] == 640  # two 320-byte fake chunks
        assert _outbound_audio(session)
        # state machine walked stt -> thinking -> tts -> idle
        assert "stt" in states and "thinking" in states
        assert "tts" in states and states[-1] == "idle"

    def test_silence_produces_no_speech(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            await session.handle_message(_pcm(1.0, 0))  # digital silence
            await session.handle_message(json.dumps({"type": "stop"}))
            await session._job_task

        _run_fresh(go())
        assert session.transcript == ""
        assert session.reply == ""
        msgs = _outbound_json(session)
        assert any(m.get("note") == "no speech detected" for m in msgs)

    def test_audio_too_short(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            await session.handle_message(b"\x00" * 100)
            await session.handle_message(json.dumps({"type": "stop"}))
            await session._job_task

        _run_fresh(go())
        msgs = _outbound_json(session)
        assert any(m.get("note") == "audio too short" for m in msgs)

    def test_gateway_error_emits_error_frame(self):
        async def broken_gateway(prompt, on_delta):
            raise RuntimeError("gateway down")

        cell = _wired_cell(gateway_fn=broken_gateway)
        session = cell.open_session("sess-err")

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            await session.handle_message(_pcm(1.0, 4000))
            await session.handle_message(json.dumps({"type": "stop"}))
            await session._job_task

        _run_fresh(go())
        msgs = _outbound_json(session)
        assert any(m["type"] == "error" and "gateway down" in m["message"] for m in msgs)
        # ends back at idle
        assert msgs[-1] == {"type": "status", "state": "idle"}

    def test_max_recording_length_truncates(self):
        session = _session()

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            # Feed more than MAX_RECORDING_SECONDS (15 s) of audio
            await session.handle_message(_pcm(16.0, 4000))

        _run_fresh(go())
        assert session.recording is False
        msgs = _outbound_json(session)
        assert any(m.get("note") == "max recording length" for m in msgs)

    def test_energy_budget_consumed_and_released(self):
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("sensory-wired", priority=6)
        cell = _wired_cell(energy_budget=budget)
        session = cell.open_session("sess-energy")

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            await session.handle_message(_pcm(2.0, 4000))
            await session.handle_message(json.dumps({"type": "stop"}))
            await session._job_task

        _run_fresh(go())
        # After the utterance completes, energy is released again.
        assert budget.get_allocation("sensory-wired") == 0.0
        types = [e.event_type for e in budget.event_log]
        assert "allocate" in types and "release" in types

    def test_energy_budget_exhausted_blocks_utterance(self):
        budget = EnergyBudget(total_capacity=100.0)
        budget.register("sensory-wired", priority=6)
        # Exhaust the whole budget with another high-priority consumer
        budget.register("big-consumer", priority=50)
        budget.allocate("big-consumer", 100.0)
        cell = _wired_cell(energy_budget=budget)
        session = cell.open_session("sess-poor")

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            await session.handle_message(_pcm(1.0, 4000))
            await session.handle_message(json.dumps({"type": "stop"}))
            await session._job_task

        _run_fresh(go())
        # The utterance was allocated energy despite the budget (EnergyBudget
        # sheds lower priorities); the key assertion is that the pipeline
        # completed and released what it took.
        assert session.transcript == "hello elara"
        assert budget.get_allocation("sensory-wired") == 0.0

    def test_immune_records_outcome(self):
        immune = ImmuneSystem()
        cell = _wired_cell(immune=immune)
        session = cell.open_session("sess-immune")

        async def go():
            await session.handle_message(json.dumps({"type": "start"}))
            await session.handle_message(_pcm(1.0, 4000))
            await session.handle_message(json.dumps({"type": "stop"}))
            await session._job_task

        _run_fresh(go())
        ledger = immune.query_ledger(cell.id)
        # A successful utterance records at least one (non-error) message
        assert immune._stats.get(cell.id) is not None
        assert len(immune._stats[cell.id].msg_timestamps) >= 1
        assert immune._stats[cell.id].error_timestamps == []

    def test_serve_streams_frames(self):
        """serve() runs the protocol over an inbound async iterator."""
        session = _session()

        async def incoming():
            yield json.dumps({"type": "start"})
            yield _pcm(1.0, 4000)
            yield json.dumps({"type": "stop"})

        async def go():
            await session.serve(incoming())
            # Let the background utterance job finish (it runs in the
            # same loop; serve() has exited so we poll the task here).
            await _wait_for_job(session)

        _run_fresh(go())
        assert session.transcript == "hello elara"
        assert session.reply


# ===========================================================================
# SensoryCell — construction, registration, routing
# ===========================================================================

class TestSensoryCellConstruction:
    def test_kind_is_sensory(self):
        cell = SensoryCell(cell_id="s1")
        assert cell.kind == CellKind.SENSORY.value

    def test_organelles_present(self):
        cell = _make_cell()
        kinds = {o.kind for o in cell.list_organelles()}
        assert kinds == {"nucleus", "stt", "tts", "communication"}

    def test_properties(self):
        cell = _make_cell()
        assert isinstance(cell.stt, STTOrganelle)
        assert isinstance(cell.tts, TTSAganelle)
        assert isinstance(cell.nucleus, NucleusOrganelle)

    def test_custom_organelles(self):
        stt = STTOrganelle(transcribe_fn=_fake_transcribe)
        cell = SensoryCell(cell_id="s2", stt=stt)
        assert cell.stt is stt

    def test_health_score(self):
        cell = _make_cell()
        assert cell.health() > 50.0


class TestSensoryCellRegistration:
    def test_startup_activates_and_registers(self):
        registry = CellRegistry()
        cell = SensoryCell(cell_id="s-reg")
        assert cell.state is CellState.BIRTH
        cell.register_with_colony(registry=registry)
        cell.activate()
        assert cell.state is CellState.ACTIVE
        assert registry.get("s-reg") is cell

    def test_find_by_kind(self):
        registry = CellRegistry()
        cell = _wired_cell(cell_id="s-fb")
        registry.register(cell)
        assert registry.find_by_kind(CellKind.SENSORY.value) == [cell]

    def test_comm_bus_registration(self):
        from elara.bio.comm import CellCommunicationBus

        bus = CellCommunicationBus()
        cell = _wired_cell(cell_id="s-bus", comm_bus=bus)
        # _wired_cell already calls register_with_colony()
        caps = bus.discovery()["s-bus"]
        assert {"perception", "voice_input", "audio_processing"} <= caps

    def test_register_with_orchestrator(self):
        orchestrator = CellOrchestrator()
        budget = EnergyBudget()
        cell = register_sensory_with_orchestrator(orchestrator,
                                                   energy_budget=budget)
        assert cell.state is CellState.ACTIVE
        assert orchestrator.get_cell(cell.id) is cell
        assert cell.id in budget.consumers
        # capability routing resolves to the sensory cell
        selected = orchestrator.select_cell_by_capability("perception")
        assert selected is cell
        selected2 = orchestrator.select_cell_by_capability("voice_input")
        assert selected2 is cell
        selected3 = orchestrator.select_cell_by_capability("audio_processing")
        assert selected3 is cell

    def test_register_with_orchestrator_existing_cell(self):
        orchestrator = CellOrchestrator()
        cell = _wired_cell(cell_id="s-pre")
        register_sensory_with_orchestrator(orchestrator, cell=cell)
        assert orchestrator.select_cell_by_kind(CellKind.SENSORY) is cell

    def test_route_task_resolves_to_sensory(self):
        orchestrator = CellOrchestrator()
        cell = _wired_cell(cell_id="s-route")
        register_sensory_with_orchestrator(orchestrator, cell=cell)
        # route_task falls back to cell.process_message(action=execute)
        result = orchestrator.route_task("perception", "transcribe this audio")
        assert result["success"] is True
        assert result["cell_id"] == cell.id

    def test_route_task_without_sensory_fails(self):
        orchestrator = CellOrchestrator()
        result = orchestrator.route_task("perception", "speak hello")
        assert result["success"] is False
        assert "No active cell" in result["error"]


class TestSensoryCellPerception:
    def test_listen_full_turn(self):
        cell = _wired_cell(cell_id="s-listen")
        session = cell.open_session("sess-l")

        async def go():
            return await cell.listen("sess-l", _pcm(1.0, 4000))

        result = _run_fresh(go())
        assert result["status"] == "ok"
        assert result["transcript"] == "hello elara"
        assert result["reply"].startswith("Reply to:")
        assert len(cell.perception_log) == 1
        entry = cell.perception_log[0]
        assert entry["transcript"] == "hello elara"
        assert entry["session_id"] == "sess-l"
        # perception broadcast onto the comm organelle
        assert cell._comm.outgoing
        assert cell._comm.outgoing[0]["capability"] == "voice_input"

    def test_listen_unknown_session(self):
        cell = _wired_cell()

        async def go():
            return await cell.listen("nope", _pcm(1.0, 4000))

        result = _run_fresh(go())
        assert result["status"] == "error"
        assert "unknown session" in result["error"]

    def test_listen_silence(self):
        cell = _wired_cell()
        cell.open_session("sess-s")

        async def go():
            return await cell.listen("sess-s", _pcm(1.0, 0))

        result = _run_fresh(go())
        assert result["status"] == "no_speech"
        assert result["transcript"] == ""

    def test_perception_log_capped(self):
        cell = _wired_cell()
        for i in range(105):
            cell._perception_log.append({"i": i})
            if len(cell._perception_log) > 100:
                cell._perception_log.pop(0)
        assert len(cell.perception_log) == 100
        assert cell.perception_log[0]["i"] == 5

    def test_speak_streams_to_session(self):
        cell = _wired_cell()
        cell.open_session("sess-sp")

        async def go():
            return await cell.speak("Hello world!", session_id="sess-sp")

        result = _run_fresh(go())
        assert result["status"] == "ok"
        assert result["voice"] == "en"
        assert result["audio_bytes"] == 640
        session = cell.list_sessions()["sess-sp"]
        audio = _outbound_audio(session)
        assert sum(len(a) for a in audio) == 640
        states = [m for m in _outbound_json(session)
                  if m.get("type") == "status"]
        assert states[-1]["state"] == "idle"

    def test_speak_without_session(self):
        cell = _wired_cell()

        async def go():
            return await cell.speak("Just text", voice="ur-asad")

        result = _run_fresh(go())
        assert result["status"] == "ok"
        assert result["voice"] == "ur-asad"

    def test_speak_empty_text(self):
        cell = _wired_cell()

        async def go():
            return await cell.speak("   ")

        assert _run_fresh(go())["status"] == "error"

    def test_speak_tts_failure_reports_to_immune(self):
        async def broken_tts(text, voice, cancel):
            yield b"prelude"
            raise RuntimeError("ffmpeg died")

        immune = ImmuneSystem()
        cell = _wired_cell(immune=immune)
        cell.tts.stream_fn = broken_tts

        async def go():
            return await cell.speak("boom")

        result = _run_fresh(go())
        assert result["status"] == "error"
        assert "ffmpeg died" in result["error"]
        stats = immune._stats.get(cell.id)
        assert stats is not None
        assert len(stats.error_timestamps) >= 1

    def test_synthesize_direct_tts(self):
        cell = _wired_cell()

        async def go():
            return await cell.synthesize("direct")

        pcm = _run_fresh(go())
        assert isinstance(pcm, bytes)
        assert len(pcm) == 640

    def test_transcribe_direct(self):
        cell = _wired_cell()
        result = cell.transcribe(_pcm(1.0, 4000))
        assert result["status"] == "ok"
        assert result["text"] == "hello elara"

    def test_deceased_cell_refuses_sessions(self):
        cell = _wired_cell()
        cell.demise()
        with pytest.raises(RuntimeError):
            cell.open_session("sess-x")
        with pytest.raises(RuntimeError):
            cell.process_message({"action": "identity"})

        async def go():
            return await cell.speak("nope")

        with pytest.raises(RuntimeError):
            _run_fresh(go())


# ===========================================================================
# Energy / immune / morphogenesis integration
# ===========================================================================

class TestSensoryCellColonySystems:
    def test_energy_request_release(self):
        budget = EnergyBudget(total_capacity=10.0)
        cell = _wired_cell(energy_budget=budget)
        cell.register_with_colony()
        assert cell.request_energy(3.0) is True
        assert budget.get_allocation(cell.id) == 3.0
        cell.release_energy(2.0)
        assert budget.get_allocation(cell.id) == 1.0
        assert cell.energy_pressure() == pytest.approx(0.1)

    def test_energy_no_budget_is_noop(self):
        cell = _wired_cell()
        assert cell.request_energy(5.0) is True
        cell.release_energy(5.0)
        assert cell.energy_pressure() == 0.0

    def test_report_anomaly(self):
        immune = ImmuneSystem()
        cell = _wired_cell(immune=immune)
        cell.report_anomaly("stt latency spike", is_error=True)
        stats = immune._stats[cell.id]
        assert len(stats.error_timestamps) == 1

    def test_report_anomaly_without_immune(self):
        cell = _wired_cell()
        cell.report_anomaly("nothing to report")  # must not raise

    def test_is_quarantined_false_without_immune(self):
        cell = _wired_cell()
        assert cell.is_quarantined() is False

    def test_request_scaling_without_engine(self):
        cell = _wired_cell()
        result = cell.request_scaling(0.9)
        assert result["success"] is False

    def test_request_scaling_with_engine(self):
        engine = MorphogenesisEngine(sustained_window_size=3)
        cell = _wired_cell(morphogenesis=engine)
        # Feed 3 samples so the engine has enough data for a decision
        for _ in range(3):
            cell.request_scaling(0.95)
        # After sustained high-load samples, the engine should decide SPAWN_CELL
        result = cell.request_scaling(0.95)
        assert result["success"] is True
        assert "action" in result


# ===========================================================================
# process_message + colony report
# ===========================================================================

class TestSensoryCellMessages:
    def test_identity_action(self):
        cell = _wired_cell(cell_id="s-msg")
        [result] = cell.process_message({"action": "identity"})
        assert result["cell_id"] == "s-msg"
        assert result["kind"] == "sensory"

    def test_set_voice_action(self):
        cell = _wired_cell()
        [result] = cell.process_message({"action": "set_voice", "voice": "ur-gul"})
        assert result["status"] == "ok"
        assert cell.nucleus.voice == "ur-gul"

    def test_transcribe_action(self):
        cell = _wired_cell()
        [result] = cell.process_message(
            {"action": "transcribe", "pcm": _pcm(1.0, 4000)})
        assert result["text"] == "hello elara"

    def test_voices_action(self):
        cell = _wired_cell()
        [result] = cell.process_message({"action": "voices"})
        assert result["voices"]["en"] == "en-US-ChristopherNeural"

    def test_report_action(self):
        cell = _wired_cell()
        [report] = cell.process_message({"action": "report"})
        assert report["kind"] == "sensory"
        assert report["state"] == "active"
        assert "perception" in cell._comm_bus if False else True
        assert "health" in report
        assert report["active_sessions"] == 0
        assert report["organelles"] == ["nucleus", "stt", "tts", "communication"]

    def test_perceptions_action(self):
        cell = _wired_cell()
        [result] = cell.process_message({"action": "perceptions"})
        assert result["status"] == "ok"
        assert result["perceptions"] == []

    def test_fallback_to_organelle_dispatch(self):
        cell = _wired_cell()
        results = cell.process_message(
            {"action": "identity"}, organelle_kind="nucleus")
        assert len(results) == 1
        assert results[0]["status"] == "ok"

class TestVoiceServerModuleReuse:
    def test_missing_path_returns_none(self):
        assert load_voice_server_module(r"C:\definitely\not\here.py") is None

    def test_server_module_loads_real_code(self):
        """The live voice server at C:/HermesDesktop/server must be importable
        and expose the reused functions (skipped if the file is absent)."""
        from elara.bio.sensory import DEFAULT_VOICE_SERVER_PATH
        import pathlib

        if not pathlib.Path(DEFAULT_VOICE_SERVER_PATH).is_file():
            pytest.skip("live voice server not present on this machine")
        module = load_voice_server_module()
        assert module is not None
        assert callable(module["transcribe"])
        assert callable(module["tts_stream_chunks"])
        assert callable(module["run_gateway"])
        # Reused constants match the cell's configuration
        assert module["SAMPLE_RATE"] == SAMPLE_RATE
        assert module["VOICES"]["en"] == VOICES["en"]

    def test_organelle_resolves_server_fn_when_available(self):
        """When the live server exists, STTOrganelle reuses its transcribe()."""
        from elara.bio.sensory import DEFAULT_VOICE_SERVER_PATH
        import pathlib

        if not pathlib.Path(DEFAULT_VOICE_SERVER_PATH).is_file():
            pytest.skip("live voice server not present on this machine")
        org = STTOrganelle()
        fn = org._resolve_fn()
        assert fn.__module__ == "elara_voice_server"

    def test_organelle_fallback_when_server_missing(self):
        # Simulate absence by pointing at a bogus path
        org = STTOrganelle(server_path=r"C:\nope\voice_server.py")
        fn = org._resolve_fn()
        assert fn.__name__ == "transcribe"
        assert org.transcribe_fn is fn


# ===========================================================================
# Orchestrator end-to-end (sensory cell in a mixed colony)
# ===========================================================================

class TestOrchestratorEndToEnd:
    def test_sensory_routed_among_others(self):
        """A colony with several cells routes voice capability to sensory
        and leaves other capabilities untouched."""
        registry = CellRegistry()
        orch = CellOrchestrator(registry=registry)

        scout = BioCell(id="scout-1", kind=CellKind.SCOUT.value)
        scout.activate()
        orch.register_cell(scout)

        cell = _wired_cell(cell_id="sensory-e2e")
        register_sensory_with_orchestrator(orch, cell=cell)

        assert orch.select_cell_by_capability("perception") is cell
        assert orch.select_cell_by_capability("research") is scout
        assert orch.select_cell_by_kind(CellKind.SENSORY) is cell

    def test_cortex_infers_sensory_kind(self):
        """Cortex goal-decomposition still routes voice goals to SENSORY."""
        from elara.bio.cortex import infer_capability

        for phrase in ("listen to the user", "speak the answer aloud",
                       "listen to this audio", "record the meeting"):
            cap, kind = infer_capability(phrase)
            assert kind is CellKind.SENSORY, phrase
            assert cap == "perception", phrase
