from elara.memory import Memory, MemoryStore


def test_store_builds_profile_from_memories(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            memory_type="semantic",
            category="name",
        )
    )
    store.save(
        Memory(
            content="I am building ELARA.",
            memory_type="semantic",
            category="project",
        )
    )
    store.save(
        Memory(
            content="Gaming",
            memory_type="semantic",
            category="hobby",
        )
    )

    profile = store.profile()

    assert profile.name == "Noman"
    assert profile.projects == ["I am building ELARA."]
    assert profile.hobbies == ["Gaming"]


def test_empty_store_returns_empty_profile(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    profile = store.profile()

    assert profile.name is None
    assert profile.preferences == []
    assert profile.projects == []
    assert profile.hobbies == []


def test_profile_updates_after_new_memory(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            category="name",
        )
    )

    assert store.profile().name == "Noman"

    store.save(
        Memory(
            content="ELARA",
            category="project",
        )
    )

    profile = store.profile()

    assert profile.name == "Noman"
    assert profile.projects == ["ELARA"]
