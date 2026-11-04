from elara.bootstrap import HardwareProfile, ModelRecommendation, ModelSelector


def hardware(ram=8.0, vram=8.0):
    return HardwareProfile("Test CPU", 8, ram, "AMD", "Test GPU", vram, "AMD64", 100.0)


def test_model_selector_returns_recommendation():
    recommendation = ModelSelector().select(hardware())

    assert isinstance(recommendation, ModelRecommendation)
    assert recommendation.model_name
    assert recommendation.provider == "ollama"
    assert recommendation.estimated_ram_gb > 0


def test_model_selector_has_low_resource_fallback():
    recommendation = ModelSelector().select(hardware(ram=4.0, vram=0.0))

    assert recommendation.model_name == "qwen2.5:1.5b"
    assert recommendation.gpu_required is False


def test_model_selector_prefers_configured_installed_model():
    recommendation = ModelSelector().select(
        hardware(), preferred_model="configured:latest",
        installed_models=("configured:latest", "qwen2.5:7b"),
    )

    assert recommendation.model_name == "configured:latest"


def test_model_selector_uses_compatible_installed_fallback_for_missing_config():
    recommendation = ModelSelector().select(
        hardware(ram=16.0, vram=8.0), preferred_model="missing:latest",
        installed_models=("qwen2.5:7b",),
    )

    assert recommendation.model_name == "qwen2.5:7b"
    assert recommendation.reason == "Compatible installed model selected."
