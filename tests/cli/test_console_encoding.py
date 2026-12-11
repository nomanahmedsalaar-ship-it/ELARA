from io import BytesIO, TextIOWrapper

from rich.console import Console

from elara.cli import formatters


def test_standard_streams_are_reconfigured_for_utf8(monkeypatch):
    stdout_bytes = BytesIO()
    stderr_bytes = BytesIO()
    stdout = TextIOWrapper(stdout_bytes, encoding="ascii", errors="strict")
    stderr = TextIOWrapper(stderr_bytes, encoding="ascii", errors="strict")
    monkeypatch.setattr(formatters.sys, "stdout", stdout)
    monkeypatch.setattr(formatters.sys, "stderr", stderr)

    formatters._configure_standard_streams()

    Console(file=stdout, force_terminal=False).print("ELARA — سلام 🌍")
    Console(file=stderr, force_terminal=False).print("Error — خطا")

    stdout.flush()
    stderr.flush()
    assert "ELARA — سلام 🌍" in stdout_bytes.getvalue().decode("utf-8")
    assert "Error — خطا" in stderr_bytes.getvalue().decode("utf-8")


def test_standard_stream_configuration_tolerates_streams_without_reconfigure(monkeypatch):
    class WriteOnlyStream:
        def write(self, value):
            return len(value)

        def flush(self):
            pass

    monkeypatch.setattr(formatters.sys, "stdout", WriteOnlyStream())
    monkeypatch.setattr(formatters.sys, "stderr", WriteOnlyStream())

    formatters._configure_standard_streams()
