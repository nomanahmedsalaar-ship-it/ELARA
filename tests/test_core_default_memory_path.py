from pathlib import Path

from elara.config import ElaraSettings
from elara.core import ElaraCore


def test_core_default_memory_path_uses_platform_data_directory(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "elara-data"))
    settings = ElaraSettings()
    elara = ElaraCore(settings=settings)

    expected = tmp_path / "elara-data" / "memories.json"
    assert Path(settings.memory_path) == expected
    assert elara.memory.path == expected


def test_environment_memory_path_override_is_preserved(tmp_path, monkeypatch) -> None:
    custom = tmp_path / "custom-memory.json"
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "elara-data"))
    monkeypatch.setenv("ELARA_MEMORY_PATH", str(custom))

    settings = ElaraSettings.from_environment()
    assert Path(settings.memory_path) == custom
