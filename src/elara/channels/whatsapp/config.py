"""
WhatsApp Channel Configuration for ELARA.

Defines settings for the optional WhatsApp self-chat channel.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class WhatsAppSettings:
    """Configuration for the WhatsApp self-chat channel."""
    
    # Core enable flag
    enabled: bool = False
    
    # Worker process (neonize) settings
    worker_port: int = 8081
    worker_host: str = "127.0.0.1"
    
    # Authentication tokens (loaded from SecurityEngine vault at runtime)
    verify_token: str = ""      # For webhook verification (FastAPI → worker)
    access_token: str = ""      # For worker API calls (FastAPI ↔ worker)
    
    # Session & media storage
    session_db: Path = Path("~/.elara/whatsapp/session.db").expanduser()
    media_dir: Path = Path("~/.elara/whatsapp/media").expanduser()
    
    # Sender verification
    allowed_jids: list[str] = field(default_factory=list)  # Empty = allow all self-chat
    
    # Message formatting
    reply_prefix: str = "☤ *ELARA*\n────────────\n"
    max_message_length: int = 4096
    chunk_delay_ms: int = 300
    
    # Voice messages
    voice_enabled: bool = True
    voice_sample_rate: int = 48000
    voice_channels: int = 1
    
    # Session map TTL
    session_ttl_hours: int = 24
    
    # Health check interval
    health_check_interval_seconds: int = 10
    
    @classmethod
    def from_environment(cls) -> "WhatsAppSettings":
        """Create settings from environment variables."""
        import os
        
        def parse_bool(value: str) -> bool:
            return value.strip().lower() in ("true", "1", "yes", "on")
        
        def parse_list(value: str) -> list[str]:
            if not value.strip():
                return []
            return [x.strip() for x in value.split(",") if x.strip()]
        
        # Expand paths
        session_db = Path(os.getenv("ELARA_WHATSAPP_SESSION_DB", "~/.elara/whatsapp/session.db")).expanduser()
        media_dir = Path(os.getenv("ELARA_WHATSAPP_MEDIA_DIR", "~/.elara/whatsapp/media")).expanduser()
        
        return cls(
            enabled=parse_bool(os.getenv("ELARA_WHATSAPP_ENABLED", "false")),
            worker_port=int(os.getenv("ELARA_WHATSAPP_WORKER_PORT", "8081")),
            worker_host=os.getenv("ELARA_WHATSAPP_WORKER_HOST", "127.0.0.1"),
            verify_token=os.getenv("ELARA_WHATSAPP_VERIFY_TOKEN", ""),
            access_token=os.getenv("ELARA_WHATSAPP_ACCESS_TOKEN", ""),
            session_db=session_db,
            media_dir=media_dir,
            allowed_jids=parse_list(os.getenv("ELARA_WHATSAPP_ALLOWED_JIDS", "")),
            reply_prefix=os.getenv("ELARA_WHATSAPP_REPLY_PREFIX", "☤ *ELARA*\n────────────\n"),
            max_message_length=int(os.getenv("ELARA_WHATSAPP_MAX_MESSAGE_LENGTH", "4096")),
            chunk_delay_ms=int(os.getenv("ELARA_WHATSAPP_CHUNK_DELAY_MS", "300")),
            voice_enabled=parse_bool(os.getenv("ELARA_WHATSAPP_VOICE_ENABLED", "true")),
            voice_sample_rate=int(os.getenv("ELARA_WHATSAPP_VOICE_SAMPLE_RATE", "48000")),
            voice_channels=int(os.getenv("ELARA_WHATSAPP_VOICE_CHANNELS", "1")),
            session_ttl_hours=int(os.getenv("ELARA_WHATSAPP_SESSION_TTL_HOURS", "24")),
            health_check_interval_seconds=int(os.getenv("ELARA_WHATSAPP_HEALTH_CHECK_INTERVAL", "10")),
        )
    
    def validate(self) -> list[str]:
        """Validate settings and return list of errors (empty if valid)."""
        errors = []
        
        if self.enabled:
            if not self.verify_token or len(self.verify_token) < 32:
                errors.append("ELARA_WHATSAPP_VERIFY_TOKEN must be at least 32 characters")
            if not self.access_token or len(self.access_token) < 32:
                errors.append("ELARA_WHATSAPP_ACCESS_TOKEN must be at least 32 characters")
            if self.worker_port < 1 or self.worker_port > 65535:
                errors.append("ELARA_WHATSAPP_WORKER_PORT must be 1-65535")
            if self.max_message_length < 100 or self.max_message_length > 10000:
                errors.append("ELARA_WHATSAPP_MAX_MESSAGE_LENGTH must be 100-10000")
            if self.chunk_delay_ms < 0 or self.chunk_delay_ms > 5000:
                errors.append("ELARA_WHATSAPP_CHUNK_DELAY_MS must be 0-5000")
        
        return errors