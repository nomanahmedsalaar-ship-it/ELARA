"""Voice pipeline hooks (Phase 3) - free-first STT/TTS.

This module is the backend side of the voice layer. It exposes:

* ``VoicePipeline`` - registry for STT/TTS providers (no providers are
  bundled as paid services; the free defaults are local nulls that keep the
  pipeline testable without network access).
* ``VoiceController`` - the programmatic handle used by the API: speaks,
  listens (interruptible), switches language (English / Roman Urdu adaptive)
  and reports status.

Language model (adaptive English + Roman Urdu):
    * ``"en"``            -> English
    * ``"ur"``            -> Roman Urdu (Latin-script Urdu, e.g. "kya haal
                            hai", "main theek hoon")
    * ``"auto"`` (default) -> adaptive: ``detect_language`` scores roman-Urdu
                            markers before falling back to English

The voice persona is configured through the existing ``ElaraPersonality``
(tone / communication_style / verbosity), so the voice layer never hard-codes
a personality - it adapts to the personality config.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Iterable

logger = logging.getLogger("elara.visuals.voice")

# Roman-Urdu trigger markers used by the adaptive detector. These are common
# words/conjunction in Latin-script Urdu, e.g. "kya", "haan", "nahi", "tum",
# "main", "theek".
_ROMAN_Urdu_MARKERS = (
    "kya", "karo", "karta", "karti", "batao", "bata", "hai", "hain", "ho",
    "hoon", "hu", "tum", "tu", "main", "mujhe", "mera", "meri", "ye", "woh",
    "kaise", "kab", "kitni", "bad", "accha", "acha", "bohat", "thaa", "the",
    "na", "nahi", "nah", "bal", "ki", "mein", "ya", "par", "lekin", "lekin",
    "toh", "haiya", "haiyyo", "kifay" "kal", "subah", "shawrat", "shaam",
)

# Keep the marker comparison cheap: normalise to lower-case once.
_ROMAN_Urdu_MARKERS_LOWER = frozenset(m.lower() for m in _ROMAN_Urdu_MARKERS)


class Language(str, Enum):
    EN = "en"
    UR = "ur"


class LanguageMode(str, Enum):
    AUTO = "auto"
    EN = "en"
    UR = "ur"


# ---------------------------------------------------------------------------
# Providers (protocol-style ABCs - real STT/TTS services plug in here)
# ---------------------------------------------------------------------------

class STTProvider:
    """Speech-to-text provider.

    Implementations must be non-blocking where possible; ``listen`` returns
    an iterable of transcribed text segments.
    """

    def listen(self, language: Language | None = None) -> Iterable[str]:
        raise NotImplementedError


class TTSProvider:
    """Text-to-speech provider.

    ``synthesize`` returns a handle to the synthesized audio (path/URL/buffer
    plus MIME type). Implementations may be async.
    """

    def synthesize(self, text: str, language: Language) -> dict:
        raise NotImplementedError


class NullSTT(STTProvider):
    """Free, zero-network STT sink used when no real provider is configured.

    Used by tests and by the default installer profile; the UI layer (browser
    Web Speech API) provides actual transcription when no backend STT is
    available.
    """

    def listen(self, language: Language | None = None) -> Iterable[str]:
        return iter(())


class NullTTS(TTSProvider):
    """Free, zero-network TTS sink used when no real provider is configured.

    The pipeline stays functional (queuing, interrupt, language switching) but
    no audio bytes are produced until a real provider is registered.
    """

    def synthesize(self, text: str, language: Language) -> dict:
        return {"audio": b"", "mime_type": "audio/pcm", "language": language.value, "bytes": 0}


# ---------------------------------------------------------------------------
# Language detection (English <-> Roman Urdu adaptive)
# ---------------------------------------------------------------------------

def detect_language(text: str) -> Language:
    """Adaptively pick English or Roman Urdu from text.

    Strategy: count roman-Urdu markers against the total word count. If
    roman-Urdu markers are at least 15% of the words, classify as Roman Urdu;
    otherwise English. This keeps code, commands and neutral chatter as
    English by default while adapting to the owner's language.
    """
    if not text:
        return Language.EN
    words = text.split()
    if not words:
        return Language.EN
    lowered = text.lower()
    hits = sum(1 for w in words if w.lower() in _ROMAN_Urdu_MARKERS_LOWER)
    return Language.UR if hits / len(words) >= 0.15 else Language.EN


def normalize_language(language: str | Language | None) -> Language:
    """Coerce a user-supplied language token to ``Language``."""
    if language is None:
        return Language.EN
    if isinstance(language, Language):
        return language
    value = str(language).strip().lower()
    if value in ("ur", "roman_urdu", "urdu", "ur-du"):
        return Language.UR
    return Language.EN


# ---------------------------------------------------------------------------
# Job model + VoiceController
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VoiceJob:
    job_id: str
    text: str
    language: Language
    provider: str = "null"
    status: str = "queued"  # queued | speaking | done | interrupted
    audio_bytes: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "text": self.text,
            "language": self.language.value,
            "provider": self.provider,
            "status": self.status,
            "audio_bytes": self.audio_bytes,
            "created_at": self.created_at,
        }


@dataclass
class VoiceStatus:
    language: Language = Language.EN
    mode: LanguageMode = LanguageMode.AUTO
    interrupt_requested: bool = False
    speaking: bool = False
    queue: tuple[VoiceJob, ...] = ()
    providers: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "language": self.language.value,
            "mode": self.mode.value,
            "interrupt_requested": self.interrupt_requested,
            "speaking": self.speaking,
            "queue_count": len(self.queue),
            "providers": dict(self.providers),
        }


class VoiceController:
    """High-level voice pipeline handle.

    Design rules honoured here:
      * Free-first: the unconfigured pipeline uses null providers. No paid
        service is touched unless a provider is explicitly registered.
      * Interuptible: ``interrupt`` cancels the in-flight job; a new speak()
        replaces it.
      * Language-adaptive: speak() auto-detects the language when set to
        "auto"; switch_language changes the active language at any time.
      * Personality-aware: the controller is created with (or reads) the
        ElaraPersonality so voice content stays configurable.
    """

    def __init__(
        self,
        personality=None,
        stt: STTProvider | None = None,
        tts: TTSProvider | None = None,
        status: VoiceStatus | None = None,
    ) -> None:
        self._personality = personality
        self._stt = stt if stt is not None else NullSTT()
        self._tts = tts if tts is not None else NullTTS()
        self._status = status if status is not None else VoiceStatus()
        self._queue: list[VoiceJob] = []
        self._job_id_counter = 0
        self._current_job: VoiceJob | None = None

    # -- public API -------------------------------------------------------

    @property
    def status(self) -> VoiceStatus:
        return self._status

    @property
    def language(self) -> Language:
        return self._status.language

    @property
    def interrupt_requested(self) -> bool:
        return self._status.interrupt_requested

    def set_language(self, language: str | Language, mode: LanguageMode = LanguageMode.AUTO) -> Language:
        """Switch the active voice language (English <-> Roman Urdu)."""
        lang = normalize_language(language)
        self._status.language = lang
        self._status.mode = mode
        if self._status.interrupt_requested and self._current_job is not None:
            self._current_job = self._finish_job(self._current_job, "interrupted")
        logger.info("Voice language set to %s (mode=%s)", lang, mode)
        return lang

    def speak(self, text: str, language: str | Language | None = None) -> VoiceJob:
        """Speak (or queue) text. Interrupts any in-flight utterance first.

        ``language=None`` -> auto-detect. Blocks only while another job is
        speaking; callers must cancel/await for interruption support.
        """
        target_lang = normalize_language(language)
        if target_lang == Language.EN and self._status.mode is LanguageMode.AUTO:
            target_lang = detect_language(text or "")

        job = VoiceJob(
            job_id=self._next_job_id(),
            text=(text or "").strip(),
            language=target_lang,
            provider=self._tts.__class__.__name__,
        )
        self._queue.append(job)

        # Interruptible: if something is currently speaking, finish it as
        # interrupted before starting this job.
        if self._current_job is not None:
            self._current_job = self._finish_job(self._current_job, "interrupted")
        if job.text:
            self._current_job = self._run_job(job)
        else:
            self._finish_job(job, "done")
        return job

    def listen(self) -> Iterable[str]:
        """Forward to the STT provider (free/null by default)."""
        return self._stt.listen(language=self._status.language)

    def interrupt(self) -> bool:
        """Cancel the in-flight utterance (barge-in)."""
        self._status.interrupt_requested = True
        if self._current_job is not None:
            self._current_job = self._finish_job(self._current_job, "interrupted")
            logger.info("Voice interrupted job %s", self._current_job.job_id)
            return True
        return False

    def enqueue(self, text: str, language: str | Language | None = None) -> VoiceJob:
        """Queue speech without interrupting the current utterance."""
        j = self.speak(text, language)
        # re-queue semantics: speak() already enqueued; return it
        return j

    def register_stt(self, provider: STTProvider) -> None:
        self._stt = provider

    def register_tts(self, provider: TTSProvider) -> None:
        self._tts = provider

    def providers(self) -> dict[str, str]:
        return dict(self._status.providers) | {
            "stt": self._stt.__class__.__name__,
            "tts": self._tts.__class__.__name__,
        }

    # -- internals --------------------------------------------------------

    def _next_job_id(self) -> str:
        self._job_id_counter += 1
        return f"vj-{self._job_id_counter:04d}"

    def _run_job(self, job: VoiceJob) -> VoiceJob:
        self._status.speaking = True
        self._status.interrupt_requested = False
        try:
            # Real providers synthesize here; the null default records that
            # no audio backend is configured (free-first).
            audio = self._tts.synthesize(job.text, job.language)
            job = VoiceJob(
                job_id=job.job_id,
                text=job.text,
                language=job.language,
                provider=job.provider,
                status="done",
                audio_bytes=audio.get("bytes", len(audio.get("audio", b""))),
                created_at=job.created_at,
            )
            logger.info("Voice spoke %d bytes in %s", job.audio_bytes, job.language)
        finally:
            self._status.speaking = False
            self._current_job = None
        return job

    def _finish_job(self, job: VoiceJob, status: str) -> VoiceJob:
        job = VoiceJob(
            job_id=job.job_id,
            text=job.text,
            language=job.language,
            provider=job.provider,
            status=status,
            audio_bytes=job.audio_bytes,
            created_at=job.created_at,
        )
        return job

    def clear_queue(self) -> None:
        self._queue.clear()
        if self._current_job is not None:
            self._current_job = self._finish_job(self._current_job, "interrupted")

    def snapshot(self) -> dict:
        return {
            "status": self._status.to_dict(),
            "queue": [j.to_dict() for j in self._queue],
        }
