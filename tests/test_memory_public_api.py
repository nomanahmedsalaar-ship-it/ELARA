from elara.memory import MemoryProfile


def test_memory_profile_is_public_api():
    profile = MemoryProfile()

    assert profile.name is None
    assert profile.projects == []
