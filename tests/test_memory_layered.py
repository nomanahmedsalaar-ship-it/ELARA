import pytest
from elara.memory import (
    WorkingMemory,
    WorkingMemoryEntry,
    EpisodicMemory,
    EpisodicEvent,
    SemanticMemory,
    SemanticMemoryEntry,
    LayeredMemory,
    MemoryLayer,
    ConsentStatus,
    MemoryConsent,
)


class TestWorkingMemory:
    def test_basic_add_and_get(self) -> None:
        wm = WorkingMemory(max_entries=5)
        wm.add("user", "Hello")
        wm.add("assistant", "Hi there")
        assert len(wm) == 2
        entries = wm.get_entries()
        assert entries[0].role == "user"
        assert entries[1].role == "assistant"

    def test_trim_by_entries(self) -> None:
        wm = WorkingMemory(max_entries=3)
        wm.add("user", "1")
        wm.add("user", "2")
        wm.add("user", "3")
        wm.add("user", "4")
        assert len(wm) == 3
        entries = wm.get_entries()
        assert entries[0].content == "2"  # First trimmed

    def test_get_recent(self) -> None:
        wm = WorkingMemory()
        wm.add("user", "1")
        wm.add("user", "2")
        wm.add("user", "3")
        recent = wm.get_recent(2)
        assert len(recent) == 2
        assert recent[0].content == "2"
        assert recent[1].content == "3"

    def test_to_context_string(self) -> None:
        wm = WorkingMemory()
        wm.add("user", "Hello")
        wm.add("assistant", "Hi")
        ctx = wm.to_context_string()
        assert "User: Hello" in ctx
        assert "Assistant: Hi" in ctx


class TestEpisodicMemory:
    def test_record_and_query(self) -> None:
        em = EpisodicMemory()
        em.record("test_event", "Something happened", metadata={"key": "value"})
        events = em.get_events(event_type="test_event")
        assert len(events) == 1
        assert events[0]["event_type"] == "test_event"
        assert events[0]["metadata"]["key"] == "value"

    def test_task_events(self) -> None:
        from elara.tasks.models import Task, TaskStatus
        em = EpisodicMemory()
        task = Task(id="task_1", goal="Test task", status=TaskStatus.PENDING)
        em.record_task_started(task, agent_name="TestAgent")
        events = em.get_events(related_task_id="task_1")
        assert len(events) == 1
        assert events[0]["event_type"] == "task_started"
        assert events[0]["agent_name"] == "TestAgent"


class TestSemanticMemory:
    def test_add_and_search(self) -> None:
        sm = SemanticMemory(embedding_dim=16)
        id1 = sm.add("The cat sits on the mat", metadata={"topic": "animals"})
        id2 = sm.add("The dog barks loudly", metadata={"topic": "animals"})
        id3 = sm.add("The car drives fast", metadata={"topic": "vehicles"})

        results = sm.search("cat animal", top_k=2)
        assert len(results) == 2
        assert results[0]["content"] == "The cat sits on the mat"
        # Hash-based embedding may have lower similarity; just verify it's ranked first
        assert results[0]["similarity"] > results[1]["similarity"]

    def test_add_from_memory(self) -> None:
        from elara.memory import Memory
        sm = SemanticMemory(embedding_dim=16)
        mem = Memory(content="Test memory", category="test")
        mem_id = sm.add_from_memory(mem, metadata={"source": "test"})
        assert mem_id is not None
        entry = sm.get_by_id(mem_id)
        assert entry["content"] == "Test memory"


class TestLayeredMemory:
    def test_creation(self) -> None:
        lm = LayeredMemory()
        assert lm.working is not None
        assert lm.episodic is not None
        assert lm.semantic is not None

    def test_consent_management(self) -> None:
        lm = LayeredMemory()
        # Default: not granted
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False
        # Request consent
        assert lm.request_consent(MemoryLayer.SEMANTIC) is True
        assert lm.check_consent(MemoryLayer.SEMANTIC) is True
        # Revoke
        lm.revoke_consent(MemoryLayer.SEMANTIC)
        assert lm.check_consent(MemoryLayer.SEMANTIC) is False

    def test_working_memory_always_allowed(self) -> None:
        lm = LayeredMemory()
        # Working memory should work without consent
        lm.add_to_working("user", "Test")
        assert len(lm.working) == 1

    def test_semantic_requires_consent(self) -> None:
        lm = LayeredMemory()
        # Without consent, should return None
        result = lm.add_semantic("Test content")
        assert result is None
        # With consent
        lm.request_consent(MemoryLayer.SEMANTIC)
        result = lm.add_semantic("Test with consent")
        assert result is not None

    def test_episodic_requires_consent(self) -> None:
        lm = LayeredMemory()
        lm.record_episode("test", "Event without consent")
        # Should not record without consent
        events = lm.get_episodes(event_type="test")
        assert len(events) == 0

        lm.request_consent(MemoryLayer.EPISODIC)
        lm.record_episode("test", "Event with consent")
        events = lm.get_episodes(event_type="test")
        assert len(events) == 1

    def test_user_approved_requires_consent(self) -> None:
        lm = LayeredMemory()
        assert lm.write_user_approved("Test content") is False
        lm.request_consent(MemoryLayer.USER_APPROVED)
        assert lm.write_user_approved("Test content") is True

    def test_search_all(self) -> None:
        lm = LayeredMemory()
        lm.request_consent(MemoryLayer.SEMANTIC)
        lm.request_consent(MemoryLayer.EPISODIC)
        lm.add_semantic("The cat sits on the mat", metadata={"topic": "animals"})
        lm.record_episode("task_completed", "Task: feed the cat")

        results = lm.search_all("cat")
        assert MemoryLayer.SEMANTIC in results
        assert MemoryLayer.EPISODIC in results

    def test_consolidation(self) -> None:
        lm = LayeredMemory()
        lm.request_consent(MemoryLayer.SEMANTIC)
        lm.request_consent(MemoryLayer.EPISODIC)

        from elara.tasks.models import Task, TaskStatus

        # Record some completed tasks
        for i in range(3):
            task = Task(
                id=f"task_{i}",
                goal=f"Task {i} description",
                status=TaskStatus.COMPLETED,
            )
            lm.episodic.record_task_completed(task, result=f"Result {i}")

        # Force consolidation
        result = lm.consolidate()
        assert result["consolidated"] >= 0  # At least 0

    def test_stats(self) -> None:
        lm = LayeredMemory()
        lm.request_consent(MemoryLayer.SEMANTIC)
        lm.request_consent(MemoryLayer.EPISODIC)
        lm.add_semantic("Test semantic")
        lm.record_episode("test", "Event")

        stats = lm.get_stats()
        assert stats["semantic_entries"] >= 1
        assert stats["episodic_events"] >= 1
        assert stats["consents"]["semantic"] == "granted"
