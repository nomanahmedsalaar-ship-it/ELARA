from dataclasses import dataclass

from .hardware import HardwareProfile


@dataclass(frozen=True)
class ModelRecommendation:
    model_name: str
    provider: str
    reason: str
    estimated_ram_gb: float
    gpu_required: bool


class ModelSelector:
    def select(self, hardware: HardwareProfile) -> ModelRecommendation:
        ram = hardware.ram_gb
        vram = hardware.gpu_vram_gb

        # High-resource machine
        if ram >= 16 and vram >= 8:
            return ModelRecommendation(
                model_name="qwen2.5:14b",
                provider="ollama",
                reason="High RAM and GPU VRAM available.",
                estimated_ram_gb=10.0,
                gpu_required=False,
            )

        # Moderate GPU machine
        if ram >= 8 and vram >= 6:
            return ModelRecommendation(
                model_name="qwen2.5:7b",
                provider="ollama",
                reason="Suitable for 8GB+ RAM with a 6GB+ GPU.",
                estimated_ram_gb=6.0,
                gpu_required=False,
            )

        # CPU / low-resource fallback
        if ram >= 8:
            return ModelRecommendation(
                model_name="llama3.2:3b",
                provider="ollama",
                reason="Lightweight model selected for limited GPU resources.",
                estimated_ram_gb=3.0,
                gpu_required=False,
            )

        return ModelRecommendation(
            model_name="qwen2.5:1.5b",
            provider="ollama",
            reason="Minimum-resource fallback model.",
            estimated_ram_gb=2.0,
            gpu_required=False,
        )
