from elara.bootstrap import (
    HardwareProfile,
    ModelRecommendation,
    ModelSelector,
)


def test_model_selector_returns_recommendation():
    hardware = HardwareProfile(
        cpu_model="Test CPU",
        cpu_cores=8,
        ram_gb=8.0,
        gpu_vendor="AMD",
        gpu_model="Test GPU",
        gpu_vram_gb=8.0,
        architecture="AMD64",
        disk_free_gb=100.0,
    )

    recommendation = ModelSelector().select(hardware)

    assert isinstance(recommendation, ModelRecommendation)
    assert recommendation.model_name
    assert recommendation.provider == "ollama"
    assert recommendation.estimated_ram_gb > 0


def test_model_selector_has_low_resource_fallback():
    hardware = HardwareProfile(
        cpu_model="Low Resource CPU",
        cpu_cores=2,
        ram_gb=4.0,
        gpu_vendor="Unknown",
        gpu_model="Unknown GPU",
        gpu_vram_gb=0.0,
        architecture="AMD64",
        disk_free_gb=20.0,
    )

    recommendation = ModelSelector().select(hardware)

    assert recommendation.model_name == "qwen2.5:1.5b"
    assert recommendation.gpu_required is False
