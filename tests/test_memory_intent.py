from elara.memory.intent import MemoryIntentDetector


def test_detects_remember_command():
    detector = MemoryIntentDetector()

    result = detector.detect(
        "Remember that my favorite programming language is Python."
    )

    assert result is not None
    assert result.content == "my favorite programming language is Python."
    assert result.memory_type == "semantic"
    assert result.category == "preference"


def test_detects_please_remember_command():
    detector = MemoryIntentDetector()

    result = detector.detect(
        "Please remember that I am building ELARA."
    )

    assert result is not None
    assert result.content == "I am building ELARA."
    assert result.memory_type == "semantic"
    assert result.category == "project"


def test_detects_name_fact():
    detector = MemoryIntentDetector()

    result = detector.detect(
        "My name is Noman."
    )

    assert result is not None
    assert result.content == "My name is Noman."
    assert result.memory_type == "semantic"
    assert result.category == "name"


def test_detects_preference_fact():
    detector = MemoryIntentDetector()

    result = detector.detect(
        "I like gaming."
    )

    assert result is not None
    assert result.content == "I like gaming."
    assert result.memory_type == "semantic"
    assert result.category == "preference"


def test_detects_project_fact():
    detector = MemoryIntentDetector()

    result = detector.detect(
        "I am building ELARA."
    )

    assert result is not None
    assert result.category == "project"


def test_detects_hobby_fact():
    detector = MemoryIntentDetector()

    result = detector.detect(
        "My hobbies are gaming and technology."
    )

    assert result is not None
    assert result.category == "hobby"


def test_non_memory_message_returns_none():
    detector = MemoryIntentDetector()

    assert detector.detect(
        "What is my favorite programming language?"
    ) is None
