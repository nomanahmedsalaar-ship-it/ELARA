import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from elara.security.approver_registry import ApproverRegistry, ApproverRegistryError


class MemoryKeyring:
    def __init__(self):
        self.key = b"r" * 32

    def ensure_master_key(self):
        return self.key


def public_bytes():
    key = Ed25519PrivateKey.generate()
    return key.public_key().public_bytes(encoding=serialization.Encoding.Raw,
                                         format=serialization.PublicFormat.Raw)


def make_registry(tmp_path, events=None, keyring=None):
    return ApproverRegistry(path=tmp_path / "security" / "approvers.enc",
        keyring_manager=keyring or MemoryKeyring(),
        audit=(events if events is not None else []).append)


def test_registry_round_trips_enrollment_across_instances(tmp_path):
    events, key = [], public_bytes()
    first = make_registry(tmp_path, events)
    first.enroll("phone-1", key, {"user-1", "user-2"})
    second = make_registry(tmp_path, events, first.keyring_manager)
    assert second.list_approvers() == {"phone-1": (key, frozenset({"user-1", "user-2"}))}
    assert b"user-1" not in first.path.read_bytes()
    if __import__("os").name != "nt":
        assert first.path.stat().st_mode & 0o777 == 0o600


def test_registry_rejects_duplicate_enrollment(tmp_path):
    registry = make_registry(tmp_path)
    registry.enroll("phone-1", public_bytes(), {"user-1"})
    with pytest.raises(ApproverRegistryError, match="already enrolled"):
        registry.enroll("phone-1", public_bytes(), {"user-1"})


def test_registry_revocation_survives_restart(tmp_path):
    registry = make_registry(tmp_path)
    registry.enroll("phone-1", public_bytes(), {"user-1"})
    registry.revoke("phone-1")
    assert make_registry(tmp_path, keyring=registry.keyring_manager).list_approvers() == {}


def test_tampered_registry_fails_closed_and_preserves_file(tmp_path):
    registry = make_registry(tmp_path)
    registry.enroll("phone-1", public_bytes(), {"user-1"})
    original = registry.path.read_bytes()
    registry.path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    tampered = registry.path.read_bytes()
    with pytest.raises(ApproverRegistryError, match="unreadable"):
        registry.list_approvers()
    assert registry.path.read_bytes() == tampered


def test_audit_failure_does_not_persist_enrollment(tmp_path):
    def broken_audit(_event):
        raise RuntimeError("audit unavailable")
    registry = ApproverRegistry(path=tmp_path / "approvers.enc",
                                keyring_manager=MemoryKeyring(), audit=broken_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        registry.enroll("phone-1", public_bytes(), {"user-1"})
    assert not registry.path.exists()


def test_missing_registry_is_empty_without_creating_file(tmp_path):
    registry = make_registry(tmp_path)
    assert registry.list_approvers() == {}
    assert not registry.path.exists()
