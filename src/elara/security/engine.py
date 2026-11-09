"""
SecurityEngine - Main entry point for ELARA's encryption-at-rest layer.

Provides:
- Master key management via OS keyring (with encrypted file fallback)
- AES-256-GCM authenticated encryption with HKDF-SHA256 key derivation
- Credential vault (store/retrieve/delete/list)
- Migration from legacy Fernet-based storage
- Audit logging
- Key rotation
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Optional

from elara.security.blob import BlobFormat, BlobVersion, CryptoEngine, EncryptedBlob
from elara.security.keyring import KeyringManager, create_keyring_manager
from elara.security.vault import CredentialVault, create_credential_vault
from elara.security.migration import MigrationEngine, create_migration_engine
from elara.security.audit import AuditLogger, create_audit_logger


class SecurityEngine:
    """
    ELARA Security Engine - Full encryption-at-rest with:
    - AES-256-GCM authenticated encryption
    - HKDF-SHA256 key derivation
    - Versioned blob format
    - Master key in OS keyring (with encrypted file fallback)
    - Credential vault
    - Migration from legacy Fernet storage
    - Key rotation without data loss
    - Audit logging
    """
    
    def __init__(
        self,
        vault_path: Optional[Path] = None,
        audit_log_path: Optional[Path] = None,
        use_keyring: bool = True,
        config_dir: Optional[Path] = None,
    ):
        """
        Initialize the SecurityEngine.
        
        Args:
            vault_path: Path to credential vault file
            audit_log_path: Path to audit log file
            use_keyring: Use OS keyring (default True, falls back to encrypted file)
            config_dir: Directory for keyring fallback config
        """
        self._vault_path = vault_path
        self._audit_log_path = audit_log_path
        self._use_keyring = use_keyring
        self._config_dir = config_dir
        self._lock = threading.RLock()
        
        self._keyring_manager: Optional[KeyringManager] = None
        self._audit_logger: Optional[AuditLogger] = None
        self._vault: Optional[CredentialVault] = None
        self._migration: Optional[MigrationEngine] = None
        self._initialized = False
    
    @property
    def keyring_manager(self) -> KeyringManager:
        """Lazy-load keyring manager."""
        if self._keyring_manager is None:
            self._keyring_manager = create_keyring_manager(self._config_dir)
        return self._keyring_manager
    
    @property
    def audit_logger(self) -> AuditLogger:
        """Lazy-load audit logger."""
        if self._audit_logger is None:
            self._audit_logger = create_audit_logger(self._audit_log_path)
        return self._audit_logger
    
    @property
    def vault(self) -> CredentialVault:
        """Lazy-load credential vault."""
        if self._vault is None:
            self._vault = create_credential_vault(
                vault_path=self._vault_path,
                keyring_manager=self.keyring_manager,
                audit_logger=self.audit_logger,
            )
            self._run_migration()
        assert self._vault is not None
        return self._vault
    
    @property
    def migration_engine(self) -> MigrationEngine:
        """Lazy-load migration engine."""
        if self._migration is None:
            self._migration = create_migration_engine(vault=self.vault)
        return self._migration
    
    def _run_migration(self) -> None:
        """Run automatic migration from legacy vault if needed."""
        try:
            migration = MigrationEngine(vault=self._vault)
            if migration.detect_legacy_vault():
                result = migration.migrate()
                if result.get("success") and result.get("migrated", 0) > 0:
                    self.audit_logger.log("auto_migration", result)
        except Exception:
            pass  # Migration failures should not block vault usage
    
    def initialize(self) -> None:
        """Initialize the engine (load vault, run migration)."""
        with self._lock:
            if not self._initialized:
                self.vault
                self._initialized = True
    
    # -------------------------------------------------------------------------
    # Credential operations (delegates to vault)
    # -------------------------------------------------------------------------
    
    def store_credential(
        self,
        site: str,
        username: str,
        password: str,
        metadata: Optional[dict] = None,
    ) -> None:
        """Store a credential in the vault."""
        self.vault.store_credential(site, username, password, metadata)
    
    def retrieve_credential(self, site: str, username: str) -> Optional[str]:
        """Retrieve a credential password from the vault."""
        return self.vault.retrieve_credential(site, username)
    
    def delete_credential(self, site: str, username: str) -> bool:
        """Delete a credential from the vault."""
        return self.vault.delete_credential(site, username)
    
    def list_credentials(self) -> list[dict]:
        """List all credentials (without passwords)."""
        return self.vault.list_credentials()
    
    # -------------------------------------------------------------------------
    # Generic encryption/decryption
    # -------------------------------------------------------------------------
    
    def encrypt_data(self, data: bytes, aad: bytes = b"") -> bytes:
        """
        Encrypt arbitrary data with the master key.
        
        Args:
            data: Plaintext data
            aad: Additional authenticated data
            
        Returns:
            Encrypted blob as bytes
        """
        engine = CryptoEngine(self.keyring_manager.ensure_master_key())
        blob = engine.encrypt(data, aad)
        return blob.to_bytes()
    
    def decrypt_data(self, data: bytes, aad: bytes = b"") -> bytes:
        """
        Decrypt data previously encrypted with encrypt_data.
        
        Args:
            data: Encrypted blob
            aad: Additional authenticated data
            
        Returns:
            Decrypted plaintext
        """
        engine = CryptoEngine(self.keyring_manager.ensure_master_key())
        blob = EncryptedBlob.from_bytes(data)
        return engine.decrypt(blob, aad)
    
    # -------------------------------------------------------------------------
    # Key management
    # -------------------------------------------------------------------------
    
    def get_master_key_fingerprint(self) -> str:
        """Get a SHA-256 fingerprint of the master key (not the key itself)."""
        import hashlib
        master_key = self.keyring_manager.ensure_master_key()
        return hashlib.sha256(master_key).hexdigest()
    
    def rotate_master_key(self, new_key: Optional[bytes] = None) -> int:
        """
        Rotate the master key and re-encrypt all vault credentials.
        
        Args:
            new_key: New master key (generated if None)
            
        Returns:
            Number of credentials re-encrypted
        """
        return self.vault.rotate_master_key(new_key)
    
    def get_keyring_backend(self) -> str:
        """Get the name of the active keyring backend."""
        return self.keyring_manager.backend_name
    
    def get_stats(self) -> dict:
        """Get security engine statistics."""
        return {
            "vault": self.vault.get_stats(),
            "keyring_backend": self.keyring_manager.backend_name,
            "master_key_fingerprint": self.get_master_key_fingerprint(),
        }
    
    # -------------------------------------------------------------------------
    # Migration
    # -------------------------------------------------------------------------
    
    def migrate(self, force: bool = False) -> dict:
        """Explicitly run migration from legacy vault."""
        return self.migration_engine.migrate(force=force)
    
    def has_legacy_vault(self) -> bool:
        """Check if legacy vault exists."""
        return self.migration_engine.detect_legacy_vault()


# Global singleton accessor
_engine_instance: Optional[SecurityEngine] = None
_engine_lock = threading.Lock()


def get_security_engine(
    vault_path: Optional[Path] = None,
    audit_log_path: Optional[Path] = None,
    use_keyring: bool = True,
    config_dir: Optional[Path] = None,
) -> SecurityEngine:
    """
    Get or create the global SecurityEngine instance.
    
    This is the recommended way to access the SecurityEngine from tools.
    """
    global _engine_instance
    with _engine_lock:
        if _engine_instance is None:
            _engine_instance = SecurityEngine(
                vault_path=vault_path,
                audit_log_path=audit_log_path,
                use_keyring=use_keyring,
                config_dir=config_dir,
            )
        return _engine_instance


def reset_security_engine() -> None:
    """Reset the global SecurityEngine instance (for testing)."""
    global _engine_instance
    with _engine_lock:
        _engine_instance = None