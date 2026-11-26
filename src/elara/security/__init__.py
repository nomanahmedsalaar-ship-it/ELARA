"""
ELARA Security Engine - Encryption-at-rest layer.

Provides AES-256-GCM authenticated encryption with HKDF-SHA256 key derivation,
master key management via OS keyring, credential vault, migration from legacy
Fernet storage, and audit logging.

Version: 1.0.0
"""

from elara.security.blob import (
    BlobFormat,
    BlobVersion,
    CryptoEngine,
    EncryptedBlob,
)
from elara.security.keyring import (
    KeyringBackend,
    KeyringError,
    KeyringManager,
    create_keyring_manager,
)
from elara.security.vault import (
    CredentialVault,
    StoredCredential,
    create_credential_vault,
)
from elara.security.migration import (
    MigrationEngine,
    MigrationError,
    create_migration_engine,
)
from elara.security.audit import (
    AuditLogger,
    create_audit_logger,
)
from elara.security.engine import (
    SecurityEngine,
    get_security_engine,
    reset_security_engine,
)
from elara.security.guardian import (
    GuardianConfig,
    SecurityGuardian,
    GuardianRequest,
    GuardianResponse,
    GuardianNotification,
)

__version__ = "1.0.0"
__all__ = [
    # Core engine
    "SecurityEngine",
    "get_security_engine",
    "reset_security_engine",
    # Blob format
    "BlobFormat",
    "BlobVersion",
    "CryptoEngine",
    "EncryptedBlob",
    # Keyring
    "KeyringBackend",
    "KeyringError",
    "KeyringManager",
    "create_keyring_manager",
    # Vault
    "CredentialVault",
    "StoredCredential",
    "create_credential_vault",
    # Migration
    "MigrationEngine",
    "MigrationError",
    "create_migration_engine",
    # Audit
    "AuditLogger",
    "create_audit_logger",
]
