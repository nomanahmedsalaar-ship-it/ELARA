"""Encrypted, strictly account-scoped backup and restore primitives.

Backups contain only data/users/<sha256(account-id)>; the account database,
central provider vault, global WhatsApp opt-in database and shared data are
intentionally excluded. A user-supplied passphrase protects the portable
archive so it can later be stored in that user's own Drive.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import shutil
import stat
import sys
import ctypes
import errno
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from elara.paths import get_data_dir

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_MAGIC = b"ELARABK1"
_SALT_BYTES = 16
_NONCE_BYTES = 12
_SCRYPT_N = 2**15
_SCRYPT_R = 8
_SCRYPT_P = 1
_MAX_FILES = 20_000
_MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
_MAX_MEMBER_BYTES = 128 * 1024 * 1024
_MAX_PROVIDER_CONFIG_BYTES = 65_536
_MAX_CHAT_BACKUP_BYTES = 128 * 1024 * 1024


def account_directory_key(account_id: str) -> str:
    account = str(account_id or "").strip().lower()
    if not account:
        raise ValueError("Authenticated account identity is required")
    return hashlib.sha256(account.encode("utf-8")).hexdigest()


class AccountBackupError(ValueError):
    """Raised when a backup is invalid, unsafe, or belongs to another account."""

def _publish_stage_no_replace(stage: Path, destination: Path) -> None:
    """Atomically publish a staged directory without replacing a destination."""
    if stage.parent != destination.parent:
        raise AccountBackupError("Restore staging and destination must share a parent")
    if sys.platform == "win32":
        os.rename(stage, destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    source_bytes = os.fsencode(stage)
    destination_bytes = os.fsencode(destination)
    if sys.platform.startswith("linux"):
        rename_fn = getattr(libc, "renameat2", None)
        if rename_fn is None:
            raise AccountBackupError("Atomic no-overwrite directory publication is unavailable")
        rename_fn.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename_fn.restype = ctypes.c_int
        result = rename_fn(-100, source_bytes, -100, destination_bytes, 1)
    elif sys.platform == "darwin":
        rename_fn = getattr(libc, "renamex_np", None)
        if rename_fn is None:
            raise AccountBackupError("Atomic no-overwrite directory publication is unavailable")
        rename_fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename_fn.restype = ctypes.c_int
        result = rename_fn(source_bytes, destination_bytes, 0x00000004)
    else:
        raise AccountBackupError("Atomic no-overwrite directory publication is unsupported on this platform")
    if result != 0:
        error = ctypes.get_errno()
        if error in (errno.EEXIST, errno.ENOTEMPTY):
            raise FileExistsError(error, os.strerror(error), str(destination))
        raise OSError(error, os.strerror(error), str(destination))

class AccountBackupManager:
    """Create and restore encrypted per-account backups without cross-user writes."""

    def __init__(self, data_dir: str | Path | None = None, *, provider_store=None) -> None:
        root = data_dir if data_dir is not None else get_data_dir()
        self.root = Path(root).expanduser().resolve()
        self.users_root = self.root / "users"
        if provider_store is None:
            from elara.providers.account_config import AccountProviderConfigStore
            provider_store = AccountProviderConfigStore(self.root)
        self.provider_store = provider_store

    def account_path(self, account_id: str) -> Path:
        return self.users_root / account_directory_key(account_id)

    def _check_users_root(self) -> None:
        # The account root is a security boundary. Never follow a replaceable
        # symlink at "users", including during restore staging.
        if self.users_root.is_symlink():
            raise AccountBackupError("Account data root cannot be a symlink")

    @staticmethod
    def _derive_key(passphrase: str, salt: bytes) -> bytes:
        if not isinstance(passphrase, str) or len(passphrase) < 12:
            raise AccountBackupError("Backup passphrase must be at least 12 characters")
        return hashlib.scrypt(
            passphrase.encode("utf-8"), salt=salt, n=_SCRYPT_N,
            r=_SCRYPT_R, p=_SCRYPT_P, dklen=32,
            maxmem=128 * 1024 * 1024,
        )

    def inventory(self, account_id: str) -> dict:
        """Return metadata-only inventory, including owner-scoped chat counts."""
        self._check_users_root()
        directory = self.account_path(account_id)
        if directory.is_symlink():
            raise AccountBackupError("Account data directory cannot be a symlink")

        chat_inventory = {"conversations": 0, "messages": 0, "chat_bytes": 0}
        chat_db = self.root / "conversations.db"
        if chat_db.is_symlink():
            raise AccountBackupError("Conversation database cannot be a symlink")
        if chat_db.is_file():
            try:
                from elara.chat.repository import ConversationStore
                chat_inventory = ConversationStore(chat_db).owner_inventory(account_id)
            except Exception as exc:
                raise AccountBackupError("Chat inventory could not be read safely") from exc

        if not directory.exists():
            return {
                "account_key": account_directory_key(account_id),
                "files": 0,
                "bytes": 0,
                "providers": [],
                **chat_inventory,
                "whatsapp_repair_required": False,
                "google_drive_reconnect_required": False,
            }
        provider_vault = directory / "providers.vault"
        if provider_vault.is_symlink():
            raise AccountBackupError("Provider vault cannot be a symlink")
        providers = (
            self.provider_store.list_providers(account_id)
            if provider_vault.is_file() else []
        )
        whatsapp_repair_required = (directory / "whatsapp").exists()
        files = 0
        total = 0
        for path in directory.rglob("*"):
            if path.is_symlink():
                raise AccountBackupError("Symlinks are not allowed in account data")
            if not path.is_file():
                continue
            relative = path.relative_to(directory).as_posix()
            if relative in {"providers.vault", "google_drive.vault"} or relative.startswith("whatsapp/"):
                continue
            files += 1
            total += path.stat().st_size
        return {
            "account_key": account_directory_key(account_id),
            "files": files,
            "bytes": total,
            "providers": providers,
            **chat_inventory,
            "whatsapp_repair_required": whatsapp_repair_required,
            "google_drive_reconnect_required": (directory / "google_drive.vault").exists(),
        }
    def create_backup(
        self,
        account_id: str,
        passphrase: str,
        *,
        _scope: str = "account",
    ) -> bytes:
        """Return an authenticated AES-GCM encrypted account or provider-only archive."""
        if _scope not in {"account", "provider-config-only"}:
            raise AccountBackupError("Unsupported backup scope")
        account_key = account_directory_key(account_id)
        self._check_users_root()
        source = self.account_path(account_id)
        if source.is_symlink():
            raise AccountBackupError("Account data directory cannot be a symlink")
        salt = os.urandom(_SALT_BYTES)
        nonce = os.urandom(_NONCE_BYTES)
        provider_vault = source / "providers.vault"
        if provider_vault.is_symlink():
            raise AccountBackupError("Provider vault cannot be a symlink")
        provider_configs: dict = {}
        if provider_vault.is_file():
            try:
                provider_configs = self.provider_store.export_backup_config(account_id)
            except Exception as exc:
                raise AccountBackupError(
                    "Provider credential export failed; no partial backup was created"
                ) from exc
        whatsapp_dir = source / "whatsapp"
        whatsapp_repair_required = _scope == "account" and whatsapp_dir.exists()
        chat_data = {"version": 1, "conversations": []}
        if _scope == "account":
            chat_db = self.root / "conversations.db"
            if chat_db.is_symlink():
                raise AccountBackupError("Conversation database cannot be a symlink")
            if chat_db.is_file():
                try:
                    from elara.chat.repository import ConversationStore
                    chat_data = ConversationStore(chat_db).export_owner_backup(account_id)
                except Exception as exc:
                    raise AccountBackupError("Conversation backup could not be exported") from exc
        chat_payload = json.dumps(
            chat_data, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        if len(chat_payload) > _MAX_CHAT_BACKUP_BYTES:
            raise AccountBackupError("Chat backup exceeds the size limit")
        chat_conversation_count = len(chat_data["conversations"])
        manifest = {
            "format": 3,
            "scope": _scope,
            "account_key": account_key,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "hash": "sha256",
            "provider_config": bool(provider_configs),
            "chat_conversations": chat_conversation_count,
            "whatsapp_repair_required": whatsapp_repair_required,
            "google_drive_reconnect_required": (
                _scope == "account" and (source / "google_drive.vault").exists()
            ),
        }
        provider_payload = json.dumps(
            provider_configs, sort_keys=True, separators=(",", ":")
        ).encode("utf-8") if provider_configs else b""
        if len(provider_payload) > _MAX_PROVIDER_CONFIG_BYTES:
            raise AccountBackupError("Provider backup configuration exceeds the size limit")
        buffer = io.BytesIO()
        count = 0
        total_source_bytes = 0
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
            if provider_configs:
                archive.writestr("provider-config.json", provider_payload)
            if _scope == "account":
                archive.writestr("chat-data.json", chat_payload)
            if _scope == "account" and source.exists():
                for path in sorted(source.rglob("*")):
                    if path.is_symlink():
                        raise AccountBackupError("Symlinks are not allowed in account data")
                    if not path.is_file():
                        continue
                    relative = path.relative_to(source).as_posix()
                    if relative in {"providers.vault", "google_drive.vault"} or relative.startswith("whatsapp/"):
                        continue
                    safe = PurePosixPath(relative)
                    if safe.is_absolute() or ".." in safe.parts:
                        raise AccountBackupError("Unsafe account data path")
                    count += 1
                    if count > _MAX_FILES:
                        raise AccountBackupError("Account data contains too many files")
                    file_size = path.stat().st_size
                    if file_size > _MAX_MEMBER_BYTES:
                        raise AccountBackupError("An account data file exceeds the backup size limit")
                    total_source_bytes += file_size
                    if total_source_bytes > _MAX_ARCHIVE_BYTES:
                        raise AccountBackupError("Expanded account data exceeds the backup size limit")
                    archive.write(path, "account/" + relative)
        plaintext = buffer.getvalue()
        if len(plaintext) > _MAX_ARCHIVE_BYTES:
            raise AccountBackupError("Account backup exceeds the size limit")
        key = self._derive_key(passphrase, salt)
        ciphertext = AESGCM(key).encrypt(nonce, plaintext, _MAGIC + account_key.encode())
        return _MAGIC + salt + nonce + ciphertext

    def create_provider_backup(self, owner_id: str, passphrase: str) -> bytes:
        """Create a portable archive containing only the owner's provider configs."""
        return self.create_backup(owner_id, passphrase, _scope="provider-config-only")

    def restore_provider_backup(
        self, owner_id: str, passphrase: str, payload: bytes
    ) -> dict:
        """Restore only provider configs; reject member-data archives."""
        return self.restore_backup(
            owner_id, passphrase, payload, _expected_scope="provider-config-only"
        )

    def restore_backup(
        self,
        account_id: str,
        passphrase: str,
        payload: bytes,
        *,
        _expected_scope: str = "account",
    ) -> dict:
        """Restore only into the matching account directory and expected archive scope."""
        if _expected_scope not in {"account", "provider-config-only"}:
            raise AccountBackupError("Unsupported restore scope")
        account_key = account_directory_key(account_id)
        if not isinstance(payload, (bytes, bytearray)) or len(payload) < len(_MAGIC) + 28:
            raise AccountBackupError("Backup file is incomplete")
        if not bytes(payload).startswith(_MAGIC):
            raise AccountBackupError("Unsupported backup format")
        offset = len(_MAGIC)
        salt = bytes(payload[offset:offset + _SALT_BYTES])
        nonce = bytes(payload[offset + _SALT_BYTES:offset + _SALT_BYTES + _NONCE_BYTES])
        ciphertext = bytes(payload[offset + _SALT_BYTES + _NONCE_BYTES:])
        try:
            plaintext = AESGCM(self._derive_key(passphrase, salt)).decrypt(
                nonce, ciphertext, _MAGIC + account_key.encode()
            )
        except Exception as exc:
            raise AccountBackupError("Backup authentication failed or passphrase/account is incorrect") from exc
        if len(plaintext) > _MAX_ARCHIVE_BYTES:
            raise AccountBackupError("Backup archive exceeds the size limit")

        self._check_users_root()
        destination = self.account_path(account_id)
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._check_users_root()
        if destination.is_symlink():
            raise AccountBackupError("Account data directory cannot be a symlink")
        if destination.exists():
            raise AccountBackupError("Account data already exists; restore will not overwrite it")
        stage = Path(tempfile.mkdtemp(prefix=".elara-restore-", dir=destination.parent))
        try:
            with zipfile.ZipFile(io.BytesIO(plaintext), "r") as archive:
                entries = archive.infolist()
                if len(entries) > _MAX_FILES + 2:
                    raise AccountBackupError("Backup contains too many entries")
                names = [item.filename for item in entries]
                if len(names) != len(set(names)):
                    raise AccountBackupError("Backup contains duplicate archive paths")
                manifest_info = next((item for item in entries if item.filename == "manifest.json"), None)
                if manifest_info is None or manifest_info.file_size > 16_384:
                    raise AccountBackupError("Backup manifest is missing or invalid")
                manifest = json.loads(archive.read(manifest_info))
                manifest_scope = (
                    manifest.get("scope", "account")
                    if isinstance(manifest, dict) else None
                )
                if (
                    not isinstance(manifest, dict)
                    or manifest.get("format") not in (1, 2, 3)
                    or manifest_scope != _expected_scope
                    or manifest.get("hash") != "sha256"
                    or not isinstance(manifest.get("created_at"), str)
                    or not hmac.compare_digest(str(manifest.get("account_key", "")), account_key)
                ):
                    raise AccountBackupError("Backup belongs to a different account")
                provider_member = next(
                    (item for item in entries if item.filename == "provider-config.json"),
                    None,
                )
                has_provider_config = bool(manifest.get("provider_config", False))
                if has_provider_config != (provider_member is not None):
                    raise AccountBackupError("Provider backup manifest is inconsistent")
                provider_configs: dict = {}
                if provider_member is not None:
                    if provider_member.file_size > 65_536:
                        raise AccountBackupError("Provider backup configuration is too large")
                    try:
                        provider_configs = json.loads(archive.read(provider_member))
                    except Exception as exc:
                        raise AccountBackupError("Provider backup configuration is invalid") from exc
                    if not isinstance(provider_configs, dict):
                        raise AccountBackupError("Provider backup configuration is invalid")
                chat_member = next(
                    (item for item in entries if item.filename == "chat-data.json"),
                    None,
                )
                chat_data = {"version": 1, "conversations": []}
                if manifest.get("format") == 3 and _expected_scope == "account":
                    if chat_member is None or chat_member.file_size > _MAX_CHAT_BACKUP_BYTES:
                        raise AccountBackupError("Chat backup data is missing or too large")
                    try:
                        chat_data = json.loads(archive.read(chat_member))
                    except Exception as exc:
                        raise AccountBackupError("Chat backup data is invalid") from exc
                    if (
                        not isinstance(chat_data, dict)
                        or chat_data.get("version") != 1
                        or not isinstance(chat_data.get("conversations"), list)
                        or not isinstance(manifest.get("chat_conversations"), int)
                        or isinstance(manifest.get("chat_conversations"), bool)
                        or len(chat_data["conversations"]) != manifest.get("chat_conversations")
                    ):
                        raise AccountBackupError("Chat backup manifest is inconsistent")
                elif chat_member is not None or manifest.get("chat_conversations", 0) not in (0, None):
                    raise AccountBackupError("Unexpected chat data in this backup")
                extracted = 0
                total = 0
                for item in entries:
                    if item.filename in ("manifest.json", "provider-config.json", "chat-data.json"):
                        continue
                    if _expected_scope == "provider-config-only":
                        raise AccountBackupError(
                            "Central provider backup must not contain account data files"
                        )
                    # Reject Windows separators and drive syntax as well as
                    # POSIX traversal so archives remain safe cross-platform.
                    if "\\" in item.filename or "\x00" in item.filename or ":" in item.filename:
                        raise AccountBackupError("Backup contains an unsafe path")
                    name = PurePosixPath(item.filename)
                    if (
                        name.is_absolute() or ".." in name.parts or "." in name.parts
                        or not name.parts or name.parts[0] != "account"
                        or item.is_dir()
                    ):
                        raise AccountBackupError("Backup contains an unsafe path")
                    if (item.external_attr >> 16) & 0o170000 == stat.S_IFLNK:
                        raise AccountBackupError("Backup symlinks are not allowed")
                    if item.file_size > _MAX_MEMBER_BYTES:
                        raise AccountBackupError("Backup member exceeds the size limit")
                    total += item.file_size
                    if total > _MAX_ARCHIVE_BYTES:
                        raise AccountBackupError("Expanded backup exceeds the size limit")
                    relative = Path(*name.parts[1:])
                    if not relative.parts:
                        continue
                    relative_name = relative.as_posix()
                    if relative_name in {"providers.vault", "google_drive.vault"} or relative_name.startswith("whatsapp/"):
                        raise AccountBackupError(
                            "Legacy backup contains machine-bound provider, Google Drive OAuth, or WhatsApp state; create a fresh portable backup"
                        )
                    target = stage.joinpath(*relative.parts)
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    with archive.open(item, "r") as src, target.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    try:
                        target.chmod(0o600)
                    except OSError:
                        pass
                    extracted += 1
            if provider_configs:
                try:
                    self.provider_store.import_backup_config(
                        account_id, provider_configs, _target_dir=stage
                    )
                except Exception as exc:
                    raise AccountBackupError(
                        "Provider credentials could not be safely restored"
                    ) from exc
            try:
                stage.chmod(0o700)
            except OSError:
                pass
            if destination.is_symlink():
                raise AccountBackupError("Account data directory cannot be a symlink")
            try:
                _publish_stage_no_replace(stage, destination)
            except FileExistsError as exc:
                raise AccountBackupError(
                    "Account data already exists; restore will not overwrite it"
                ) from exc
            chat_restore_result = {"conversations": 0, "messages": 0}
            if chat_data.get("conversations"):
                try:
                    from elara.chat.repository import ConversationStore
                    chat_db = self.root / "conversations.db"
                    if chat_db.is_symlink():
                        raise ValueError("Conversation database cannot be a symlink")
                    chat_restore_result = ConversationStore(chat_db).restore_owner_backup(
                        account_id, chat_data
                    )
                except Exception as exc:
                    shutil.rmtree(destination, ignore_errors=True)
                    raise AccountBackupError(
                        "Chat conversations could not be safely restored"
                    ) from exc
            return {
                "restored": True,
                "files": extracted,
                "conversations_restored": chat_restore_result["conversations"],
                "messages_restored": chat_restore_result["messages"],
                "account_key": account_key,
                "providers_restored": sorted(provider_configs),
                "whatsapp_repair_required": bool(manifest.get("whatsapp_repair_required", False)),
                "google_drive_reconnect_required": bool(
                    manifest.get("google_drive_reconnect_required", False)
                ),
            }
        except AccountBackupError:
            raise
        except Exception as exc:
            raise AccountBackupError("Backup archive is invalid") from exc
        finally:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
