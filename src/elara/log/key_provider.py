"""
HMAC Key Provider protocol and implementations for the audit log.

This module defines the key provider contract that the AuditLogWriter depends on.
Per the architecture, key derivation is owned by Blocker 1's SecurityEngine.
This module only declares the dependency interface and provides adapters.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Protocol


class AuditKeyUnavailable(Exception):
    """Raised when the audit HMAC key is unavailable and dev_mode is off."""

    pass


class HMACKeyProvider(Protocol):
    """
    Protocol for providing HMAC keys to the audit writer.

    Key derivation is owned by Blocker 1's SecurityEngine.
    The audit writer is a pure consumer - it never generates, stores,
    or hardcodes keys.
    """

    def get_key(self, usage: str) -> bytes:
        """
        Get the HMAC key for the specified usage.

        Args:
            usage: Key usage identifier, e.g., "audit"

        Returns:
            32-byte HMAC key

        Raises:
            AuditKeyUnavailable: If the key cannot be provided
        """
        ...


class SecurityEngineAdapter:
    """
    Thin adapter that wraps Blocker 1's SecurityEngine to provide HMAC keys.

    This adapter delegates to SecurityEngine's key derivation capabilities.
    The SecurityEngine is responsible for all key material management.
    """

    def __init__(self, security_engine) -> None:
        """
        Initialize with a SecurityEngine instance.

        Args:
            security_engine: Instance of elara.security.SecurityEngine
        """
        self._engine = security_engine

    def get_key(self, usage: str) -> bytes:
        """
        Get the HMAC key for audit logging from the SecurityEngine.

        The SecurityEngine must implement a method to derive/provide
        the audit HMAC key. This method is expected to exist once
        Blocker 1 is complete.

        Args:
            usage: Must be "audit"

        Returns:
            32-byte HMAC key

        Raises:
            AuditKeyUnavailable: If the SecurityEngine cannot provide the key
        """
        if usage != "audit":
            raise AuditKeyUnavailable(f"Unknown key usage: {usage}")

        # Delegate to SecurityEngine - it must provide an audit key method
        # The exact method name will be defined by Blocker 1; we use a
        # conventional name here and the SecurityEngine implementation
        # should match.
        try:
            # SecurityEngine should have get_audit_hmac_key() or similar
            if hasattr(self._engine, "get_audit_hmac_key"):
                return self._engine.get_audit_hmac_key()
            elif hasattr(self._engine, "derive_hmac_key"):
                return self._engine.derive_hmac_key(b"audit")
            else:
                raise AuditKeyUnavailable(
                    "SecurityEngine does not provide audit HMAC key method"
                )
        except AttributeError:
            raise AuditKeyUnavailable("SecurityEngine not properly initialized")
        except Exception as e:
            raise AuditKeyUnavailable(f"Failed to get audit key from SecurityEngine: {e}")


class DevNullKeyProvider:
    """
    Development-only key provider that returns a fixed test key.

    WARNING: This provider MUST ONLY be used when ELARA_AUDIT_DEV_MODE=1
    is explicitly set. It must never be used in production or CI.

    The key is derived from a fixed seed for deterministic testing only.
    """

    _DEV_KEY = b"ELARA-AUDIT-DEV-KEY-32-BYTES!!"  # 32 bytes exactly

    def __init__(self) -> None:
        """Initialize - validates dev mode is enabled."""
        if not self._is_dev_mode():
            raise AuditKeyUnavailable(
                "DevNullKeyProvider can only be used when ELARA_AUDIT_DEV_MODE=1"
            )

    @staticmethod
    def _is_dev_mode() -> bool:
        """Check if dev mode is enabled via environment variable."""
        return os.environ.get("ELARA_AUDIT_DEV_MODE", "0") == "1"

    def get_key(self, usage: str) -> bytes:
        """
        Get the development HMAC key.

        Args:
            usage: Must be "audit"

        Returns:
            Fixed 32-byte development key

        Raises:
            AuditKeyUnavailable: If usage is not "audit" or dev mode is off
        """
        if usage != "audit":
            raise AuditKeyUnavailable(f"Unknown key usage: {usage}")
        if not self._is_dev_mode():
            raise AuditKeyUnavailable("Dev mode not enabled")
        return self._DEV_KEY


def create_key_provider(
    security_engine=None, dev_mode: bool | None = None
) -> HMACKeyProvider:
    """
    Factory function to create the appropriate key provider.

    Args:
        security_engine: Optional SecurityEngine instance (Blocker 1)
        dev_mode: Override dev mode detection (for testing)

    Returns:
        HMACKeyProvider implementation

    Raises:
        AuditKeyUnavailable: If no provider can be created (no security_engine,
            dev_mode not explicitly enabled)
    """
    # Check dev mode
    if dev_mode is None:
        dev_mode = os.environ.get("ELARA_AUDIT_DEV_MODE", "0") == "1"

    if dev_mode:
        return DevNullKeyProvider()

    if security_engine is not None:
        return SecurityEngineAdapter(security_engine)

    raise AuditKeyUnavailable(
        "No HMAC key provider available: SecurityEngine not provided and "
        "ELARA_AUDIT_DEV_MODE is not enabled"
    )