"""
WhatsApp Session Map for ELARA.

Maps WhatsApp chat_id → (session_id, user_id) with TTL cleanup.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


@dataclass
class SessionInfo:
    """Information about a mapped WhatsApp session."""
    session_id: str
    user_id: str
    chat_id: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict = field(default_factory=dict)


class SessionMap:
    """
    Thread-safe mapping of WhatsApp chat_id to ELARA session_id and user_id.
    
    - In-memory storage with TTL-based cleanup
    - Creates new ELARA sessions for new WhatsApp chats
    - Tracks last activity for expiry
    """
    
    def __init__(self, ttl_hours: int = 24):
        self._ttl_seconds = ttl_hours * 3600
        self._sessions: dict[str, SessionInfo] = {}  # chat_id -> SessionInfo
        self._reverse: dict[str, str] = {}  # session_id -> chat_id
        self._lock = threading.RLock()
    
    def get_or_create(self, chat_id: str, user_jid: str) -> tuple[str, str]:
        """
        Get existing session for chat_id, or create a new one.
        
        Args:
            chat_id: WhatsApp chat JID (e.g., "923030437055@s.whatsapp.net")
            user_jid: WhatsApp user JID (sender)
            
        Returns:
            Tuple of (session_id, user_id)
        """
        with self._lock:
            # Clean expired first
            self._cleanup_expired_locked()
            
            # Check existing
            existing = self._sessions.get(chat_id)
            if existing:
                existing.last_activity = datetime.now(timezone.utc)
                return existing.session_id, existing.user_id
            
            # Create new session
            session_id = f"whatsapp_{uuid.uuid4().hex[:12]}"
            user_id = user_jid.split("@")[0]  # Phone number part
            
            info = SessionInfo(
                session_id=session_id,
                user_id=user_id,
                chat_id=chat_id,
                metadata={"source": "whatsapp", "chat_jid": chat_id}
            )
            
            self._sessions[chat_id] = info
            self._reverse[session_id] = chat_id
            
            return session_id, user_id
    
    def get_session(self, chat_id: str) -> Optional[SessionInfo]:
        """Get session info for a chat_id."""
        with self._lock:
            info = self._sessions.get(chat_id)
            if info:
                info.last_activity = datetime.now(timezone.utc)
            return info
    
    def get_by_session_id(self, session_id: str) -> Optional[SessionInfo]:
        """Get session info by ELARA session_id."""
        with self._lock:
            chat_id = self._reverse.get(session_id)
            if chat_id:
                return self._sessions.get(chat_id)
            return None
    
    def update_activity(self, chat_id: str) -> bool:
        """Update last activity timestamp for a chat."""
        with self._lock:
            info = self._sessions.get(chat_id)
            if info:
                info.last_activity = datetime.now(timezone.utc)
                return True
            return False
    
    def remove(self, chat_id: str) -> bool:
        """Remove a session mapping."""
        with self._lock:
            info = self._sessions.pop(chat_id, None)
            if info:
                self._reverse.pop(info.session_id, None)
                return True
            return False
    
    def cleanup_expired(self, max_age_hours: Optional[int] = None) -> int:
        """Remove expired sessions. Returns count removed."""
        with self._lock:
            return self._cleanup_expired_locked(max_age_hours)
    
    def _cleanup_expired_locked(self, max_age_hours: Optional[int] = None) -> int:
        """Internal cleanup (must hold lock)."""
        ttl = max_age_hours * 3600 if max_age_hours else self._ttl_seconds
        now = datetime.now(timezone.utc)
        expired = []
        
        for chat_id, info in self._sessions.items():
            age = (now - info.last_activity).total_seconds()
            if age > ttl:
                expired.append(chat_id)
        
        for chat_id in expired:
            info = self._sessions.pop(chat_id)
            self._reverse.pop(info.session_id, None)
        
        return len(expired)
    
    def list_active(self) -> list[SessionInfo]:
        """List all active (non-expired) sessions."""
        with self._lock:
            self._cleanup_expired_locked()
            return list(self._sessions.values())
    
    def stats(self) -> dict:
        """Get statistics about the session map."""
        with self._lock:
            self._cleanup_expired_locked()
            return {
                "total_sessions": len(self._sessions),
                "ttl_hours": self._ttl_seconds // 3600,
            }


# Global instance (lazy-initialized)
_global_session_map: Optional[SessionMap] = None
_session_map_lock = threading.Lock()


def get_session_map(ttl_hours: int = 24) -> SessionMap:
    """Get or create the global SessionMap instance."""
    global _global_session_map
    with _session_map_lock:
        if _global_session_map is None:
            _global_session_map = SessionMap(ttl_hours=ttl_hours)
        return _global_session_map


def reset_session_map() -> None:
    """Reset the global SessionMap (for testing)."""
    global _global_session_map
    with _session_map_lock:
        _global_session_map = None