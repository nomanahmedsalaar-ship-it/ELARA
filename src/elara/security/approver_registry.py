"""Encrypted durable registry for Guardian human approvers.

Only Ed25519 public keys and user scopes are stored. Private keys remain on
the approving device. Pending challenges are deliberately never persisted.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Callable

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from elara.paths import get_data_dir
from elara.security.blob import CryptoEngine, EncryptedBlob
from elara.security.keyring import KeyringManager, create_keyring_manager

_REGISTRY_NAME = "human-approvers.enc"
_REGISTRY_AAD = b"ELARA-GUARDIAN-APPROVER-REGISTRY-v1"
_REGISTRY_VERSION = 1


class ApproverRegistryError(RuntimeError):
    """Raised when the encrypted approver registry cannot be trusted."""


class ApproverRegistry:
    """Persist approver public keys and user scopes using the ELARA master key."""

    def __init__(self, path: Path | None = None,
                 keyring_manager: KeyringManager | None = None,
                 audit: Callable[[dict[str, str]], None] | None = None) -> None:
        if audit is None or not callable(audit):
            raise ApproverRegistryError("a durable audit callback is required")
        self.path = path or (get_data_dir() / "security" / _REGISTRY_NAME)
        self.keyring_manager = keyring_manager or create_keyring_manager()
        self._audit = audit
        self._lock = threading.RLock()

    def _engine(self) -> CryptoEngine:
        try:
            return CryptoEngine(self.keyring_manager.ensure_master_key())
        except Exception as exc:
            raise ApproverRegistryError("Guardian registry encryption key is unavailable") from exc

    @staticmethod
    def _validate(entries: object) -> dict[str, dict[str, object]]:
        if not isinstance(entries, dict):
            raise ApproverRegistryError("approver registry has an invalid structure")
        clean = {}
        for approver_id, entry in entries.items():
            if not isinstance(approver_id, str) or not approver_id.strip() or not isinstance(entry, dict):
                raise ApproverRegistryError("approver registry contains an invalid entry")
            public_key, users = entry.get("public_key"), entry.get("allowed_users")
            if not isinstance(public_key, str) or not isinstance(users, list) or not users:
                raise ApproverRegistryError("approver registry entry is incomplete")
            try:
                Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
            except (ValueError, TypeError) as exc:
                raise ApproverRegistryError("approver registry contains an invalid Ed25519 key") from exc
            if any(not isinstance(user, str) or not user.strip() for user in users):
                raise ApproverRegistryError("approver registry contains an invalid user scope")
            if len(set(users)) != len(users):
                raise ApproverRegistryError("approver registry contains duplicate user scopes")
            clean[approver_id] = {"public_key": public_key, "allowed_users": sorted(users)}
        return clean

    def _read(self) -> dict[str, dict[str, object]]:
        if not self.path.exists():
            return {}
        try:
            blob = EncryptedBlob.from_bytes(self.path.read_bytes())
            payload = self._engine().decrypt(blob, aad=_REGISTRY_AAD)
            document = json.loads(payload.decode("utf-8"))
            if not isinstance(document, dict) or document.get("version") != _REGISTRY_VERSION:
                raise ValueError("unsupported registry version")
            return self._validate(document.get("approvers"))
        except Exception as exc:
            raise ApproverRegistryError(
                f"Encrypted Guardian approver registry is unreadable; original file preserved: {self.path}"
            ) from exc

    def _atomic_write(self, entries: dict[str, dict[str, object]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.path.parent.chmod(0o700)
        except OSError:
            pass
        payload = json.dumps({"version": _REGISTRY_VERSION, "approvers": entries},
                             sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        encrypted = self._engine().encrypt(payload, aad=_REGISTRY_AAD).to_bytes()
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(mode="wb", dir=self.path.parent,
                    prefix=".approvers-", suffix=".tmp", delete=False) as handle:
                temp_name = handle.name
                handle.write(encrypted)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp_name, 0o600)
            os.replace(temp_name, self.path)
            if os.name != "nt":
                directory_fd = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        except Exception:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)
            raise

    def list_approvers(self) -> dict[str, tuple[bytes, frozenset[str]]]:
        with self._lock:
            return {key: (bytes.fromhex(value["public_key"]), frozenset(value["allowed_users"]))
                    for key, value in self._read().items()}

    def enroll(self, approver_id: str, public_key_bytes: bytes, allowed_users: set[str]) -> None:
        if not isinstance(approver_id, str) or not approver_id.strip():
            raise ApproverRegistryError("approver identity is required")
        if not isinstance(allowed_users, set) or not allowed_users or any(
                not isinstance(user, str) or not user.strip() for user in allowed_users):
            raise ApproverRegistryError("a non-empty user scope is required")
        try:
            Ed25519PublicKey.from_public_bytes(public_key_bytes)
        except (TypeError, ValueError) as exc:
            raise ApproverRegistryError("invalid Ed25519 public key") from exc
        with self._lock:
            entries = self._read()
            if approver_id in entries:
                raise ApproverRegistryError("approver identity is already enrolled")
            self._audit({"event": "human_approver_enrollment_requested",
                         "approver_id": approver_id, "user_scope_count": str(len(allowed_users))})
            entries[approver_id] = {"public_key": public_key_bytes.hex(),
                                    "allowed_users": sorted(allowed_users)}
            try:
                self._atomic_write(entries)
            except Exception as exc:
                raise ApproverRegistryError("approver enrollment could not be persisted") from exc

    def revoke(self, approver_id: str) -> None:
        with self._lock:
            entries = self._read()
            if approver_id not in entries:
                return
            self._audit({"event": "human_approver_revocation_requested", "approver_id": approver_id})
            entries.pop(approver_id)
            try:
                self._atomic_write(entries)
            except Exception as exc:
                raise ApproverRegistryError("approver revocation could not be persisted") from exc
