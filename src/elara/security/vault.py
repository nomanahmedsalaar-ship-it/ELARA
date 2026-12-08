"""
Credential Vault for ELARA SecurityEngine.

Provides encrypted storage for browser credentials (site, username, password)
with AES-256-GCM encryption, key rotation support, Fernet-to-AES-GCM migration,
and audit logging integration.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from elara.security.blob import CryptoEngine, EncryptedBlob, BlobVersion
from elara.security.keyring import KeyringManager, create_keyring_manager


VAULT_FILE_NAME = "credentials.vault"
VAULT_VERSION = 1


@dataclass(frozen=True)
class StoredCredential:
    """A stored credential (never holds plaintext password after storage)."""
    site: str
    username: str
    created_at: float
    updated_at: float
    metadata: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "site": self.site,
            "username": self.username,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "metadata": self.metadata,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> StoredCredential:
        return cls(
            site=data["site"],
            username=data["username"],
            created_at=data["created_at"],
            updated_at=data["updated_at"],
            metadata=data.get("metadata", {}),
        )


@dataclass
class VaultEntry:
    """Internal vault entry with encrypted password."""
    credential: StoredCredential
    encrypted_password: EncryptedBlob
    key_version: int = 1  # For key rotation tracking


class CredentialVault:
    """
    Encrypted credential vault using AES-256-GCM.
    
    Features:
    - Per-credential encryption with unique nonces
    - Master key from OS keyring (with encrypted file fallback)
    - Key rotation support (re-encrypt all credentials with new master key)
    - Thread-safe operations
    - Atomic writes (write to temp, then rename)
    - Audit logging hooks
    """
    
    def __init__(
        self,
        vault_path: Optional[Path] = None,
        keyring_manager: Optional[KeyringManager] = None,
        audit_logger: Optional[Any] = None,
    ):
        """
        Initialize the credential vault.
        
        Args:
            vault_path: Path to vault file (default: ~/.elara/vault/credentials.vault)
            keyring_manager: KeyringManager instance (created if not provided)
            audit_logger: Optional audit logger with .log(event_type, details) method
        """
        if vault_path is None:
            vault_dir = Path.home() / ".elara" / "vault"
            vault_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            vault_path = vault_dir / VAULT_FILE_NAME
        
        self.vault_path = vault_path
        self.keyring_manager = keyring_manager or create_keyring_manager()
        self.audit_logger = audit_logger
        self._lock = threading.RLock()
        self._entries: dict[str, VaultEntry] = {}  # key: "site|username"
        self._crypto_engine: Optional[CryptoEngine] = None
        self._master_key: Optional[bytes] = None
        self._initialized = False
    
    def _get_master_key(self) -> bytes:
        """Get or create master key."""
        if self._master_key is not None:
            return self._master_key
        
        self._master_key = self.keyring_manager.ensure_master_key()
        return self._master_key
    
    def _get_crypto_engine(self) -> CryptoEngine:
        """Get or create crypto engine."""
        if self._crypto_engine is None:
            self._crypto_engine = CryptoEngine(self._get_master_key())
        return self._crypto_engine
    
    def _make_key(self, site: str, username: str) -> str:
        """Create internal storage key."""
        return f"{site}|{username}"
    
    def _audit(self, event_type: str, details: dict) -> None:
        """Log audit event if logger available."""
        if self.audit_logger and hasattr(self.audit_logger, "log"):
            try:
                self.audit_logger.log(event_type, details)
            except Exception:
                pass  # Audit logging failures should not break operations
    
    def initialize(self) -> None:
        """Load vault from disk."""
        with self._lock:
            if self._initialized:
                return
            
            if self.vault_path.exists():
                self._load_vault()
            
            self._initialized = True
    
    def _load_vault(self) -> None:
        """Load and decrypt vault from disk."""
        try:
            data = self.vault_path.read_bytes()
            vault_data = json.loads(data.decode())
            
            if vault_data.get("version") != VAULT_VERSION:
                raise ValueError(f"Unsupported vault version: {vault_data.get('version')}")
            
            engine = self._get_crypto_engine()
            
            for entry_data in vault_data.get("entries", []):
                site = entry_data["site"]
                username = entry_data["username"]
                key = self._make_key(site, username)
                
                encrypted_password = EncryptedBlob.from_bytes(
                    bytes.fromhex(entry_data["encrypted_password"])
                )
                
                credential = StoredCredential.from_dict(entry_data["credential"])
                
                self._entries[key] = VaultEntry(
                    credential=credential,
                    encrypted_password=encrypted_password,
                    key_version=entry_data.get("key_version", 1),
                )
            
            self._audit("vault_load", {
                "entries_count": len(self._entries),
                "vault_path": str(self.vault_path),
            })
        
        except Exception as e:
            self._audit("vault_load_failed", {"error": str(e)})
            # Never silently replace an unreadable vault with an empty one.
            # Doing so makes the next write destroy the user's only encrypted
            # copy of provider credentials. Fail closed and preserve the file.
            raise ValueError(
                f"Credential vault could not be loaded; original file preserved: {self.vault_path}"
            ) from e
    
    def _save_vault(self) -> None:
        """Atomically save vault to disk."""
        vault_data = {
            "version": VAULT_VERSION,
            "entries": [],
        }
        
        for entry in self._entries.values():
            vault_data["entries"].append({
                "site": entry.credential.site,
                "username": entry.credential.username,
                "credential": entry.credential.to_dict(),
                "encrypted_password": entry.encrypted_password.to_bytes().hex(),
                "key_version": entry.key_version,
            })
        
        # Ensure custom/nested vault paths are ready before the atomic write.
        # Account-scoped vault factories and callers may supply a path whose
        # parent directory has not been created yet.
        self.vault_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.vault_path.parent.chmod(0o700)
        except OSError:
            pass

        # Atomic write: write to temp, then rename
        temp_path = self.vault_path.with_suffix(".tmp")
        try:
            temp_path.write_bytes(json.dumps(vault_data, separators=(",", ":")).encode())
            temp_path.chmod(0o600)
            temp_path.replace(self.vault_path)
        except Exception:
            if temp_path.exists():
                temp_path.unlink()
            raise
    
    def store_credential(
        self,
        site: str,
        username: str,
        password: str,
        metadata: Optional[dict] = None,
    ) -> None:
        """
        Store a credential.
        
        Args:
            site: Site/origin (e.g., "https://github.com")
            username: Username/email
            password: Plaintext password (encrypted before storage)
            metadata: Optional metadata dict
        """
        if not site or not username:
            raise ValueError("Site and username are required")
        if not password:
            raise ValueError("Password cannot be empty")
        
        with self._lock:
            self.initialize()
            
            engine = self._get_crypto_engine()
            now = time.time()
            key = self._make_key(site, username)
            
            encrypted_password = engine.encrypt(password.encode())
            
            credential = StoredCredential(
                site=site,
                username=username,
                created_at=now if key not in self._entries else self._entries[key].credential.created_at,
                updated_at=now,
                metadata=metadata or {},
            )
            
            self._entries[key] = VaultEntry(
                credential=credential,
                encrypted_password=encrypted_password,
                key_version=1,
            )
            
            self._save_vault()
            
            self._audit("credential_store", {
                "site": site,
                "username": username,
                "is_update": key in self._entries,
            })
    
    def retrieve_credential(self, site: str, username: str) -> Optional[str]:
        """
        Retrieve a plaintext password.
        
        Args:
            site: Site/origin
            username: Username/email
            
        Returns:
            Plaintext password or None if not found
        """
        if not site or not username:
            return None
        
        with self._lock:
            self.initialize()
            
            key = self._make_key(site, username)
            entry = self._entries.get(key)
            
            if entry is None:
                self._audit("credential_retrieve_not_found", {"site": site, "username": username})
                return None
            
            try:
                engine = self._get_crypto_engine()
                plaintext = engine.decrypt(entry.encrypted_password)
                password = plaintext.decode()
                
                self._audit("credential_retrieve", {"site": site, "username": username})
                return password
            
            except Exception as e:
                self._audit("credential_retrieve_failed", {
                    "site": site,
                    "username": username,
                    "error": str(e),
                })
                # A decryption failure is not equivalent to an absent
                # credential. Fail closed so callers cannot silently treat
                # an unreadable vault as an unconfigured provider.
                raise ValueError(
                    "Stored credential could not be decrypted; preserve the vault and key material"
                ) from e
    
    def delete_credential(self, site: str, username: str) -> bool:
        """
        Delete a credential.
        
        Returns:
            True if credential was found and deleted, False if not found
        """
        if not site or not username:
            return False
        
        with self._lock:
            self.initialize()
            
            key = self._make_key(site, username)
            if key not in self._entries:
                return False
            
            del self._entries[key]
            self._save_vault()
            
            self._audit("credential_delete", {"site": site, "username": username})
            return True
    
    def list_credentials(self) -> list[dict]:
        """
        List all credentials (without passwords).
        
        Returns:
            List of dicts with site, username, created_at, updated_at, metadata
        """
        with self._lock:
            self.initialize()
            
            result = []
            for entry in self._entries.values():
                cred = entry.credential
                result.append({
                    "site": cred.site,
                    "username": cred.username,
                    "created_at": cred.created_at,
                    "updated_at": cred.updated_at,
                    "metadata": cred.metadata,
                })
            
            self._audit("credential_list", {"count": len(result)})
            return result
    
    def get_credential_metadata(self, site: str, username: str) -> Optional[dict]:
        """Get credential metadata without password."""
        with self._lock:
            self.initialize()
            key = self._make_key(site, username)
            entry = self._entries.get(key)
            if entry is None:
                return None
            return {
                "site": entry.credential.site,
                "username": entry.credential.username,
                "created_at": entry.credential.created_at,
                "updated_at": entry.credential.updated_at,
                "metadata": entry.credential.metadata,
                "key_version": entry.key_version,
            }
    
    def rotate_master_key(self, new_master_key: Optional[bytes] = None) -> int:
        """
        Rotate the master key and re-encrypt all credentials.
        
        Args:
            new_master_key: New master key (generated if not provided)
            
        Returns:
            Number of credentials re-encrypted
        """
        with self._lock:
            self.initialize()
            
            if new_master_key is None:
                new_master_key = self.keyring_manager.generate_master_key()
            
            old_engine = self._get_crypto_engine()
            new_engine = CryptoEngine(new_master_key)
            
            # Decrypt every entry before changing either the vault or keyring.
            # If one entry is unreadable, abort without partially rotating keys.
            plaintext_entries: dict[str, bytes] = {}
            for key, entry in self._entries.items():
                try:
                    plaintext_entries[key] = old_engine.decrypt(entry.encrypted_password)
                except Exception as exc:
                    self._audit("credential_rotate_failed", {
                        "site": entry.credential.site,
                        "username": entry.credential.username,
                        "error": str(exc),
                    })
                    raise ValueError(
                        "Master-key rotation aborted: at least one credential could not be decrypted"
                    ) from exc

            rotated_entries: dict[str, VaultEntry] = {}
            for key, entry in self._entries.items():
                rotated_entries[key] = VaultEntry(
                    credential=entry.credential,
                    encrypted_password=new_engine.encrypt(plaintext_entries[key]),
                    key_version=entry.key_version + 1,
                )
            reencrypted = len(rotated_entries)

            # Update master key in keyring only after all entries were re-encrypted.
            previous_master_key = self._master_key or self.keyring_manager.ensure_master_key()
            self.keyring_manager.set_master_key(new_master_key)
            self._master_key = new_master_key
            self._crypto_engine = new_engine
            
            # Save vault with new encryption
            previous_entries = self._entries
            self._entries = rotated_entries
            try:
                self._save_vault()
            except Exception:
                self._entries = previous_entries
                # Restore both the keyring and in-memory crypto state so the
                # unchanged on-disk vault remains readable.
                try:
                    self.keyring_manager.set_master_key(previous_master_key)
                finally:
                    self._master_key = previous_master_key
                    self._crypto_engine = old_engine
                raise
            
            self._audit("master_key_rotate", {
                "reencrypted_count": reencrypted,
                "total_count": len(self._entries),
            })
            
            return reencrypted
    
    def get_stats(self) -> dict:
        """Get vault statistics."""
        with self._lock:
            self.initialize()
            return {
                "total_credentials": len(self._entries),
                "vault_path": str(self.vault_path),
                "vault_exists": self.vault_path.exists(),
                "vault_size_bytes": self.vault_path.stat().st_size if self.vault_path.exists() else 0,
                "keyring_backend": self.keyring_manager.backend_name,
            }
    
    def export_credentials(self) -> list[dict]:
        """
        Export all credentials with plaintext passwords (for backup/migration).
        
        WARNING: Returns plaintext passwords. Use with extreme caution.
        
        Returns:
            List of dicts with site, username, password, metadata
        """
        with self._lock:
            self.initialize()
            
            engine = self._get_crypto_engine()
            result = []
            
            for entry in self._entries.values():
                try:
                    plaintext = engine.decrypt(entry.encrypted_password)
                    result.append({
                        "site": entry.credential.site,
                        "username": entry.credential.username,
                        "password": plaintext.decode(),
                        "metadata": entry.credential.metadata,
                    })
                except Exception as exc:
                    # Never produce a partial backup/export when any entry
                    # cannot be decrypted; that would silently omit secrets.
                    raise ValueError(
                        "Credential export aborted because a stored entry could not be decrypted"
                    ) from exc
            
            self._audit("credential_export", {"count": len(result)})
            return result
    
    def import_credentials(self, credentials: list[dict], overwrite: bool = False) -> int:
        """
        Import credentials from export format.
        
        Args:
            credentials: List of dicts with site, username, password, metadata
            overwrite: Whether to overwrite existing credentials
            
        Returns:
            Number of credentials imported
        """
        with self._lock:
            self.initialize()
            
            imported = 0
            for cred in credentials:
                site = cred.get("site")
                username = cred.get("username")
                password = cred.get("password")
                metadata = cred.get("metadata", {})
                
                if not site or not username or not password:
                    continue
                
                key = self._make_key(site, username)
                if key in self._entries and not overwrite:
                    continue
                
                self.store_credential(site, username, password, metadata)
                imported += 1
            
            self._audit("credential_import", {"imported": imported})
            return imported


def create_credential_vault(
    vault_path: Optional[Path] = None,
    keyring_manager: Optional[KeyringManager] = None,
    audit_logger: Optional[Any] = None,
) -> CredentialVault:
    """Factory function to create a CredentialVault."""
    return CredentialVault(vault_path=vault_path, keyring_manager=keyring_manager, audit_logger=audit_logger)