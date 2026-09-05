from dataclasses import dataclass
import json
import subprocess
import urllib.request

from .models import ModelRecommendation


@dataclass(frozen=True)
class ModelStatus:
    model_name: str
    ollama_available: bool
    installed: bool
    error: str | None = None


class ModelInstaller:
    def __init__(self, ollama_url: str = "http://127.0.0.1:11434"):
        self.ollama_url = ollama_url.rstrip("/")

    def check(self, recommendation: ModelRecommendation) -> ModelStatus:
        if not self._ollama_available():
            return ModelStatus(
                model_name=recommendation.model_name,
                ollama_available=False,
                installed=False,
                error="Ollama is not available",
            )

        try:
            request = urllib.request.Request(
                f"{self.ollama_url}/api/tags",
                method="GET",
            )

            with urllib.request.urlopen(request, timeout=3) as response:
                data = json.loads(response.read().decode("utf-8"))

            models = [
                item.get("name", "")
                for item in data.get("models", [])
            ]

            installed = recommendation.model_name in models

            return ModelStatus(
                model_name=recommendation.model_name,
                ollama_available=True,
                installed=installed,
            )

        except Exception as exc:
            return ModelStatus(
                model_name=recommendation.model_name,
                ollama_available=True,
                installed=False,
                error=str(exc),
            )

    def install(self, recommendation: ModelRecommendation) -> ModelStatus:
        status = self.check(recommendation)

        if status.installed:
            return status

        if not status.ollama_available:
            return status

        try:
            result = subprocess.run(
                [
                    "ollama",
                    "pull",
                    recommendation.model_name,
                ],
                capture_output=True,
                text=True,
                timeout=3600,
            )

            if result.returncode != 0:
                return ModelStatus(
                    model_name=recommendation.model_name,
                    ollama_available=True,
                    installed=False,
                    error=result.stderr.strip()
                    or "Ollama model installation failed",
                )

            return self.check(recommendation)

        except FileNotFoundError:
            return ModelStatus(
                model_name=recommendation.model_name,
                ollama_available=False,
                installed=False,
                error="Ollama executable was not found",
            )

        except Exception as exc:
            return ModelStatus(
                model_name=recommendation.model_name,
                ollama_available=True,
                installed=False,
                error=str(exc),
            )

    def _ollama_available(self) -> bool:
        try:
            request = urllib.request.Request(
                f"{self.ollama_url}/api/tags",
                method="GET",
            )

            with urllib.request.urlopen(request, timeout=3):
                return True

        except Exception:
            return False
