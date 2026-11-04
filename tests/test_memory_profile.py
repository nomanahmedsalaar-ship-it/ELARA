from elara.memory.profile import MemoryProfile


def test_profile_starts_empty():
    profile = MemoryProfile()

    assert profile.name is None
    assert profile.preferences == []
    assert profile.projects == []
    assert profile.hobbies == []
    assert profile.locations == []
    assert profile.skills == []


def test_profile_stores_name():
    profile = MemoryProfile()

    profile.add("name", "Noman")

    assert profile.name == "Noman"


def test_profile_stores_project():
    profile = MemoryProfile()

    profile.add("project", "I am building ELARA.")

    assert profile.projects == ["I am building ELARA."]


def test_profile_stores_hobby():
    profile = MemoryProfile()

    profile.add("hobby", "Gaming")

    assert profile.hobbies == ["Gaming"]


def test_profile_stores_preference():
    profile = MemoryProfile()

    profile.add(
        "preference",
        "My favorite programming language is Python.",
    )

    assert profile.preferences == [
        "My favorite programming language is Python."
    ]


def test_profile_ignores_duplicate_values():
    profile = MemoryProfile()

    profile.add("hobby", "Gaming")
    profile.add("hobby", "Gaming")

    assert profile.hobbies == ["Gaming"]


def test_profile_ignores_unknown_category():
    profile = MemoryProfile()

    profile.add("unknown", "Something")

    assert profile.name is None
    assert profile.preferences == []
    assert profile.projects == []
    assert profile.hobbies == []
