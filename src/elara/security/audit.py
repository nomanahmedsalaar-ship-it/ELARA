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
        """Redact sensitive fields from log entry with expanded coverage."""
        if details is None:
            return {}
        
        from urllib.parse import urlparse, parse_qs
        import re

        # JWT pattern: three base64url segments separated by dots
        JWT_PATTERN = re.compile(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+')

        def redact_query_params(value: str) -> str:
            """Redact query string parameters from URLs that contain sensitive data."""
            if not isinstance(value, str):
                return value
            try:
                parsed = urlparse(value)
                if parsed.query:
                    params = parse_qs(parsed.query)
                    # Redact known sensitive params
                    sensitive_params = {
                        'key', 'api_key', 'token', 'password', 'secret',
                        'credential', 'pin', 'passcode', 'jwt'
                    }
                    new_params = {}
                    for k, v in params.items():
                        if k.lower() in sensitive_params:
                            new_params[k] = ['[REDACTED]']
                        else:
                            new_params[k] = v
                    # Rebuild query string manually to avoid double-encoding
                    parts = []
                    for k, v in new_params.items():
                        if isinstance(v, list):
                            for item in v:
                                parts.append(f"{k}={item}")
                        else:
                            parts.append(f"{k}={v}")
                    new_query = "&".join(parts)
                    return parsed._replace(query=new_query).geturl()
            except Exception:
                pass
            return value

        def redact_jwt_in_value(value: str) -> str:
            """Redact JWT patterns found in string values.
            Covers: JWT at start, after space, after Bearer prefix."""
            if not isinstance(value, str):
                return value
            # Strip "Bearer " prefix if present, then check for JWT
            stripped = value
            if stripped.startswith('Bearer '):
                stripped = stripped[7:]
            
            # Find and replace JWT patterns
            matches = JWT_PATTERN.findall(stripped)
            if matches:
                redacted = stripped
                for match in matches:
                    redacted = redacted.replace(match, '[REDACTED]')
                # Put back "Bearer " prefix if it was originally there
                if value.startswith('Bearer '):
                    redacted = 'Bearer ' + redacted
                return redacted
            
            # Also check the full original value (in case JWT is at start without Bearer)
            matches2 = JWT_PATTERN.findall(value)
            if matches2:
                redacted = value
                for match in matches2:
                    redacted = redacted.replace(match, '[REDACTED]')
                return redacted
            
            return value

        def redact_url_credentials(value: str) -> str:
            """Redact credentials from database/URL connection strings."""
            if not isinstance(value, str):
                return value
            # Expanded URL protocols beyond postgresql/mysql/redis/mongodb
            url_protocols = [
                'postgresql', 'mysql', 'mysql2', 'mariadb', 'postgres',
                'redis', 'rediss',
                'mongodb', 'mongo', 'mongosh',
                'sqlite', 'sqlite3',
                'ftp', 'sftp',
                'smb', 'cifs',
                'psql',
            ]
            for protocol in url_protocols:
                # Match protocol://user:pass@host and protocol://:password@host patterns
                pattern = rf'{protocol}://([^:@/]*):?([^@]+)@'
                value = re.sub(pattern, f'{protocol}://[REDACTED]:[REDACTED]@', value)
            return value

        def redact_list_items(value):
            """Redact sensitive items in lists."""
            if isinstance(value, list):
                return [redact_sensitive_item(item) for item in value]
            return value

        def redact_sensitive_item(value):
            """Redact a single list item if it contains sensitive data."""
            if isinstance(value, str):
                # Check for JWT pattern (after stripping Bearer if present)
                jwt_result = redact_jwt_in_value(value)
                if jwt_result != value:
                    return jwt_result
                # Check if it's a URL with query params
                try:
                    parsed = urlparse(value)
                    if parsed.scheme and parsed.query:
                        redacted = redact_query_params(value)
                        if redacted != value:
                            return redacted
                except Exception:
                    pass
                # Check for credential patterns in URL (covers mysql2, mysql, redis, mongodb, etc.)
                if re.match(r'^(postgresql|mysql|mariadb|mongodb|redis|mysql2)://', value, re.IGNORECASE):
                    redacted = redact_url_credentials(value)
                    if redacted != value:
                        return redacted
            elif isinstance(value, dict):
                return AuditLogger._redact_sensitive(value)
            return value

        sensitive_keys = {"password", "secret", "api_key", "token", "credential", "pin", "passcode", "otp"}
        result = {}
        
        for key, value in details.items():
            key_lower = key.lower()
            
            # 1. Key-based redaction - substring matching for broader coverage
            if any(s in key_lower for s in ('password', 'secret', 'api_key', 'apikey', 'token', 'credential', 'pin', 'passcode', 'otp')):
                result[key] = "[REDACTED]"
            # 2. Explicit credential key patterns
            elif key_lower in ('api_key', 'app_key', 'client_secret', 'auth_secret', 'access_token'):
                result[key] = "[REDACTED]"
            # 3. Dict values (recursive redaction)
            elif isinstance(value, dict):
                result[key] = AuditLogger._redact_sensitive(value)
            # 4. List values (redact each item)
            elif isinstance(value, list):
                result[key] = redact_list_items(value)
            # 5. URL query string redaction (values containing '?')
            elif isinstance(value, str) and '?' in value:
                result[key] = redact_query_params(value)
            # 6. URL protocol/credential redaction (before JWT check so protocol prefixes are handled)
            elif isinstance(value, str) and (
                value.startswith(('postgresql://', 'mysql://', 'mariadb://', 'mongodb://', 'redis://', 'mysql2://', 'psql://'))
                or re.match(r'^(postgresql|mysql|mariadb|mongodb|redis|mysql2|psql)://', value, re.IGNORECASE)
            ):
                result[key] = redact_url_credentials(value)
            # 7. JWT detection in string values (at start, after space, after Bearer)
            elif isinstance(value, str):
                result[key] = redact_jwt_in_value(value)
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