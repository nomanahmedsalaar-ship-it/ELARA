from elara.memory.query_intent import MemoryQueryIntentDetector


def test_detects_name_query():
    detector = MemoryQueryIntentDetector()

    result = detector.detect("What is my name?")

    assert result is not None
    assert result.kind == "name"


def test_detects_name_paraphrase():
    detector = MemoryQueryIntentDetector()

    result = detector.detect("What do you call me?")

    assert result is not None
    assert result.kind == "name"


def test_detects_preference_query():
    detector = MemoryQueryIntentDetector()

    result = detector.detect("What is my favorite?")

    assert result is not None
    assert result.kind == "preference"


def test_detects_project_query():
    detector = MemoryQueryIntentDetector()

    result = detector.detect("What am I building?")

    assert result is not None
    assert result.kind == "project"


def test_detects_hobby_query():
    detector = MemoryQueryIntentDetector()

    result = detector.detect("What are my hobbies?")

    assert result is not None
    assert result.kind == "hobby"


def test_detects_profile_query():
    detector = MemoryQueryIntentDetector()

    result = detector.detect("What do you remember about me?")

    assert result is not None
    assert result.kind == "profile"


def test_normal_question_returns_none():
    detector = MemoryQueryIntentDetector()

    assert detector.detect("What is the weather today?") is None
