"""Tests for isolated account event bus registry."""

import pytest

from elara.events import DomainEvent, EventBusRegistry


def test_registry_returns_stable_bus_per_normalized_owner():
    registry = EventBusRegistry()
    assert registry.for_owner("Member@Example.com") is registry.for_owner(" member@example.com ")
    assert registry.owner_count() == 1


def test_account_event_buses_do_not_deliver_events_to_other_accounts():
    registry = EventBusRegistry()
    alice = registry.for_owner("alice@example.com")
    bob = registry.for_owner("bob@example.com")
    received = []
    alice.subscribe(received.append, event_type="private.note")

    bob.publish(DomainEvent(
        event_type="private.note",
        source="bob@example.com",
        message="Bob private event",
    ))
    assert received == []

    alice.publish(DomainEvent(
        event_type="private.note",
        source="alice@example.com",
        message="Alice private event",
    ))
    assert len(received) == 1
    assert received[0].message == "Alice private event"


def test_registry_requires_authenticated_owner_id():
    registry = EventBusRegistry()
    for owner in ("", "  ", None):
        with pytest.raises(ValueError):
            registry.for_owner(owner)


def test_removing_owner_clears_only_that_bus():
    registry = EventBusRegistry()
    alice = registry.for_owner("alice@example.com")
    bob = registry.for_owner("bob@example.com")
    called = []
    alice.subscribe(lambda event: called.append("alice"))
    bob.subscribe(lambda event: called.append("bob"))

    assert registry.remove_owner("alice@example.com") is True
    assert registry.remove_owner("alice@example.com") is False
    assert registry.owner_count() == 1
    bob.publish(DomainEvent(
        event_type="test.event",
        source="bob@example.com",
        message="still active",
    ))
    assert called == ["bob"]



def test_elara_core_keeps_an_injected_account_event_bus():
    from elara.core import ElaraCore

    registry = EventBusRegistry()
    scoped_bus = registry.for_owner("member@example.com")
    core = ElaraCore(event_bus=scoped_bus)

    assert core.event_bus is scoped_bus


def test_user_core_factory_passes_scoped_event_bus_to_core():
    from elara.config import ElaraSettings
    from elara.providers.account_config import CentralProviderConfigStore

    captured = {}

    class CoreStub:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    store = CentralProviderConfigStore()
    store.build_user_settings = lambda owner_id, base_settings, **kwargs: ElaraSettings()
    scoped_bus = EventBusRegistry().for_owner("member@example.com")
    store.create_user_core(
        "member@example.com",
        ElaraSettings(),
        core_factory=CoreStub,
        event_bus=scoped_bus,
    )

    assert captured["event_bus"] is scoped_bus
