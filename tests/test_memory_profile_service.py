from elara.memory import Memory, MemoryStore
from elara.memory.profile_service import MemoryProfileService


def test_builds_profile_from_memories(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            category="name",
        )
    )
    store.save(
        Memory(
            content="I am building ELARA.",
            category="project",
        )
    )

    profile = MemoryProfileService(store).build()

    assert profile.name == "Noman"
    assert profile.projects == ["I am building ELARA."]


def test_recall_formats_profile(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            category="name",
        )
    )
    store.save(
        Memory(
            content="My favorite programming language is Python.",
            category="preference",
        )
    )

    result = MemoryProfileService(store).recall()

    assert "- Name: Noman" in result
    assert "- Preferences: My favorite programming language is Python." in result
