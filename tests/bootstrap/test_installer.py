from elara.bootstrap import ModelInstaller, ModelRecommendation, ModelStatus


def test_model_installer_reports_unavailable_ollama():
    installer = ModelInstaller(
        "http://127.0.0.1:1"
    )

    recommendation = ModelRecommendation(
        model_name="test-model",
        provider="ollama",
        reason="test",
        estimated_ram_gb=2.0,
        gpu_required=False,
    )

    status = installer.check(recommendation)

    assert isinstance(status, ModelStatus)
    assert status.model_name == "test-model"
    assert status.ollama_available is False
    assert status.installed is False
    assert status.error


def test_model_status_is_immutable():
    status = ModelStatus(
        model_name="test-model",
        ollama_available=True,
        installed=True,
    )

    try:
        status.installed = False
        assert False, "ModelStatus should be immutable"
    except AttributeError:
        pass
