from pathlib import Path

from elara.core import ElaraCore


def test_core_default_memory_path_is_project_data_directory() -> None:
    elara = ElaraCore()

    assert elara.memory.path == Path("data/memories.json")
