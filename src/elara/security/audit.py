"""
Audit Logger for ELARA SecurityEngine.

Provides structured JSON audit logging for security operations without
exposing sensitive data.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


AUDIT_LOG_NAME = "security_audit.log"
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_BACKUPS = 5


class AuditLogger:
    """
    Thread-safe JSON audit logger for security operations.
    
    Every security event is logged as a JSON record:
    {
        "timestamp": "ISO-8601 UTC",
        "event_type": "credential_store|credential_retrieve|...",
        "details": {...},
    }
    
    Sensitive data (passwords) are never logged.
    """
    
    def __init__(
        self,
        log_path: Optional[Path] = None,
        max_file_size: int = MAX_FILE_SIZE,
        max_backups: int = MAX_BACKUPS,
    ):
        if log_path is None:
            data_dir = Path.cwd() / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            log_path = data_dir / AUDIT_LOG_NAME
        
        self.log_path = log_path
        self.max_file_size = max_file_size
        self.max_backups = max_backups
        self._lock = threading.Lock()
        self._enabled = True
        self._rotation_count = 0
    
    def _should_rotate(self) -> bool:
        """Check if log file needs rotation."""
        try:
            return self.log_path.exists() and self.log_path.stat().st_size >= self.max_file_size
        except OSError:
            return False
    
    def _rotate(self) -> None:
        """Rotate log file."""
        if not self.log_path.exists():
            return
        
        for i in range(self.max_backups - 1, 0, -1):
            src = f"{self.log_path}.{i}"
            dst = f"{self.log_path}.{i + 1}"
            if Path(src).exists():
                Path(src).rename(Path(dst))
        
        self.log_path.rename(f"{self.log_path}.1")
        self._rotation_count += 1
    
    def log(self, event_type: str, details: Optional[dict] = None) -> dict:
        """
        Log a security audit event.
        
        Args:
            event_type: Event category (credential_store, credential_retrieve, etc.)
            details: Event details (passwords are automatically redacted)
            
        Returns:
            The log entry that was written
        """
        if not self._enabled:
            return {}
        
        entry = self._build_entry(event_type, details)
        
        with self._lock:
            if self._should_rotate():
                self._rotate()
            
            try:
                line = json.dumps(entry, default=str) + "\n"
                self.log_path.open("a").write(line)
            except OSError:
                pass  # Fail silently - audit logging shouldn't break operations
        
        return entry
    
    def _build_entry(self, event_type: str, details: Optional[dict]) -> dict:
        """Build a structured audit log entry."""
        # Redact sensitive fields
        if details:
            details = self._redact_sensitive(details)
        
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type,
            "details": details or {},
        }
    
    @staticmethod
    def _redact_sensitive(details: dict) -> dict:
        """Redact sensitive fields from log entry."""
        if details is None:
            return {}
        
        sensitive_keys = {"password", "secret", "api_key", "token", "credential"}
        result = {}
        for key, value in details.items():
            if key.lower() in sensitive_keys:
                result[key] = "[REDACTED]"
            elif isinstance(value, dict):
                result[key] = AuditLogger._redact_sensitive(value)
            else:
                result[key] = value
        return result
    
    def get_entries(self, event_type: Optional[str] = None, limit: int = 100) -> list[dict]:
        """
        Read recent audit log entries.
        
        Args:
            event_type: Filter by event type
            limit: Maximum number of entries to return
            
        Returns:
            List of log entries (most recent first)
        """
        if not self.log_path.exists():
            return []
        
        entries = []
        try:
            content = self.log_path.read_text().strip().split("\n")
            for line in reversed(content):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                    if event_type and entry.get("event_type") != event_type:
                        continue
                    entries.append(entry)
                    if len(entries) >= limit:
                        break
                except json.JSONDecodeError:
                    continue
        except OSError:
            pass
        
        return entries
    
    def clear(self) -> None:
        """Clear all audit log entries."""
        with self._lock:
            if self.log_path.exists():
                self.log_path.unlink()
    
    @property
    def stats(self) -> dict:
        """Get audit log statistics."""
        return {
            "log_path": str(self.log_path),
            "exists": self.log_path.exists(),
            "size_bytes": self.log_path.stat().st_size if self.log_path.exists() else 0,
            "rotation_count": self._rotation_count,
            "enabled": self._enabled,
        }
    
    def enable(self) -> None:
        self._enabled = True
    
    def disable(self) -> None:
        self._enabled = False


def create_audit_logger(log_path: Optional[Path] = None) -> AuditLogger:
    """Factory function to create an AuditLogger."""
    return AuditLogger(log_path=log_path)