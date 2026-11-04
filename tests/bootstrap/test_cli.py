from elara.bootstrap.__main__ import build_parser, main


def test_cli_parser_defaults():
    parser = build_parser()
    args = parser.parse_args([])

    assert args.device_name == "ELARA Phone"
    assert args.device_type == "phone"
    assert args.ollama_url == "http://127.0.0.1:11434"
    assert args.install_model is False
    assert args.state_path == "data/bootstrap_state.json"


def test_cli_parser_custom_options():
    parser = build_parser()
    args = parser.parse_args([
        "--device-name", "My Phone",
        "--device-type", "android",
        "--ollama-url", "http://192.168.1.3:11434",
        "--install-model",
        "--state-path", "custom/state.json",
    ])

    assert args.device_name == "My Phone"
    assert args.device_type == "android"
    assert args.ollama_url == "http://192.168.1.3:11434"
    assert args.install_model is True
    assert args.state_path == "custom/state.json"


def test_bootstrap_cli_returns_failure(monkeypatch, capsys):
    class FakeResult:
        stage = type("Stage", (), {"value": "model_installation"})()
        success = False
        environment = None
        hardware = None
        model = None
        error = "Selected model is not installed."

    class FakeState:
        ready_for_command = False

    class FakeRun:
        result = FakeResult()
        state = FakeState()

    class FakeController:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

        def run(self, **kwargs):
            return FakeRun()

    monkeypatch.setattr(
        "elara.bootstrap.__main__.BootstrapController",
        FakeController,
    )

    code = main([])

    assert code == 1
    assert "Bootstrap is not ready." in capsys.readouterr().out


def test_bootstrap_cli_returns_ready(monkeypatch, capsys):
    class FakeResult:
        stage = type("Stage", (), {"value": "ready"})()
        success = True
        environment = None
        hardware = None
        model = None
        error = None

    class FakeState:
        ready_for_command = True

    class FakeRun:
        result = FakeResult()
        state = FakeState()

    class FakeController:
        def __init__(self, *args, **kwargs):
            pass

        def run(self, **kwargs):
            return FakeRun()

    monkeypatch.setattr(
        "elara.bootstrap.__main__.BootstrapController",
        FakeController,
    )

    code = main([])

    assert code == 0
    assert "READY FOR COMMAND" in capsys.readouterr().out
