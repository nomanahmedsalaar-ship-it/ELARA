from elara.memory.recall import MemoryRecallIntentDetector


def test_detects_profile_recall():
    detector = MemoryRecallIntentDetector()

    result = detector.detect(
        "What do you remember about me?"
    )

    assert result is not None
    assert result.kind == "profile"


def test_detects_profile_knowledge_question():
    detector = MemoryRecallIntentDetector()

    result = detector.detect(
        "What do you know about me?"
    )

    assert result is not None
    assert result.kind == "profile"


def test_detects_specific_personal_fact_recall():
    detector = MemoryRecallIntentDetector()

    result = detector.detect(
        "What is my favorite programming language?"
    )

    assert result is not None
    assert result.kind == "fact:favorite programming language"


def test_normal_question_is_not_profile_recall():
    detector = MemoryRecallIntentDetector()

    assert detector.detect(
        "What is the capital of France?"
    ) is None
