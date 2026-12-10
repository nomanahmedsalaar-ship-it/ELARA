from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from elara.security.human_approval import (
    ActionIdentity,
    ApprovalProtocolError,
    HumanApprovalAuthority,
)


def make_identity(**overrides):
    values = {
        "user_id": "user-1",
        "session_id": "session-1",
        "tool_name": "write_file",
        "arguments": {"path": "notes.txt", "content": "hello"},
    }
    values.update(overrides)
    return ActionIdentity(**values)


def setup_authority(clock=lambda: 1000.0):
    events = []
    authority = HumanApprovalAuthority(audit=events.append, clock=clock)
    private_key = Ed25519PrivateKey.generate()
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    authority.enroll_approver("phone-1", public_bytes, {"user-1"})
    return authority, private_key, events


def approve(authority, private_key, challenge, decision="approve"):
    payload = authority.signing_payload(challenge, decision, "phone-1")
    authority.submit_decision(
        challenge.challenge_id,
        "phone-1",
        decision,
        private_key.sign(payload),
    )


def test_signed_approval_consumes_exact_action_once():
    authority, private_key, events = setup_authority()
    action = make_identity()
    challenge = authority.create_challenge(action)
    approve(authority, private_key, challenge)

    consumed = authority.consume(challenge.challenge_id, action)
    assert consumed.approver_id == "phone-1"
    assert consumed.arguments == {"path": "notes.txt", "content": "hello"}
    assert [event["event"] for event in events] == [
        "human_approver_enrolled",
        "human_approval_challenge_created",
        "human_approval_decision",
        "human_approval_consumed",
    ]
    with pytest.raises(ApprovalProtocolError):
        authority.consume(challenge.challenge_id, action)


@pytest.mark.parametrize("changed", [
    {"user_id": "user-2"},
    {"session_id": "session-2"},
    {"tool_name": "delete_file"},
    {"arguments": {"path": "other.txt", "content": "hello"}},
])
def test_approval_cannot_be_reused_for_changed_action(changed):
    authority, private_key, _ = setup_authority()
    action = make_identity()
    challenge = authority.create_challenge(action)
    approve(authority, private_key, challenge)
    with pytest.raises(ApprovalProtocolError):
        authority.consume(challenge.challenge_id, make_identity(**changed))


def test_wrong_user_scope_cannot_approve():
    authority, private_key, _ = setup_authority()
    challenge = authority.create_challenge(make_identity(user_id="user-2"))
    payload = authority.signing_payload(challenge, "approve", "phone-1")
    with pytest.raises(ApprovalProtocolError):
        authority.submit_decision(
            challenge.challenge_id, "phone-1", "approve", private_key.sign(payload)
        )


def test_signature_tampering_is_rejected():
    authority, private_key, _ = setup_authority()
    challenge = authority.create_challenge(make_identity())
    payload = authority.signing_payload(challenge, "approve", "phone-1")
    signature = bytearray(private_key.sign(payload))
    signature[0] ^= 1
    with pytest.raises(ApprovalProtocolError):
        authority.submit_decision(
            challenge.challenge_id, "phone-1", "approve", bytes(signature)
        )


def test_expired_challenge_is_rejected():
    now = [1000.0]
    authority, private_key, _ = setup_authority(clock=lambda: now[0])
    challenge = authority.create_challenge(make_identity(), ttl_seconds=5)
    now[0] += 5
    payload = authority.signing_payload(challenge, "approve", "phone-1")
    with pytest.raises(ApprovalProtocolError):
        authority.submit_decision(
            challenge.challenge_id, "phone-1", "approve", private_key.sign(payload)
        )


def test_concurrent_consumption_succeeds_exactly_once():
    authority, private_key, _ = setup_authority()
    action = make_identity()
    challenge = authority.create_challenge(action)
    approve(authority, private_key, challenge)

    def consume():
        try:
            authority.consume(challenge.challenge_id, action)
            return True
        except ApprovalProtocolError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(lambda _: consume(), range(8)))
    assert outcomes.count(True) == 1


def test_non_json_arguments_are_rejected():
    with pytest.raises(ApprovalProtocolError):
        make_identity(arguments={"bad": object()}).canonical_payload()


def test_revoked_approver_cannot_consume_existing_grant():
    authority, private_key, _ = setup_authority()
    action = make_identity()
    challenge = authority.create_challenge(action)
    approve(authority, private_key, challenge)
    authority.revoke_approver("phone-1")
    with pytest.raises(ApprovalProtocolError):
        authority.consume(challenge.challenge_id, action)


def test_non_string_argument_keys_are_rejected():
    with pytest.raises(ApprovalProtocolError):
        make_identity(arguments={1: "not a valid JSON object key"}).canonical_payload()


def test_approver_cannot_be_silently_re_enrolled():
    authority, private_key, events = setup_authority()
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    with pytest.raises(ApprovalProtocolError, match="already enrolled"):
        authority.enroll_approver("phone-1", public_bytes, {"user-1"})
    assert sum(event["event"] == "human_approver_enrolled" for event in events) == 1


def test_failed_enrollment_audit_does_not_enroll_approver():
    events = []

    def broken_audit(event):
        if event["event"] == "human_approver_enrolled":
            raise RuntimeError("audit unavailable")
        events.append(event)

    authority = HumanApprovalAuthority(audit=broken_audit)
    private_key = Ed25519PrivateKey.generate()
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    with pytest.raises(RuntimeError):
        authority.enroll_approver("phone-1", public_bytes, {"user-1"})
    challenge = authority.create_challenge(make_identity())
    payload = authority.signing_payload(challenge, "approve", "phone-1")
    with pytest.raises(ApprovalProtocolError, match="not authorized"):
        authority.submit_decision(
            challenge.challenge_id, "phone-1", "approve", private_key.sign(payload)
        )


def test_denial_is_audited_and_cannot_be_consumed():
    authority, private_key, events = setup_authority()
    action = make_identity()
    challenge = authority.create_challenge(action)
    approve(authority, private_key, challenge, decision="deny")
    assert events[-1]["decision"] == "deny"
    with pytest.raises(ApprovalProtocolError):
        authority.consume(challenge.challenge_id, action)


def test_failed_challenge_audit_does_not_create_pending_approval():
    events = []

    def audit(event):
        if event["event"] == "human_approval_challenge_created":
            raise RuntimeError("audit unavailable")
        events.append(event)

    authority = HumanApprovalAuthority(audit=audit)
    private_key = Ed25519PrivateKey.generate()
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    authority.enroll_approver("phone-1", public_bytes, {"user-1"})

    with pytest.raises(RuntimeError, match="audit unavailable"):
        authority.create_challenge(make_identity())
    assert len(authority._pending) == 0
    assert [event["event"] for event in events] == ["human_approver_enrolled"]



def test_durable_registry_restores_approvers_after_authority_restart(tmp_path):
    from elara.security.approver_registry import ApproverRegistry

    events = []
    keyring = type("TestKeyring", (), {"ensure_master_key": lambda self: b"z" * 32})()
    registry_path = tmp_path / "guardian" / "approvers.enc"
    first_registry = ApproverRegistry(
        path=registry_path, keyring_manager=keyring, audit=events.append
    )
    first = HumanApprovalAuthority(audit=events.append, registry=first_registry)
    private_key = Ed25519PrivateKey.generate()
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    first.enroll_approver("phone-persistent", public_bytes, {"user-1"})

    second_registry = ApproverRegistry(
        path=registry_path, keyring_manager=keyring, audit=events.append
    )
    second = HumanApprovalAuthority(audit=events.append, registry=second_registry)
    challenge = second.create_challenge(make_identity())
    payload = second.signing_payload(challenge, "approve", "phone-persistent")
    second.submit_decision(
        challenge.challenge_id, "phone-persistent", "approve", private_key.sign(payload)
    )
    assert second.consume(challenge.challenge_id, make_identity()).approver_id == "phone-persistent"


def test_durable_registry_revocation_survives_authority_restart(tmp_path):
    from elara.security.approver_registry import ApproverRegistry

    events = []
    keyring = type("TestKeyring", (), {"ensure_master_key": lambda self: b"q" * 32})()
    registry_path = tmp_path / "guardian" / "approvers.enc"
    registry = ApproverRegistry(path=registry_path, keyring_manager=keyring, audit=events.append)
    authority = HumanApprovalAuthority(audit=events.append, registry=registry)
    private_key = Ed25519PrivateKey.generate()
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    authority.enroll_approver("phone-revoked", public_bytes, {"user-1"})
    authority.revoke_approver("phone-revoked")

    restarted_registry = ApproverRegistry(
        path=registry_path, keyring_manager=keyring, audit=events.append
    )
    restarted = HumanApprovalAuthority(audit=events.append, registry=restarted_registry)
    challenge = restarted.create_challenge(make_identity())
    payload = restarted.signing_payload(challenge, "approve", "phone-revoked")
    with pytest.raises(ApprovalProtocolError, match="not authorized"):
        restarted.submit_decision(
            challenge.challenge_id, "phone-revoked", "approve", private_key.sign(payload)
        )
