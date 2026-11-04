from dataclasses import asdict, dataclass
import json
from pathlib import Path

from .environment import EnvironmentProfile
from .hardware import HardwareProfile
from .models import ModelRecommendation


@dataclass(frozen=True)
class BootstrapConfig:
    environment: dict
    hardware: dict
    model: dict
    ollama_url: str
    magnitude_url: str
    bootstrap_version: str = "0.6"


class Configurator:
    def build(
        self,
        environment: EnvironmentProfile,
        hardware: HardwareProfile,
        model: ModelRecommendation,
        ollama_url: str = "http://127.0.0.1:11434",
        magnitude_url: str = "http://127.0.0.1:11435",
    ) -> BootstrapConfig:
        return BootstrapConfig(
            environment=asdict(environment),
            hardware=asdict(hardware),
            model=asdict(model),
            ollama_url=ollama_url.rstrip("/"),
            magnitude_url=magnitude_url.rstrip("/"),
        )

    def save(
        self,
        config: BootstrapConfig,
        path: str | Path,
    ) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)

        target.write_text(
            json.dumps(
                asdict(config),
                indent=2,
            ),
            encoding="utf-8",
        )

        return target
