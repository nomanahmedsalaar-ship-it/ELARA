"""
Cell communication protocol for ELARA.

Provides a message bus with handshake protocol and immune system integration.
Designed for deterministic, run-time testing without external deps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set, TYPE_CHECKING

from .immune import ImmuneSystem

class MessageKind(Enum):
    INIT = "init"
    ACK = "ack"
    ESTABLISHED = "established"
    DATA = "data"
    ERROR = "error"


@dataclass
class CellMessage:
    from_cell: str
    to_cell: str
    kind: str  # MessageKind value
    payload: Any
    timestamp: datetime
    ttl: float  # seconds to live

    def is_expired(self, now: datetime) -> bool:
        elapsed = (now - self.timestamp).total_seconds()
        return elapsed > self.ttl


class HandshakeState(Enum):
    NONE = "none"
    INIT_SENT = "init_sent"
    ACK_RECEIVED = "ack_received"
    ESTABLISHED = "established"


@dataclass
class HandshakeSession:
    state: HandshakeState = HandshakeState.NONE
    partner: str = ""
    init_time: Optional[datetime] = None


class CellCommunicationBus:
    def __init__(self, immune: Optional[ImmuneSystem] = None, now: Optional[Callable[[], datetime]] = None):
        self._immune = immune
        self._now_func = now or datetime.utcnow
        self._handlers: Dict[str, List[Callable[[CellMessage], None]]] = {}
        self._capabilities: Dict[str, Set[str]] = {}
        self._handshakes: Dict[tuple[str, str], HandshakeSession] = {}

    def _now(self) -> datetime:
        return self._now_func()

    def register_cell(self, cell_id: str, capabilities: Optional[Set[str]] = None) -> None:
        self._handlers[cell_id] = []
        self._capabilities[cell_id] = capabilities or set()

    def add_handler(self, cell_id: str, handler: Callable[[CellMessage], None]) -> None:
        if cell_id not in self._handlers:
            self.register_cell(cell_id)
        self._handlers[cell_id].append(handler)

    def send(self, msg: CellMessage) -> bool:
        """Send a message. Returns True if delivered, False if blocked/expired."""
        now = self._now()
        # Check expiration
        if msg.is_expired(now):
            return False
        # Check immune quarantine
        if self._immune and self._immune.is_quarantined(msg.from_cell):
            return False
        # Deliver to recipient handlers
        handlers = self._handlers.get(msg.to_cell, [])
        for handler in handlers:
            handler(msg)
        return True

    def discovery(self) -> Dict[str, Set[str]]:
        """Return known cells and their capabilities."""
        return dict(self._capabilities)

    def handshake(self, initiator: str, responder: str, step: str) -> tuple[bool, str]:
        """
        Handshake state machine:
          - initiator sends 'init' -> state becomes INIT_SENT
          - responder sends 'ack' -> state becomes ACK_RECEIVED
          - initiator sends 'established' -> state becomes ESTABLISHED
        Returns (success, state_description).
        """
        key = (initiator, responder)
        reverse_key = (responder, initiator)

        if step == "init":
            session = HandshakeSession(state=HandshakeState.INIT_SENT, partner=responder, init_time=self._now())
            self._handshakes[key] = session
            return True, "init_sent"

        elif step == "ack":
            # Must be from responder to initiator
            session = self._handshakes.get(key)
            if not session:
                # Check reverse direction (responder responding to initiator)
                session = self._handshakes.get(reverse_key)
            if session and session.state == HandshakeState.INIT_SENT:
                session.state = HandshakeState.ACK_RECEIVED
                return True, "ack_received"
            return False, "cannot_ack"

        elif step == "established":
            session = self._handshakes.get(key)
            if session and session.state == HandshakeState.ACK_RECEIVED:
                session.state = HandshakeState.ESTABLISHED
                return True, "established"
            return False, "cannot_establish"

        return False, "unknown_step"

    def get_handshake_state(self, initiator: str, responder: str) -> Optional[HandshakeState]:
        key = (initiator, responder)
        session = self._handshakes.get(key)
        return session.state if session else None