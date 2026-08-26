from dataclasses import dataclass
import os


@dataclass(frozen=True)
class ElaraSettings:
    environment: str = "development"
    app_name: str = "ELARA"
    log_level: str = "INFO"
    ollama_url: str = "http://127.0.0.1:11434"
    default_model: str = ""
    memory_path: str = "data/memories.json"

    @classmethod
    def from_environment(cls) -> "ElaraSettings":
        return cls(
            environment=os.getenv("ELARA_ENV", "development"),
            app_name=os.getenv("ELARA_APP_NAME", "ELARA"),
            log_level=os.getenv("ELARA_LOG_LEVEL", "INFO"),
            ollama_url=os.getenv(
                "ELARA_OLLAMA_URL",
                "http://127.0.0.1:11434",
            ),
            default_model=os.getenv("ELARA_DEFAULT_MODEL", ""),
            memory_path=os.getenv(
                "ELARA_MEMORY_PATH",
                "data/memories.json",
            ),
        )
