"""
ELARA Logging Module

Provides application logging and tamper-resistant audit logging.
"""

import os

from .logger import get_logger

# Audit logging exports
from .audit_writer import AuditLogWriter, VerificationReport
from .audit_redact import redact_structured, redact_json, assert_no_secrets
from .key_provider import (
    HMACKeyProvider,
    SecurityEngineAdapter,
    DevNullKeyProvider,
    AuditKeyUnavailable,
    create_key_provider,
)

__all__ = [
    # Application logging
    "get_logger",
    # Audit logging
    "AuditLogWriter",
    "VerificationReport",
    "redact_structured",
    "redact_json",
    "assert_no_secrets",
    "HMACKeyProvider",
    "SecurityEngineAdapter",
    "DevNullKeyProvider",
    "AuditKeyUnavailable",
    "create_key_provider",
    # Environment variable names (for documentation/discovery)
    "ELARA_AUDIT_DIR",
    "ELARA_AUDIT_MAX_BYTES",
    "ELARA_AUDIT_MAX_FILES",
    "ELARA_AUDIT_DEV_MODE",
]

# Environment variable names for audit configuration
ELARA_AUDIT_DIR = "ELARA_AUDIT_DIR"
ELARA_AUDIT_MAX_BYTES = "ELARA_AUDIT_MAX_BYTES"
ELARA_AUDIT_MAX_FILES = "ELARA_AUDIT_MAX_FILES"
ELARA_AUDIT_DEV_MODE = "ELARA_AUDIT_DEV_MODE"

# Default values (used by AuditLogWriter.__init__)
DEFAULT_AUDIT_DIR = "data/audit"
DEFAULT_AUDIT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
DEFAULT_AUDIT_MAX_FILES = 10
DEFAULT_AUDIT_DEV_MODE = False


def get_audit_writer(
    directory: str | None = None,
    max_bytes: int | None = None,
    max_files: int | None = None,
    key_provider: HMACKeyProvider | None = None,
    dev_mode: bool | None = None,
) -> AuditLogWriter:
    """
    Create an AuditLogWriter with environment variable defaults.

    Environment variables:
        ELARA_AUDIT_DIR: Audit log directory (default: data/audit)
        ELARA_AUDIT_MAX_BYTES: Max bytes per file (default: 10MB)
        ELARA_AUDIT_MAX_FILES: Max total files (default: 10)
        ELARA_AUDIT_DEV_MODE: Enable dev mode (default: false)

    Args:
        directory: Override audit directory
        max_bytes: Override max bytes per file
        max_files: Override max files
        key_provider: Override key provider
        dev_mode: Override dev mode

    Returns:
        Configured AuditLogWriter instance
    """
    return AuditLogWriter(
        directory=directory or os.environ.get(ELARA_AUDIT_DIR, DEFAULT_AUDIT_DIR),
        max_bytes=max_bytes or int(os.environ.get(ELARA_AUDIT_MAX_BYTES, DEFAULT_AUDIT_MAX_BYTES)),
        max_files=max_files or int(os.environ.get(ELARA_AUDIT_MAX_FILES, DEFAULT_AUDIT_MAX_FILES)),
        key_provider=key_provider,
        dev_mode=dev_mode if dev_mode is not None else os.environ.get(ELARA_AUDIT_DEV_MODE, "0") == "1",
    )