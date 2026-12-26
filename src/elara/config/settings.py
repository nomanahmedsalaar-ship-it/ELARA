from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import TYPE_CHECKING

from elara.paths import get_data_dir

# Load environment variables from .env file (if present)
_env_path = Path(__file__).resolve().parent.parent.parent.parent / ".env"
if _env_path.exists():
    from dotenv import load_dotenv
    load_dotenv(_env_path)


def _make_whatsapp_settings() -> "WhatsAppSettings":
    from elara.channels.whatsapp.config import WhatsAppSettings
    return WhatsAppSettings()


@dataclass(frozen=True)
class ElaraSettings:
    environment: str = "development"
    app_name: str = "ELARA"
    log_level: str = "INFO"

    primary_provider: str = "ollama"
    fallback_provider: str = ""
    default_provider: str = "ollama"  # legacy alias

    ollama_url: str = "http://127.0.0.1:11434"
    ollama_timeout: int = 180
    magnitude_url: str = ""
    default_model: str = "qwen2.5:1.5b"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_live_model: str = "gemini-2.5-flash-native-audio-latest"

    freellm_base_url: str = ""
    freellm_model: str = ""
    freellm_api_key: str = ""
    freellm_timeout: int = 180

    memory_path: str = field(default_factory=lambda: str(get_data_dir() / "memories.json"))

    # WhatsApp channel settings (optional, independent) - lazy import to avoid circular deps
    whatsapp: "WhatsAppSettings" = field(default_factory=lambda: _make_whatsapp_settings())

    @classmethod
    def from_environment(cls) -> "ElaraSettings":
        from elara.channels.whatsapp.config import WhatsAppSettings as _WS

        return cls(
            environment=os.getenv("ELARA_ENV", "development"),
            app_name=os.getenv("ELARA_APP_NAME", "ELARA"),
            log_level=os.getenv("ELARA_LOG_LEVEL", "INFO"),
            primary_provider=os.getenv("ELARA_PRIMARY_PROVIDER", os.getenv("ELARA_DEFAULT_PROVIDER", "ollama")).strip().lower(),
            fallback_provider=os.getenv("ELARA_FALLBACK_PROVIDER", "").strip().lower(),
            default_provider=os.getenv("ELARA_DEFAULT_PROVIDER", "ollama").strip().lower(),
            ollama_url=os.getenv(
                "ELARA_OLLAMA_URL",
                "http://127.0.0.1:11434",
            ),
            ollama_timeout=int(os.getenv("ELARA_OLLAMA_TIMEOUT", "180")),
            magnitude_url=os.getenv(
                "ELARA_MAGNITUDE_URL",
                "",
            ),
            default_model=os.getenv(
                "ELARA_DEFAULT_MODEL",
                "qwen2.5:1.5b",
            ),
            gemini_api_key=os.getenv(
                "GEMINI_API_KEY",
                "",
            ),
            gemini_model=os.getenv(
                "GEMINI_MODEL",
                "gemini-2.5-flash",
            ),
            gemini_live_model=os.getenv(
                "GEMINI_LIVE_MODEL",
                "gemini-2.5-flash-native-audio-latest",
            ),
            freellm_base_url=os.getenv(
                "ELARA_FREE_LLM_BASE_URL",
                "",
            ),
            freellm_model=os.getenv(
                "ELARA_FREE_LLM_MODEL",
                "",
            ),
            freellm_api_key=os.getenv(
                "ELARA_FREE_LLM_API_KEY",
                "",
            ),
            freellm_timeout=int(os.getenv("ELARA_FREE_LLM_TIMEOUT", "180")),
            memory_path=os.getenv(
                "ELARA_MEMORY_PATH",
                str(get_data_dir() / "memories.json"),
            ),
            whatsapp=_WS.from_environment(),
        )