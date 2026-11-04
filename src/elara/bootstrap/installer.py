from dataclasses import dataclass
import json
from urllib.error import URLError
import urllib.request

from .models import ModelRecommendation


@dataclass(frozen=True)
class ModelStatus:
    model_name: str
    ollama_available: bool
    installed: bool
    error: str | None = None


@dataclass(frozen=True)
class ModelInventory:
    ollama_available: bool
    models: tuple[str, ...] = ()
    error: str | None = None


class ModelInstaller:
    def __init__(
        self,
        ollama_url: str = "http://127.0.0.1:11434",
        magnitude_url: str = "http://127.0.0.1:11435",
    ):
        self.ollama_url = ollama_url.rstrip("/")
        self.magnitude_url = magnitude_url.rstrip("/")

    def discover_models(self) -> ModelInventory:
        """Return the validated model inventory exposed by Ollama."""
        try:
            request = urllib.request.Request(
                f"{self.ollama_url}/api/tags",
                method="GET",
            )
            with urllib.request.urlopen(request, timeout=3) as response:
                data = json.loads(response.read().decode("utf-8"))

            if not isinstance(data, dict) or not isinstance(
                data.get("models"), list
            ):
                return ModelInventory(
                    ollama_available=True,
                    error="Invalid Ollama model inventory response",
                )

            models = []
            for item in data["models"]:
                if not isinstance(item, dict):
                    return ModelInventory(
                        ollama_available=True,
                        error="Invalid Ollama model inventory response",
                    )
                name = item.get("name")
                if not isinstance(name, str) or not name.strip():
                    return ModelInventory(
                        ollama_available=True,
                        error="Invalid Ollama model inventory response",
                    )
                models.append(name.strip())

            return ModelInventory(
                ollama_available=True,
                models=tuple(dict.fromkeys(models)),
            )
        except (OSError, TimeoutError, URLError, ValueError) as exc:
            return ModelInventory(
                ollama_available=False,
                error=f"Ollama is unavailable: {exc}",
            )

    def check(self, recommendation: ModelRecommendation) -> ModelStatus:
        inventory = self.discover_models()
        if not inventory.ollama_available:
            return ModelStatus(
                model_name=recommendation.model_name,
                ollama_available=False,
                installed=False,
                error=inventory.error,
            )

        return ModelStatus(
            model_name=recommendation.model_name,
            ollama_available=True,
            installed=recommendation.model_name in inventory.models,
            error=inventory.error,
        )

    def install(self, recommendation: ModelRecommendation) -> ModelStatus:
        status = self.check(recommendation)

        if status.installed:
            return status

        if not status.ollama_available:
            return status

        try:
            payload = json.dumps(
                {
                    "name": recommendation.model_name,
                    "stream": False,
                }
            ).encode("utf-8")

            request = urllib.request.Request(
                f"{self.ollama_url}/api/pull",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )

            with urllib.request.urlopen(request, timeout=3600) as response:
                data = json.loads(response.read().decode("utf-8"))

            if not isinstance(data, dict):
                return ModelStatus(
                    model_name=recommendation.model_name,
                    ollama_available=True,
                    installed=False,
                    error="Invalid Ollama pull response",
                )

            if data.get("error"):
                return ModelStatus(
                    model_name=recommendation.model_name,
                    ollama_available=True,
                    installed=False,
                    error=str(data["error"]),
                )

            return self.check(recommendation)

        except (OSError, TimeoutError, URLError, ValueError) as exc:
            return ModelStatus(
                model_name=recommendation.model_name,
                ollama_available=True,
                installed=False,
                error=str(exc),
            )

    def _ollama_available(self) -> bool:
        """Compatibility helper for callers using the original private API."""
        return self.discover_models().ollama_available

    def discover_magnitude_models(self) -> ModelInventory:
        """Return the validated model inventory exposed by Magnitude."""
        try:
            request = urllib.request.Request(
                f"{self.magnitude_url}/v1/models",
                method="GET",
            )
            with urllib.request.urlopen(request, timeout=3) as response:
                data = json.loads(response.read().decode("utf-8"))

            if not isinstance(data, dict) or not isinstance(
                data.get("data"), list
            ):
                return ModelInventory(
                    ollama_available=True,
                    error="Invalid Magnitude model inventory response",
                )

            models = []
            for item in data["data"]:
                if not isinstance(item, dict):
                    return ModelInventory(
                        ollama_available=True,
                        error="Invalid Magnitude model inventory response",
                    )
                name = item.get("id")
                if not isinstance(name, str) or not name.strip():
                    return ModelInventory(
                        ollama_available=True,
                        error="Invalid Magnitude model inventory response",
                    )
                models.append(name.strip())

            return ModelInventory(
                ollama_available=True,
                models=tuple(dict.fromkeys(models)),
            )
        except (OSError, TimeoutError, URLError, ValueError) as exc:
            return ModelInventory(
                ollama_available=False,
                error=f"Magnitude is unavailable: {exc}",
            )

    def magnitude_pull(self, model_name: str) -> ModelStatus:
        """Pull a model into Magnitude via CLI or API."""
        # Try API first
        try:
            payload = json.dumps(
                {
                    "model": model_name,
                    "stream": False,
                }
            ).encode("utf-8")

            request = urllib.request.Request(
                f"{self.magnitude_url}/v1/pull",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )

            with urllib.request.urlopen(request, timeout=3600) as response:
                data = json.loads(response.read().decode("utf-8"))

            if not isinstance(data, dict):
                return ModelStatus(
                    model_name=model_name,
                    ollama_available=True,
                    installed=False,
                    error="Invalid Magnitude pull response",
                )

            if data.get("error"):
                return ModelStatus(
                    model_name=model_name,
                    ollama_available=True,
                    installed=False,
                    error=str(data["error"]),
                )

            inventory = self.discover_magnitude_models()
            return ModelStatus(
                model_name=model_name,
                ollama_available=inventory.ollama_available,
                installed=model_name in inventory.models,
                error=inventory.error,
            )
        except (OSError, TimeoutError, URLError, ValueError) as exc:
            return ModelStatus(
                model_name=model_name,
                ollama_available=False,
                installed=False,
                error=str(exc),
            )
