"""Regression tests for account-isolated visual voice controllers."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from elara.api import visual_routes


def test_voice_controllers_are_isolated_by_account():
    visual_routes._voice_controllers.clear()

    first = visual_routes._get_voice("member-a")
    second = visual_routes._get_voice("member-b")

    assert first is visual_routes._get_voice("member-a")
    assert first is not second

    first.set_language("ur")
    assert first.status.language.value == "ur"
    assert second.status.language.value == "en"

    # Interrupting one account's controller cannot mutate the other account.
    second.interrupt()
    assert second.status.interrupt_requested is True
    assert first.status.interrupt_requested is False


def test_voice_controller_rejects_empty_account_identity():
    with pytest.raises(ValueError, match="Authenticated user identity"):
        visual_routes._get_voice("")


def test_voice_auth_returns_verified_account_claims(monkeypatch):
    monkeypatch.setattr(
        visual_routes,
        "_decode_access_token",
        lambda token: {"sub": "member-a", "role": "editor"},
    )
    request = SimpleNamespace(headers={"Authorization": "Bearer valid-token"})

    assert visual_routes._voice_auth_required(request) == {
        "sub": "member-a",
        "role": "editor",
    }


def test_voice_auth_rejects_token_without_account_identity(monkeypatch):
    monkeypatch.setattr(
        visual_routes,
        "_decode_access_token",
        lambda token: {"role": "editor"},
    )
    request = SimpleNamespace(headers={"Authorization": "Bearer valid-token"})

    with pytest.raises(HTTPException) as exc:
        visual_routes._voice_auth_required(request)

    assert exc.value.status_code == 401


def test_hologram_choreographies_are_isolated_by_account():
    visual_routes._holograms.clear()

    first = visual_routes._get_hologram("member-a")
    second = visual_routes._get_hologram("member-b")

    assert first is visual_routes._get_hologram("member-a")
    assert first is not second
    assert first.sequence.state.value == "absent"
    assert second.sequence.state.value == "absent"

    first.arrive()
    assert first.sequence.state.value == "arriving"
    assert second.sequence.state.value == "absent"

    first.dismiss()
    assert first.sequence.state.value == "departing"
    assert second.sequence.state.value == "absent"


def test_hologram_rejects_empty_account_identity():
    with pytest.raises(ValueError, match="Authenticated user identity"):
        visual_routes._get_hologram("")


def test_hologram_state_route_requires_authenticated_identity(monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setattr(
        visual_routes,
        "_decode_access_token",
        lambda token: {"role": "editor"},
    )
    request = SimpleNamespace(headers={"Authorization": "Bearer valid-token"})

    with pytest.raises(HTTPException) as exc:
        visual_routes.hologram_state(visual_routes._voice_auth_required(request))

    assert exc.value.status_code == 401
