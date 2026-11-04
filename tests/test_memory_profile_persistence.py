import json

from elara.memory import Memory
from elara.memory.profile import MemoryProfile


def test_profile_to_dict():
    profile = MemoryProfile()
    profile.add("name", "Noman")
    profile.add("project", "I am building ELARA.")
    profile.add("hobby", "Gaming")

    data = profile.to_dict()

    assert data["name"] == "Noman"
    assert data["projects"] == ["I am building ELARA."]
    assert data["hobbies"] == ["Gaming"]


def test_profile_from_dict():
    profile = MemoryProfile.from_dict(
        {
            "name": "Noman",
            "preferences": ["Python"],
            "projects": ["ELARA"],
            "hobbies": ["Gaming"],
            "locations": [],
            "skills": [],
        }
    )

    assert profile.name == "Noman"
    assert profile.preferences == ["Python"]
    assert profile.projects == ["ELARA"]
    assert profile.hobbies == ["Gaming"]


def test_profile_from_empty_dict():
    profile = MemoryProfile.from_dict({})

    assert profile.name is None
    assert profile.preferences == []
    assert profile.projects == []
    assert profile.hobbies == []
    assert profile.locations == []
    assert profile.skills == []


def test_profile_rebuilds_from_memories():
    memories = [
        Memory(
            content="My name is Noman.",
            category="name",
        ),
        Memory(
            content="I am building ELARA.",
            category="project",
        ),
        Memory(
            content="Gaming",
            category="hobby",
        ),
    ]

    profile = MemoryProfile.from_memories(memories)

    assert profile.name == "Noman"
    assert profile.projects == ["I am building ELARA."]
    assert profile.hobbies == ["Gaming"]

def test_profile_extracts_name_from_profile_memory():
    memories = [
        Memory(
            content="My name is Noman.",
            category="profile",
        ),
    ]

    profile = MemoryProfile.from_memories(memories)

    assert profile.name == "Noman"
