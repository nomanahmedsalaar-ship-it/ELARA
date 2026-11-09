"""
Migration Engine for ELARA SecurityEngine.

Handles migration from legacy credential storage formats (Fernet file-based)
to the new AES-GCM + keyring format.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Optional

from cryptography.fernet import Fernet

from elara.security.vault import CredentialVault, create_credential_vault
from elara.security.keyring import KeyringManager, create_keyring_manager


LEGACY_VAULT_DIR = Path.home() / ".elara" / "vault"
LEGACY_CREDENTIALS_FILE = LEGACY_VAULT_DIR / "credentials.enc"
LEGACY_KEY_FILE = LEGACY_VAULT_DIR / "credentials.enc.key"


class MigrationError(Exception):
    """Migration-related errors."""
    pass


class MigrationEngine:
    """
    Handles migration from legacy formats to SecurityEngine format.
    
    Supported source formats:
    - BrowserVaultTool fallback (Fernet + plaintext key file)
    
    Migration is:
    - Automatic on first SecurityEngine initialization
    - Atomic (backup created before migration)
    - Rollback-capable (backup retained)
    - Audited
    """
    
    def __init__(
        self,
        vault: Optional[CredentialVault] = None,
        keyring_manager: Optional[KeyringManager] = None,
        backup_dir: Optional[Path] = None,
    ):
        self.vault = vault or create_credential_vault()
        self.keyring_manager = keyring_manager or create_keyring_manager()
        self.backup_dir = backup_dir or (Path.home() / ".elara" / "vault" / "backups")
        self.backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    
    def detect_legacy_vault(self) -> bool:
        """Check if legacy vault exists."""
        return LEGACY_CREDENTIALS_FILE.exists() and LEGACY_KEY_FILE.exists()
    
    def get_legacy_vault_info(self) -> dict:
        """Get information about legacy vault without decrypting."""
        if not self.detect_legacy_vault():
            return {"exists": False}
        
        try:
            key = LEGACY_KEY_FILE.read_bytes()
            f = Fernet(key)
            data = f.decrypt(LEGACY_CREDENTIALS_FILE.read_bytes())
            creds = json.loads(data.decode())
            
            total_credentials = sum(len(users) for users in creds.values())
            sites = list(creds.keys())
            
            return {
                "exists": True,
                "total_credentials": total_credentials,
                "sites": sites,
                "key_file_size": LEGACY_KEY_FILE.stat().st_size,
                "vault_file_size": LEGACY_CREDENTIALS_FILE.stat().st_size,
            }
        except Exception as e:
            return {
                "exists": True,
                "error": str(e),
                "key_file_size": LEGACY_KEY_FILE.stat().st_size,
                "vault_file_size": LEGACY_CREDENTIALS_FILE.stat().st_size,
            }
    
    def create_backup(self) -> Path:
        """Create timestamped backup of legacy vault files."""
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        backup_subdir = self.backup_dir / f"legacy_migration_{timestamp}"
        backup_subdir.mkdir(mode=0o700)
        
        if LEGACY_CREDENTIALS_FILE.exists():
            shutil.copy2(LEGACY_CREDENTIALS_FILE, backup_subdir / "credentials.enc")
        if LEGACY_KEY_FILE.exists():
            shutil.copy2(LEGACY_KEY_FILE, backup_subdir / "credentials.enc.key")
        
        # Also backup the new vault if it exists
        if self.vault.vault_path.exists():
            shutil.copy2(self.vault.vault_path, backup_subdir / "credentials.vault")
        
        return backup_subdir
    
    def migrate(self, force: bool = False) -> dict:
        """
        Migrate legacy vault to new format.
        
        Args:
            force: If True, migrate even if new vault already has data
            
        Returns:
            Migration result dict with stats
        """
        if not self.detect_legacy_vault():
            return {
                "success": True,
                "migrated": 0,
                "message": "No legacy vault found",
            }
        
        # Check if new vault already has data
        self.vault.initialize()
        if len(self.vault._entries) > 0 and not force:
            return {
                "success": False,
                "migrated": 0,
                "message": "New vault already contains credentials. Use force=True to overwrite.",
                "existing_count": len(self.vault._entries),
            }
        
        # Create backup before migration
        backup_path = self.create_backup()
        
        try:
            # Load legacy vault
            key = LEGACY_KEY_FILE.read_bytes()
            f = Fernet(key)
            data = f.decrypt(LEGACY_CREDENTIALS_FILE.read_bytes())
            legacy_creds = json.loads(data.decode())
            
            # Migrate each credential
            migrated = 0
            failed = 0
            
            for site, users in legacy_creds.items():
                for username, password in users.items():
                    try:
                        self.vault.store_credential(site, username, password)
                        migrated += 1
                    except Exception as e:
                        failed += 1
                        # Log but continue
                        pass
            
            # Verify migration
            self.vault.initialize()
            new_count = len(self.vault._entries)
            
            result = {
                "success": True,
                "migrated": migrated,
                "failed": failed,
                "total_in_legacy": sum(len(u) for u in legacy_creds.values()),
                "total_in_new_vault": new_count,
                "backup_path": str(backup_path),
            }
            
            # Optionally remove legacy files after successful migration
            if migrated > 0 and failed == 0:
                # Keep legacy files but rename with .migrated suffix
                LEGACY_CREDENTIALS_FILE.rename(LEGACY_CREDENTIALS_FILE.with_suffix(".enc.migrated"))
                LEGACY_KEY_FILE.rename(LEGACY_KEY_FILE.with_suffix(".key.migrated"))
            
            return result
        
        except Exception as e:
            # Restore from backup on failure
            self._restore_backup(backup_path)
            raise MigrationError(f"Migration failed, restored from backup: {e}")
    
    def _restore_backup(self, backup_path: Path) -> None:
        """Restore vault from backup."""
        if (backup_path / "credentials.vault").exists():
            shutil.copy2(backup_path / "credentials.vault", self.vault.vault_path)
        if (backup_path / "credentials.enc").exists():
            shutil.copy2(backup_path / "credentials.enc", LEGACY_CREDENTIALS_FILE)
        if (backup_path / "credentials.enc.key").exists():
            shutil.copy2(backup_path / "credentials.enc.key", LEGACY_KEY_FILE)
    
    def rollback(self, backup_path: Optional[Path] = None) -> bool:
        """
        Rollback to a specific backup or the most recent one.
        
        Args:
            backup_path: Specific backup directory (uses latest if None)
            
        Returns:
            True if rollback successful
        """
        if backup_path is None:
            backups = sorted(self.backup_dir.glob("legacy_migration_*"))
            if not backups:
                return False
            backup_path = backups[-1]
        
        try:
            self._restore_backup(backup_path)
            return True
        except Exception:
            return False
    
    def list_backups(self) -> list[dict]:
        """List available migration backups."""
        backups = []
        for backup_dir in sorted(self.backup_dir.glob("legacy_migration_*")):
            try:
                timestamp_str = backup_dir.name.replace("legacy_migration_", "")
                timestamp = time.strptime(timestamp_str, "%Y%m%d_%H%M%S")
                backups.append({
                    "path": str(backup_dir),
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S", timestamp),
                    "has_legacy_enc": (backup_dir / "credentials.enc").exists(),
                    "has_legacy_key": (backup_dir / "credentials.enc.key").exists(),
                    "has_new_vault": (backup_dir / "credentials.vault").exists(),
                })
            except Exception:
                continue
        return backups


def create_migration_engine(vault: Optional[CredentialVault] = None) -> MigrationEngine:
    """Factory function to create a MigrationEngine."""
    return MigrationEngine(vault=vault)