"""
OS Keyring integration with secure fallback for ELARA SecurityEngine.

Provides cross-platform master key storage:
- Windows: Credential Manager (via keyring backend)
- macOS: Keychain (via keyring backend)
- Linux: Secret Service (libsecret/gnome-keyring/kwallet via keyring backend)
- Fallback: Encrypted file with machine-bound key derivation (PKCS#8-aligned, PKCS8)
"""

from __future__ import annotations

import base64
import getpass
import hashlib
import os
import platform
import secrets
import subprocess
import sys
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

from elara.security.blob import CryptoEngine, EncryptedBlob


SERVICE_NAME = "elara"
MASTER_KEY_ACCOUNT = "master-key"
KEY_SIZE = 32
PBKDF2_ITERATIONS = 600_000
FALLBACK_KEY_FILE = ".elara_master_key.enc"
FALLBACK_SALT_FILE = ".elara_master_key.salt"


class KeyringError(Exception):
    """Base exception for keyring operations."""
    pass


class KeyringUnavailableError(KeyringError):
    """Raised when no keyring backend is available."""
    pass


class KeyringBackend(ABC):
    """Abstract base for keyring backends."""
    
    @abstractmethod
    def get_password(self, service: str, account: str) -> Optional[str]:
        pass
    
    @abstractmethod
    def set_password(self, service: str, account: str, password: str) -> None:
        pass
    
    @abstractmethod
    def delete_password(self, service: str, account: str) -> None:
        pass


class SystemKeyringBackend(KeyringBackend):
    """Wrapper around the `keyring` Python package."""
    
    def __init__(self):
        try:
            import keyring
            self._keyring = keyring
            # Test that a backend is actually available and not the fail backend
            backend = keyring.get_keyring()
            if backend is None:
                raise KeyringUnavailableError("No keyring backend available")
            # Check if it's the fail backend (no real backend installed)
            backend_name = type(backend).__name__
            if backend_name == "Keyring" or backend_name == "FailKeyring":
                raise KeyringUnavailableError("No real keyring backend available")
        except ImportError:
            raise KeyringUnavailableError("keyring module not installed")
        except Exception as e:
            raise KeyringUnavailableError(f"Keyring backend unavailable: {e}")
    
    def get_password(self, service: str, account: str) -> Optional[str]:
        try:
            return self._keyring.get_password(service, account)
        except Exception as e:
            raise KeyringError(f"Failed to get password: {e}")
    
    def set_password(self, service: str, account: str, password: str) -> None:
        try:
            self._keyring.set_password(service, account, password)
        except Exception as e:
            raise KeyringError(f"Failed to set password: {e}")
    
    def delete_password(self, service: str, account: str) -> None:
        try:
            self._keyring.delete_password(service, account)
        except Exception as e:
            raise KeyringError(f"Failed to delete password: {e}")


class FallbackKeyringBackend(KeyringBackend):
    """
    Encrypted file fallback for environments without OS keyring.
    
    Uses a machine-bound key derived from:
    - Machine ID (from /etc/machine-id, Windows MachineGuid, or generated)
    - User ID (username + UID)
    - Optional user-provided passphrase (env var ELARA_MASTER_PASSPHRASE)
    
    The master key is encrypted with AES-GCM using this derived key.
    """
    
    def __init__(self, config_dir: Optional[Path] = None):
        self.config_dir = config_dir or self._get_config_dir()
        self.config_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._key_file = self.config_dir / FALLBACK_KEY_FILE
        self._salt_file = self.config_dir / FALLBACK_SALT_FILE
        self._derived_key: Optional[bytes] = None
    
    def _get_config_dir(self) -> Path:
        """Get platform-appropriate config directory."""
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        return base / "elara"
    
    def _get_machine_id(self) -> bytes:
        """Get or generate a stable machine identifier."""
        machine_id_paths = [
            Path("/etc/machine-id"),
            Path("/var/lib/dbus/machine-id"),
        ]
        
        for p in machine_id_paths:
            if p.exists():
                return p.read_text().strip().encode()
        
        if sys.platform == "win32":
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                    value, _ = winreg.QueryValueEx(key, "MachineGuid")
                    return value.encode()
            except Exception:
                pass
        
        # Generate and persist a machine ID
        machine_id_file = self.config_dir / ".machine_id"
        if machine_id_file.exists():
            return machine_id_file.read_bytes()
        
        machine_id = secrets.token_bytes(16)
        machine_id_file.write_bytes(machine_id)
        machine_id_file.chmod(0o600)
        return machine_id
    
    def _get_user_id(self) -> bytes:
        """Get user identifier."""
        username = getpass.getuser()
        try:
            uid = os.getuid()
        except AttributeError:
            uid = 0
        return f"{username}:{uid}".encode()
    
    def _get_passphrase(self) -> Optional[bytes]:
        """Get optional passphrase from environment."""
        passphrase = os.environ.get("ELARA_MASTER_PASSPHRASE")
        return passphrase.encode() if passphrase else None
    
    def _derive_file_key(self) -> bytes:
        """Derive the file encryption key from machine/user/passphrase."""
        if self._derived_key is not None:
            return self._derived_key
        
        machine_id = self._get_machine_id()
        user_id = self._get_user_id()
        passphrase = self._get_passphrase()
        
        # Combine machine + user + optional passphrase
        seed = machine_id + b"|" + user_id
        if passphrase:
            seed += b"|" + passphrase
        
        # Use PBKDF2 for key derivation
        salt = self._get_or_create_salt()
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=PBKDF2_ITERATIONS,
        )
        self._derived_key = kdf.derive(seed)
        return self._derived_key
    
    def _get_or_create_salt(self) -> bytes:
        """Get or create persistent salt for PBKDF2."""
        if self._salt_file.exists():
            return self._salt_file.read_bytes()
        
        salt = secrets.token_bytes(16)
        self._salt_file.write_bytes(salt)
        self._salt_file.chmod(0o600)
        return salt
    
    def _get_file_engine(self) -> CryptoEngine:
        """Get CryptoEngine for encrypting/decrypting the master key file."""
        file_key = self._derive_file_key()
        return CryptoEngine(file_key)
    
    def _read_encrypted_master_key(self) -> Optional[bytes]:
        """Read and decrypt the master key from file."""
        if not self._key_file.exists():
            return None
        
        try:
            blob_data = self._key_file.read_bytes()
            blob = EncryptedBlob.from_bytes(blob_data)
            engine = self._get_file_engine()
            master_key = engine.decrypt(blob)
            if len(master_key) != KEY_SIZE:
                raise ValueError(f"Stored master key must be {KEY_SIZE} bytes")
            return master_key
        except Exception as exc:
            # A present but unreadable key is not the same as a missing key.
            # Propagate the failure so ensure_master_key() cannot silently
            # generate a replacement and destroy access to an existing vault.
            raise KeyringError(
                "Existing encrypted master key cannot be read; preserve the key and salt files and restore the original machine/user identity or passphrase"
            ) from exc
    
    def _write_encrypted_master_key(self, master_key: bytes) -> None:
        """Encrypt and write the master key to file."""
        engine = self._get_file_engine()
        blob = engine.encrypt(master_key)
        self._key_file.write_bytes(blob.to_bytes())
        self._key_file.chmod(0o600)
    
    def get_password(self, service: str, account: str) -> Optional[str]:
        if service != SERVICE_NAME or account != MASTER_KEY_ACCOUNT:
            return None
        
        master_key = self._read_encrypted_master_key()
        if master_key is None:
            return None
        
        # Return as base64 string
        return base64.b64encode(master_key).decode()
    
    def set_password(self, service: str, account: str, password: str) -> None:
        if service != SERVICE_NAME or account != MASTER_KEY_ACCOUNT:
            raise KeyringError(f"Invalid service/account: {service}/{account}")
        
        # Password is base64-encoded master key
        try:
            master_key = base64.b64decode(password)
        except Exception as e:
            raise KeyringError(f"Invalid master key encoding: {e}")
        
        if len(master_key) != KEY_SIZE:
            raise KeyringError(f"Master key must be {KEY_SIZE} bytes, got {len(master_key)}")
        
        self._write_encrypted_master_key(master_key)
    
    def delete_password(self, service: str, account: str) -> None:
        if service != SERVICE_NAME or account != MASTER_KEY_ACCOUNT:
            return
        
        if self._key_file.exists():
            self._key_file.unlink()
        if self._salt_file.exists():
            self._salt_file.unlink()


class KeyringManager:
    """
    High-level keyring manager with automatic backend selection.
    
    Tries backends in order:
    1. System keyring (keyring package)
    2. Fallback encrypted file
    
    Provides master key generation, storage, and retrieval.
    """
    
    def __init__(self, config_dir: Optional[Path] = None, prefer_fallback: bool = False):
        self.config_dir = config_dir
        self._backend: Optional[KeyringBackend] = None
        self._prefer_fallback = prefer_fallback
    
    def _get_backend(self) -> KeyringBackend:
        if self._backend is not None:
            return self._backend
        
        if not self._prefer_fallback:
            try:
                self._backend = SystemKeyringBackend()
                return self._backend
            except KeyringUnavailableError:
                pass
        
        # Fallback to encrypted file
        self._backend = FallbackKeyringBackend(self.config_dir)
        return self._backend
    
    def get_master_key(self) -> Optional[bytes]:
        """Retrieve the master key from keyring."""
        backend = self._get_backend()
        encoded = backend.get_password(SERVICE_NAME, MASTER_KEY_ACCOUNT)
        if encoded is None:
            return None
        try:
            return base64.b64decode(encoded)
        except Exception:
            return None
    
    def set_master_key(self, master_key: bytes) -> None:
        """Store the master key in keyring."""
        if len(master_key) != KEY_SIZE:
            raise ValueError(f"Master key must be {KEY_SIZE} bytes")
        
        encoded = base64.b64encode(master_key).decode()
        backend = self._get_backend()
        backend.set_password(SERVICE_NAME, MASTER_KEY_ACCOUNT, encoded)
    
    def delete_master_key(self) -> None:
        """Delete the master key from keyring."""
        backend = self._get_backend()
        backend.delete_password(SERVICE_NAME, MASTER_KEY_ACCOUNT)
    
    def generate_master_key(self) -> bytes:
        """Generate a new random master key."""
        return secrets.token_bytes(KEY_SIZE)
    
    def ensure_master_key(self) -> bytes:
        """Get existing master key or generate and store a new one."""
        existing = self.get_master_key()
        if existing is not None:
            return existing
        
        new_key = self.generate_master_key()
        self.set_master_key(new_key)
        return new_key
    
    def rotate_master_key(self, new_key: Optional[bytes] = None) -> bytes:
        """Rotate to a new master key."""
        if new_key is None:
            new_key = self.generate_master_key()
        self.set_master_key(new_key)
        return new_key
    
    @property
    def backend_name(self) -> str:
        """Get the name of the active backend."""
        backend = self._get_backend()
        if isinstance(backend, SystemKeyringBackend):
            return "system_keyring"
        elif isinstance(backend, FallbackKeyringBackend):
            return "fallback_file"
        return "unknown"


def create_keyring_manager(config_dir: Optional[Path] = None) -> KeyringManager:
    """Factory function to create a KeyringManager."""
    return KeyringManager(config_dir)