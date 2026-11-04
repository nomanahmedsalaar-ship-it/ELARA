from dataclasses import dataclass, replace

from .hardware import HardwareProfile


@dataclass(frozen=True)
class ModelRecommendation:
    model_name: str
    provider: str
    reason: str
    estimated_ram_gb: float
    gpu_required: bool


class ModelSelector:
    def select(
        self,
        hardware: HardwareProfile,
        *,
        preferred_model: str = "",
        installed_models: tuple[str, ...] = (),
    ) -> ModelRecommendation:
        """Select a configured or already-present compatible Ollama model."""
        candidates = self.candidates(hardware)
        installed = set(installed_models)

        if preferred_model and preferred_model in installed:
            return replace(
                candidates[0],
                model_name=preferred_model,
                reason="Configured ELARA model is already installed.",
            )

        for candidate in candidates:
            if candidate.model_name in installed:
                return replace(
                    candidate,
                    reason="Compatible installed model selected.",
                )

        return candidates[0]

    def candidates(
        self,
        hardware: HardwareProfile,
    ) -> tuple[ModelRecommendation, ...]:
        ram = hardware.ram_gb
        vram = hardware.gpu_vram_gb

        if ram >= 16 and vram >= 8:
            return (
                ModelRecommendation(
                    model_name="qwen2.5:14b",
                    provider="ollama",
                    reason="High RAM and GPU VRAM available.",
                    estimated_ram_gb=10.0,
                    gpu_required=False,
                ),
                self._moderate_model(),
                self._cpu_model(),
                self._minimum_model(),
            )

        if ram >= 8 and vram >= 6:
            return (
                self._moderate_model(),
                self._cpu_model(),
                self._minimum_model(),
            )

        if ram >= 8:
            return (self._cpu_model(), self._minimum_model())

        return (self._minimum_model(),)

    @staticmethod
    def _moderate_model() -> ModelRecommendation:
        return ModelRecommendation(
            model_name="qwen2.5:7b",
            provider="ollama",
            reason="Suitable for 8GB+ RAM with a 6GB+ GPU.",
            estimated_ram_gb=6.0,
            gpu_required=False,
        )

    @staticmethod
    def _cpu_model() -> ModelRecommendation:
        return ModelRecommendation(
            model_name="llama3.2:3b",
            provider="ollama",
            reason="Lightweight model selected for limited GPU resources.",
            estimated_ram_gb=3.0,
            gpu_required=False,
        )

    @staticmethod
    def _minimum_model() -> ModelRecommendation:
        return ModelRecommendation(
            model_name="qwen2.5:1.5b",
            provider="ollama",
            reason="Minimum-resource fallback model.",
            estimated_ram_gb=2.0,
            gpu_required=False,
        )
