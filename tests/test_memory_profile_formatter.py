from elara.memory.profile import MemoryProfile
from elara.memory.profile_formatter import MemoryProfileFormatter


def test_formats_name():
    profile = MemoryProfile(name="Noman")

    result = MemoryProfileFormatter().format(profile)

    assert result == "- Name: Noman"


def test_formats_multiple_categories():
    profile = MemoryProfile(
        name="Noman",
        preferences=["Python"],
        projects=["ELARA"],
        hobbies=["gaming", "technology"],
    )

    result = MemoryProfileFormatter().format(profile)

    assert "- Name: Noman" in result
    assert "- Preferences: Python" in result
    assert "- Projects: ELARA" in result
    assert "- Hobbies: gaming, technology" in result


def test_formats_empty_profile():
    profile = MemoryProfile()

    result = MemoryProfileFormatter().format(profile)

    assert result == "I don't have any stored information about you."
