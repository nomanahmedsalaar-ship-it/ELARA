from elara.bootstrap import ModelInstaller, ModelRecommendation, ModelStatus


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        import json
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def recommendation():
    return ModelRecommendation("test-model", "ollama", "test", 2.0, False)


def test_model_installer_reports_unavailable_ollama():
    status = ModelInstaller("http://127.0.0.1:1").check(recommendation())

    assert isinstance(status, ModelStatus)
    assert status.model_name == "test-model"
    assert status.ollama_available is False
    assert status.installed is False
    assert status.error


def test_model_status_is_immutable():
    status = ModelStatus("test-model", True, True)
    try:
        status.installed = False
        assert False, "ModelStatus should be immutable"
    except AttributeError:
        pass


def test_model_installer_discovers_available_models(monkeypatch):
    monkeypatch.setattr("elara.bootstrap.installer.urllib.request.urlopen",
        lambda *args, **kwargs: FakeResponse({"models": [
            {"name": "qwen2.5:7b"}, {"name": "llama3.2:3b"}]}))

    inventory = ModelInstaller().discover_models()

    assert inventory.ollama_available is True
    assert inventory.models == ("qwen2.5:7b", "llama3.2:3b")


def test_model_installer_reports_invalid_inventory(monkeypatch):
    monkeypatch.setattr("elara.bootstrap.installer.urllib.request.urlopen",
        lambda *args, **kwargs: FakeResponse({"models": "not-a-list"}))

    inventory = ModelInstaller().discover_models()

    assert inventory.ollama_available is True
    assert inventory.models == ()
    assert inventory.error == "Invalid Ollama model inventory response"


def test_model_installer_reuses_already_installed_model(monkeypatch):
    monkeypatch.setattr("elara.bootstrap.installer.urllib.request.urlopen",
        lambda *args, **kwargs: FakeResponse({"models": [{"name": "test-model"}]}))

    status = ModelInstaller().install(recommendation())

    assert status.installed is True


def test_model_installer_verifies_successful_pull(monkeypatch):
    tag_calls = 0

    def urlopen(request, **kwargs):
        nonlocal tag_calls
        if request.full_url.endswith("/api/pull"):
            return FakeResponse({"status": "success"})
        tag_calls += 1
        models = [] if tag_calls == 1 else [{"name": "test-model"}]
        return FakeResponse({"models": models})

    monkeypatch.setattr("elara.bootstrap.installer.urllib.request.urlopen", urlopen)
    status = ModelInstaller().install(recommendation())

    assert status.installed is True
    assert tag_calls == 2


def test_model_installer_rejects_pull_not_verified(monkeypatch):
    def urlopen(request, **kwargs):
        if request.full_url.endswith("/api/pull"):
            return FakeResponse({"status": "success"})
        return FakeResponse({"models": []})

    monkeypatch.setattr("elara.bootstrap.installer.urllib.request.urlopen", urlopen)
    status = ModelInstaller().install(recommendation())

    assert status.installed is False


def test_model_installer_reports_pull_failure(monkeypatch):
    def urlopen(request, **kwargs):
        if request.full_url.endswith("/api/pull"):
            return FakeResponse({"error": "pull failed"})
        return FakeResponse({"models": []})

    monkeypatch.setattr("elara.bootstrap.installer.urllib.request.urlopen", urlopen)
    status = ModelInstaller().install(recommendation())

    assert status.installed is False
    assert status.error == "pull failed"
