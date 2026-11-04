import json

from elara.bootstrap import (
    BootstrapConfig,
    Configurator,
    EnvironmentProfile,
    HardwareProfile,
    ModelRecommendation,
)


def test_configurator_builds_config():
    environment = EnvironmentProfile(
        os_name="Windows",
        os_version="test",
        architecture="AMD64",
        python_version="3.14",
        cpu_count=8,
        memory_gb=8.0,
        disk_free_gb=100.0,
        hostname="test-machine",
        network_available=True,
    )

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

    model = ModelRecommendation(
        model_name="qwen2.5:7b",
        provider="ollama",
        reason="test",
        estimated_ram_gb=6.0,
        gpu_required=False,
    )

    config = Configurator().build(
        environment,
        hardware,
        model,
    )

    assert isinstance(config, BootstrapConfig)
    assert config.environment["os_name"] == "Windows"
    assert config.hardware["gpu_model"] == "Test GPU"
    assert config.model["model_name"] == "qwen2.5:7b"
    assert config.ollama_url == "http://127.0.0.1:11434"
    assert config.bootstrap_version == "0.6"


def test_configurator_saves_json(tmp_path):
    environment = EnvironmentProfile(
        os_name="Windows",
        os_version="test",
        architecture="AMD64",
        python_version="3.14",
        cpu_count=4,
        memory_gb=8.0,
        disk_free_gb=50.0,
        hostname="test",
        network_available=True,
    )

    hardware = HardwareProfile(
        cpu_model="Test CPU",
        cpu_cores=4,
        ram_gb=8.0,
        gpu_vendor="Unknown",
        gpu_model="Unknown GPU",
        gpu_vram_gb=0.0,
        architecture="AMD64",
        disk_free_gb=50.0,
    )

    model = ModelRecommendation(
        model_name="qwen2.5:1.5b",
        provider="ollama",
        reason="test",
        estimated_ram_gb=2.0,
        gpu_required=False,
    )

    config = Configurator().build(
        environment,
        hardware,
        model,
        "http://localhost:11434",
    )

    path = Configurator().save(
        config,
        tmp_path / "bootstrap.json",
    )

    data = json.loads(path.read_text(encoding="utf-8"))

    assert path.exists()
    assert data["model"]["model_name"] == "qwen2.5:1.5b"
    assert data["ollama_url"] == "http://localhost:11434"
