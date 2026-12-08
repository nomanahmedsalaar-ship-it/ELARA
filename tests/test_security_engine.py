"""
Tests for ELARA SecurityEngine (B1 Blocker).

Tests cover:
- Blob format (pack/unpack, encryption/decryption)
- Keyring backend (system keyring + fallback)
- Credential vault (store/retrieve/delete/list)
- Migration from legacy Fernet storage
- Audit logging
- SecurityEngine integration
"""

import base64
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from elara.security.blob import BlobFormat, BlobVersion, CryptoEngine, EncryptedBlob
from elara.security.keyring import (
    FallbackKeyringBackend,
    KeyringBackend,
    KeyringError,
    KeyringManager,
    SystemKeyringBackend,
    create_keyring_manager,
    KEY_SIZE,
    PBKDF2_ITERATIONS,
)
from elara.security.vault import CredentialVault, StoredCredential, create_credential_vault
from elara.security.migration import MigrationEngine, create_migration_engine
from elara.security.audit import AuditLogger, create_audit_logger
from elara.security.engine import SecurityEngine, get_security_engine, reset_security_engine


# =============================================================================
# Blob Format Tests
# =============================================================================

class TestBlobFormat:
    def test_pack_unpack_roundtrip(self):
        """Test blob serialization roundtrip."""
        nonce = b"123456789012"
        ciphertext = b"encrypted_data_here"
        tag = b"1234567890123456"
        
        packed = BlobFormat.pack(BlobVersion.V1_AES256_GCM, nonce, ciphertext, tag)
        version, unpacked_nonce, unpacked_ciphertext, unpacked_tag = BlobFormat.unpack(packed)
        
        assert version == BlobVersion.V1_AES256_GCM
        assert unpacked_nonce == nonce
        assert unpacked_ciphertext == ciphertext
        assert unpacked_tag == tag
    
    def test_invalid_magic(self):
        """Test detection of invalid magic bytes."""
        bad_data = b"XXXX" + b"\x01" + b"123456789012" + b"data" + b"1234567890123456"
        with pytest.raises(ValueError, match="Invalid magic"):
            BlobFormat.unpack(bad_data)
    
    def test_unsupported_version(self):
        """Test detection of unsupported version."""
        bad_data = b"ELRA" + b"\xFF" + b"123456789012" + b"data" + b"1234567890123456"
        with pytest.raises(ValueError, match="Unsupported blob version"):
            BlobFormat.unpack(bad_data)


class TestCryptoEngine:
    def test_encrypt_decrypt_roundtrip(self):
        """Test encryption/decryption roundtrip."""
        master_key = b"0" * 32
        engine = CryptoEngine(master_key)
        plaintext = b"Hello, World!"
        
        blob = engine.encrypt(plaintext)
        decrypted = engine.decrypt(blob)
        
        assert decrypted == plaintext
    
    def test_encrypt_with_aad(self):
        """Test encryption with additional authenticated data."""
        master_key = b"0" * 32
        engine = CryptoEngine(master_key)
        plaintext = b"Secret message"
        aad = b"authenticated_data"
        
        blob = engine.encrypt(plaintext, aad=aad)
        decrypted = engine.decrypt(blob, aad=aad)
        
        assert decrypted == plaintext
    
    def test_decrypt_wrong_aad(self):
        """Test that decryption fails with wrong AAD."""
        master_key = b"0" * 32
        engine = CryptoEngine(master_key)
        plaintext = b"Secret message"
        
        blob = engine.encrypt(plaintext, aad=b"correct_aad")
        
        with pytest.raises(Exception):  # AES-GCM auth failure
            engine.decrypt(blob, aad=b"wrong_aad")
    
    def test_unique_nonces(self):
        """Test that each encryption uses a unique nonce."""
        master_key = b"0" * 32
        engine = CryptoEngine(master_key)
        plaintext = b"Same plaintext"
        
        blob1 = engine.encrypt(plaintext)
        blob2 = engine.encrypt(plaintext)
        
        assert blob1.nonce != blob2.nonce
        assert blob1.ciphertext != blob2.ciphertext
    
    def test_invalid_key_length(self):
        """Test that invalid key length raises error."""
        with pytest.raises(ValueError, match="32 bytes"):
            CryptoEngine(b"short_key")


class TestEncryptedBlob:
    def test_to_bytes_from_bytes(self):
        """Test blob serialization."""
        blob = EncryptedBlob(
            version=BlobVersion.V1_AES256_GCM,
            nonce=b"123456789012",
            ciphertext=b"encrypted",
            tag=b"1234567890123456",
        )
        
        serialized = blob.to_bytes()
        deserialized = EncryptedBlob.from_bytes(serialized)
        
        assert deserialized.version == blob.version
        assert deserialized.nonce == blob.nonce
        assert deserialized.ciphertext == blob.ciphertext
        assert deserialized.tag == blob.tag


# =============================================================================
# Keyring Tests
# =============================================================================

class TestFallbackKeyringBackend:
    @pytest.fixture
    def temp_config_dir(self):
        """Create a temporary config directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)
    
    def test_get_set_password(self, temp_config_dir):
        """Test password storage and retrieval."""
        backend = FallbackKeyringBackend(config_dir=temp_config_dir)
        
        key = b"0123456789abcdef0123456789abcdef"  # 32 bytes
        backend.set_password("elara", "master-key", base64.b64encode(key).decode())
        retrieved = backend.get_password("elara", "master-key")
        
        assert retrieved is not None
        assert base64.b64decode(retrieved) == key
    
    def test_delete_password(self, temp_config_dir):
        """Test password deletion."""
        backend = FallbackKeyringBackend(config_dir=temp_config_dir)
        
        key = b"0123456789abcdef0123456789abcdef"  # 32 bytes
        backend.set_password("elara", "master-key", base64.b64encode(key).decode())
        backend.delete_password("elara", "master-key")
        
        retrieved = backend.get_password("elara", "master-key")
        assert retrieved is None
    
    def test_invalid_service_account(self, temp_config_dir):
        """Test that only elara/master-key is supported."""
        backend = FallbackKeyringBackend(config_dir=temp_config_dir)
        
        result = backend.get_password("other", "account")
        assert result is None

    def test_unreadable_existing_master_key_fails_closed(self, temp_config_dir, monkeypatch):
        """A changed machine identity must not be treated as a missing key."""
        original = FallbackKeyringBackend(config_dir=temp_config_dir)
        master_key = b"0123456789abcdef0123456789abcdef"
        original.set_password(
            "elara", "master-key", base64.b64encode(master_key).decode()
        )
        key_file = temp_config_dir / ".elara_master_key.enc"
        salt_file = temp_config_dir / ".elara_master_key.salt"
        original_key_file = key_file.read_bytes()
        original_salt_file = salt_file.read_bytes()

        moved = FallbackKeyringBackend(config_dir=temp_config_dir)
        monkeypatch.setattr(moved, "_get_machine_id", lambda: b"different-machine")
        manager = KeyringManager(config_dir=temp_config_dir, prefer_fallback=True)
        manager._backend = moved

        with pytest.raises(KeyringError, match="Existing encrypted master key"):
            manager.ensure_master_key()

        assert key_file.read_bytes() == original_key_file
        assert salt_file.read_bytes() == original_salt_file

    def test_corrupt_existing_master_key_fails_closed(self, temp_config_dir):
        """A corrupt key file must not be silently replaced with a new key."""
        backend = FallbackKeyringBackend(config_dir=temp_config_dir)
        key_file = temp_config_dir / ".elara_master_key.enc"
        key_file.write_bytes(b"not-a-valid-encrypted-blob")
        original_bytes = key_file.read_bytes()
        manager = KeyringManager(config_dir=temp_config_dir, prefer_fallback=True)

        with pytest.raises(KeyringError, match="Existing encrypted master key"):
            manager.ensure_master_key()

        assert key_file.read_bytes() == original_bytes


class TestKeyringManager:
    @pytest.fixture
    def temp_config_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)
    
    def test_ensure_master_key_creates_key(self, temp_config_dir):
        """Test that ensure_master_key creates a new key."""
        manager = KeyringManager(config_dir=temp_config_dir, prefer_fallback=True)
        
        key = manager.ensure_master_key()
        
        assert len(key) == KEY_SIZE
        # Verify it can be retrieved again
        retrieved = manager.get_master_key()
        assert retrieved == key
    
    def test_generate_master_key(self, temp_config_dir):
        """Test master key generation."""
        manager = KeyringManager(config_dir=temp_config_dir, prefer_fallback=True)
        
        key1 = manager.generate_master_key()
        key2 = manager.generate_master_key()
        
        assert len(key1) == KEY_SIZE
        assert len(key2) == KEY_SIZE
        assert key1 != key2  # Keys should be unique
    
    def test_rotate_master_key(self, temp_config_dir):
        """Test master key rotation."""
        manager = KeyringManager(config_dir=temp_config_dir, prefer_fallback=True)
        
        old_key = manager.ensure_master_key()
        new_key = manager.rotate_master_key()
        
        assert len(new_key) == KEY_SIZE
        assert new_key != old_key
        
        retrieved = manager.get_master_key()
        assert retrieved == new_key
    
    def test_backend_name(self, temp_config_dir):
        """Test backend name reporting."""
        manager = KeyringManager(config_dir=temp_config_dir, prefer_fallback=True)
        
        assert manager.backend_name == "fallback_file"


# =============================================================================
# Credential Vault Tests
# =============================================================================

class TestCredentialVault:
    @pytest.fixture
    def temp_vault(self):
        """Create a temporary vault."""
        with tempfile.TemporaryDirectory() as tmpdir:
            vault_path = Path(tmpdir) / "test.vault"
            config_dir = Path(tmpdir) / "config"
            config_dir.mkdir()
            
            vault = create_credential_vault(
                vault_path=vault_path,
                keyring_manager=KeyringManager(config_dir=config_dir, prefer_fallback=True),
            )
            yield vault
    
    def test_store_retrieve_credential(self, temp_vault):
        """Test storing and retrieving a credential."""
        vault = temp_vault
        
        vault.store_credential("https://example.com", "user@example.com", "password123")
        retrieved = vault.retrieve_credential("https://example.com", "user@example.com")
        
        assert retrieved == "password123"
    
    def test_delete_credential(self, temp_vault):
        """Test deleting a credential."""
        vault = temp_vault
        
        vault.store_credential("https://example.com", "user@example.com", "password123")
        result = vault.delete_credential("https://example.com", "user@example.com")
        
        assert result is True
        retrieved = vault.retrieve_credential("https://example.com", "user@example.com")
        assert retrieved is None
    
    def test_list_credentials(self, temp_vault):
        """Test listing credentials."""
        vault = temp_vault
        
        vault.store_credential("https://site1.com", "user1", "pass1")
        vault.store_credential("https://site2.com", "user2", "pass2")
        
        creds = vault.list_credentials()
        
        assert len(creds) == 2
        sites = {c["site"] for c in creds}
        assert "https://site1.com" in sites
        assert "https://site2.com" in sites
    
    def test_update_credential(self, temp_vault):
        """Test updating an existing credential."""
        vault = temp_vault
        
        vault.store_credential("https://example.com", "user", "old_password")
        vault.store_credential("https://example.com", "user", "new_password")
        
        retrieved = vault.retrieve_credential("https://example.com", "user")
        assert retrieved == "new_password"
    
    def test_get_credential_metadata(self, temp_vault):
        """Test getting credential metadata."""
        vault = temp_vault
        
        vault.store_credential("https://example.com", "user", "password", metadata={"notes": "test"})
        metadata = vault.get_credential_metadata("https://example.com", "user")
        
        assert metadata is not None
        assert metadata["site"] == "https://example.com"
        assert metadata["username"] == "user"
        assert metadata["metadata"]["notes"] == "test"
        assert "key_version" in metadata

    def test_unreadable_credential_does_not_look_missing(self, temp_vault):
        """Wrong-key decryption must raise rather than masquerade as no credential."""
        vault = temp_vault
        vault.store_credential("https://example.com", "user", "secret")
        entry = vault._entries["https://example.com|user"]
        entry.encrypted_password = CryptoEngine(b"x" * 32).encrypt(b"secret")

        with pytest.raises(ValueError, match="could not be decrypted"):
            vault.retrieve_credential("https://example.com", "user")

    def test_export_aborts_instead_of_silently_skipping_unreadable_credentials(
        self, temp_vault
    ):
        vault = temp_vault
        vault.store_credential("https://example.com", "user", "secret")
        entry = vault._entries["https://example.com|user"]
        entry.encrypted_password = CryptoEngine(b"x" * 32).encrypt(b"secret")

        with pytest.raises(ValueError, match="export aborted"):
            vault.export_credentials()

    def test_rotation_aborts_before_changing_key_when_entry_is_unreadable(
        self, temp_vault
    ):
        vault = temp_vault
        vault.store_credential("https://example.com", "user", "secret")
        original_key = vault.keyring_manager.ensure_master_key()
        original_file = vault.vault_path.read_bytes()
        entry = vault._entries["https://example.com|user"]
        entry.encrypted_password = CryptoEngine(b"x" * 32).encrypt(b"secret")

        with pytest.raises(ValueError, match="rotation aborted"):
            vault.rotate_master_key(b"n" * 32)

        assert vault.keyring_manager.ensure_master_key() == original_key
        assert vault.vault_path.read_bytes() == original_file


# =============================================================================
# Migration Engine Tests
# =============================================================================

class TestMigrationEngine:
    @pytest.fixture
    def temp_migration_env(self):
        """Create a temporary migration environment."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Create legacy vault
            legacy_dir = tmpdir / "legacy"
            legacy_dir.mkdir()
            
            # Create new vault
            new_dir = tmpdir / "new"
            new_dir.mkdir()
            
            yield {
                "legacy_dir": legacy_dir,
                "new_dir": new_dir,
            }
    
    def test_detect_legacy_vault(self, temp_migration_env):
        """Test detection of legacy vault."""
        # Create a fake legacy vault
        legacy_file = temp_migration_env["legacy_dir"] / "credentials.enc"
        key_file = temp_migration_env["legacy_dir"] / "credentials.enc.key"
        
        legacy_file.write_bytes(b"fake_encrypted_data")
        key_file.write_bytes(b"fake_key")
        
        # Patch the legacy vault paths
        with patch("elara.security.migration.LEGACY_CREDENTIALS_FILE", legacy_file):
            with patch("elara.security.migration.LEGACY_KEY_FILE", key_file):
                engine = MigrationEngine(
                    vault=create_credential_vault(vault_path=temp_migration_env["new_dir"] / "vault"),
                    keyring_manager=KeyringManager(
                        config_dir=temp_migration_env["new_dir"] / "config",
                        prefer_fallback=True,
                    ),
                )
                
                assert engine.detect_legacy_vault() is True


# =============================================================================
# Audit Logger Tests
# =============================================================================

class TestAuditLogger:
    @pytest.fixture
    def temp_audit_log(self):
        """Create a temporary audit log."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "audit.log"
            yield log_path
    
    def test_log_event(self, temp_audit_log):
        """Test logging an event."""
        logger = create_audit_logger(log_path=temp_audit_log)
        
        entry = logger.log("test_event", {"user": "test", "action": "login"})
        
        assert entry["event_type"] == "test_event"
        assert entry["details"]["user"] == "test"
    
    def test_redact_sensitive(self, temp_audit_log):
        """Test that sensitive data is redacted."""
        logger = create_audit_logger(log_path=temp_audit_log)
        
        entry = logger.log("credential_store", {"password": "secret123", "site": "example.com"})
        
        assert entry["details"]["password"] == "[REDACTED]"
        assert entry["details"]["site"] == "example.com"
    
    def test_get_entries(self, temp_audit_log):
        """Test reading log entries."""
        logger = create_audit_logger(log_path=temp_audit_log)
        
        logger.log("event1", {"data": "value1"})
        logger.log("event2", {"data": "value2"})
        logger.log("event1", {"data": "value3"})
        
        entries = logger.get_entries(event_type="event1", limit=2)
        
        assert len(entries) == 2
        # Most recent first
        assert entries[0]["details"]["data"] == "value3"


# =============================================================================
# SecurityEngine Integration Tests
# =============================================================================

class TestSecurityEngine:
    @pytest.fixture
    def temp_engine(self):
        """Create a temporary SecurityEngine."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            vault_path = tmpdir / "vault"
            vault_path.mkdir()
            
            config_dir = tmpdir / "config"
            config_dir.mkdir()
            
            engine = SecurityEngine(
                vault_path=vault_path / "credentials.vault",
                config_dir=config_dir,
            )
            yield engine
            
            # Cleanup
            reset_security_engine()
    
    def test_store_retrieve_via_engine(self, temp_engine):
        """Test credential operations via SecurityEngine."""
        temp_engine.store_credential("https://test.com", "testuser", "testpass")
        retrieved = temp_engine.retrieve_credential("https://test.com", "testuser")
        
        assert retrieved == "testpass"
    
    def test_list_credentials_via_engine(self, temp_engine):
        """Test listing credentials via SecurityEngine."""
        temp_engine.store_credential("https://site1.com", "user1", "pass1")
        temp_engine.store_credential("https://site2.com", "user2", "pass2")
        
        creds = temp_engine.list_credentials()
        
        assert len(creds) == 2
    
    def test_encrypt_decrypt_data(self, temp_engine):
        """Test generic data encryption/decryption."""
        data = b"Secret data to encrypt"
        
        encrypted = temp_engine.encrypt_data(data)
        decrypted = temp_engine.decrypt_data(encrypted)
        
        assert decrypted == data
    
    def test_get_stats(self, temp_engine):
        """Test getting engine statistics."""
        stats = temp_engine.get_stats()
        
        assert "vault" in stats
        assert "keyring_backend" in stats
        assert "master_key_fingerprint" in stats
    
    def test_get_keyring_backend(self, temp_engine):
        """Test getting keyring backend name."""
        backend = temp_engine.get_keyring_backend()
        
        assert backend in ("system_keyring", "fallback_file")


# =============================================================================
# BrowserVaultTool Integration
# =============================================================================

class TestBrowserVaultToolIntegration:
    """Integration tests for BrowserVaultTool with SecurityEngine."""
    
    @pytest.fixture
    def temp_vault_tool_env(self):
        """Create a temporary environment for vault tool testing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Set up environment for isolated testing
            os.environ["ELARA_VAULT_PATH"] = str(tmpdir / "vault")
            os.environ["ELARA_CONFIG_DIR"] = str(tmpdir / "config")
            
            yield tmpdir
            
            # Cleanup
            if "ELARA_VAULT_PATH" in os.environ:
                del os.environ["ELARA_VAULT_PATH"]
            if "ELARA_CONFIG_DIR" in os.environ:
                del os.environ["ELARA_CONFIG_DIR"]
    
    def test_vault_tool_uses_security_engine(self, temp_vault_tool_env):
        """Test that BrowserVaultTool uses SecurityEngine."""
        from elara.tools.browser import BrowserVaultTool
        
        tool = BrowserVaultTool()
        security = tool._get_security_engine()
        
        assert security is not None
        assert isinstance(security, SecurityEngine)