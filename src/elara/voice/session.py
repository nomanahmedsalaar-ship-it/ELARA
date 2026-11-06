"""Voice session management for VoiceEngine.

Provides conversational voice session handling with context management,
state tracking, and integration with STT/TTS providers.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

logger = logging.getLogger("elara.voice.session")


class SessionState(Enum):
    """Voice session states."""

    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    ERROR = "error"
    ENDED = "ended"


@dataclass
class VoiceTurn:
    """A single turn in a voice conversation."""

    id: str
    speaker: str  # "user" or "assistant"
    text: str
    timestamp: float
    audio_data: Optional[bytes] = None
    confidence: float = 1.0  # STT confidence for user turns


@dataclass
class VoiceSession:
    """A conversational voice session.

    Manages a sequence of voice turns with context, state, and callbacks.
    """

    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    state: SessionState = SessionState.IDLE
    turns: list[VoiceTurn] = field(default_factory=list)
    context: dict = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    language: str = "en"
    max_turns: int = 50

    # Callbacks
    on_state_change: Optional[Callable[[SessionState, SessionState], None]] = None
    on_user_speech: Optional[Callable[[str, float], None]] = None
    on_assistant_response: Optional[Callable[[str], None]] = None
    on_error: Optional[Callable[[str], None]] = None

    def add_turn(
        self,
        speaker: str,
        text: str,
        audio_data: Optional[bytes] = None,
        confidence: float = 1.0,
    ) -> VoiceTurn:
        """Add a turn to the session.

        Args:
            speaker: "user" or "assistant"
            text: Transcribed or generated text
            audio_data: Optional audio data
            confidence: STT confidence (user turns)

        Returns:
            The created VoiceTurn.
        """
        turn = VoiceTurn(
            id=str(uuid.uuid4()),
            speaker=speaker,
            text=text,
            timestamp=time.time(),
            audio_data=audio_data,
            confidence=confidence,
        )
        self.turns.append(turn)
        self.updated_at = time.time()

        # Enforce max turns
        if len(self.turns) > self.max_turns:
            self.turns = self.turns[-self.max_turns :]

        # Trigger callbacks
        if speaker == "user" and self.on_user_speech:
            self.on_user_speech(text, confidence)
        elif speaker == "assistant" and self.on_assistant_response:
            self.on_assistant_response(text)

        return turn

    def set_state(self, new_state: SessionState) -> None:
        """Set session state with callback notification."""
        old_state = self.state
        self.state = new_state
        self.updated_at = time.time()
        if self.on_state_change:
            self.on_state_change(old_state, new_state)

    def get_context(self) -> str:
        """Get conversation context as a formatted string."""
        lines = []
        for turn in self.turns:
            prefix = "User" if turn.speaker == "user" else "Assistant"
            lines.append(f"{prefix}: {turn.text}")
        return "\n".join(lines)

    def get_recent_turns(self, n: int = 5) -> list[VoiceTurn]:
        """Get the most recent N turns."""
        return self.turns[-n:] if len(self.turns) > n else self.turns

    def clear(self) -> None:
        """Clear all turns and reset to idle."""
        self.turns = []
        self.context = {}
        self.state = SessionState.IDLE
        self.updated_at = time.time()

    def end(self) -> None:
        """End the session."""
        self.state = SessionState.ENDED
        self.updated_at = time.time()

    @property
    def duration(self) -> float:
        """Session duration in seconds."""
        return time.time() - self.created_at

    @property
    def turn_count(self) -> int:
        """Total number of turns in the session."""
        return len(self.turns)