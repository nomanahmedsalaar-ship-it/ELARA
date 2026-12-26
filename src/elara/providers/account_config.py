"""Encrypted, account-scoped AI provider configuration storage.

Provider credentials are stored in a separate CredentialVault for each
authenticated account. Account identifiers are hashed before filesystem use.
"""
from __future__ import annotations

import hashlib
from dataclasses import replace
import json
import os
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

from elara.paths import get_data_dir
from elara.security.keyring import create_keyring_manager
from elara.security.vault import CredentialVault

SUPPORTED_PROVIDERS = frozenset({"gemini", "freellm", "magnitude", "ollama"})
_VAULT_SITE = "elara://provider-config"


class AccountProviderConfigStore:
    """Persist provider settings without sharing one account's secrets with another."""

    def __init__(
        self,
        data_dir: str | Path | None = None,
        *,
        vault_factory=None,
    ) -> None:
        root = Path(data_dir).expanduser() if data_dir is not None else get_data_dir()
        self._root = root / "users"
        self._vault_factory = vault_factory or self._create_vault
        self._vaults: dict[str, CredentialVault] = {}
        self._lock = threading.RLock()

    @staticmethod
    def _account_key(owner_id: str) -> str:
        owner = str(owner_id or "").strip().lower()
        if not owner:
            raise ValueError("Authenticated account ID is required")
        return hashlib.sha256(owner.encode("utf-8")).hexdigest()

    @staticmethod
    def _validate(provider: str, config: dict[str, Any]) -> dict[str, Any]:
        name = str(provider or "").strip().lower()
        if name not in SUPPORTED_PROVIDERS:
            raise ValueError("Unsupported AI provider")
        if not isinstance(config, dict):
            raise ValueError("Provider configuration must be an object")

        clean = {str(k): v for k, v in config.items()}
        if name == "gemini" and not str(clean.get("api_key", "")).strip():
            raise ValueError("Gemini API key is required")
        if name == "freellm":
            if not str(clean.get("base_url", "")).strip() or not str(clean.get("model", "")).strip():
                raise ValueError("FreeLLM base_url and model are required")
        if name == "magnitude" and not str(clean.get("url", "")).strip():
            raise ValueError("Magnitude URL is required")
        if name == "ollama" and not str(clean.get("url", "http://127.0.0.1:11434")).strip():
            raise ValueError("Ollama URL is required")
        return clean

    def _create_vault(self, path: Path) -> CredentialVault:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            path.parent.chmod(0o700)
        except OSError:
            pass
        return CredentialVault(
            vault_path=path,
            keyring_manager=create_keyring_manager(),
        )

    def _vault_for(self, owner_id: str) -> CredentialVault:
        account_key = self._account_key(owner_id)
        if self._root.is_symlink():
            raise ValueError("Provider data root cannot be a symlink")
        account_dir = self._root / account_key
        if account_dir.is_symlink():
            raise ValueError("Provider account directory cannot be a symlink")
        with self._lock:
            vault = self._vaults.get(account_key)
            if vault is None:
                path = account_dir / "providers.vault"
                vault = self._vault_factory(path)
                self._vaults[account_key] = vault
            return vault

    def invalidate_owner_cache(self, owner_id: str) -> None:
        """Drop a cached vault handle after an out-of-band atomic restore."""
        account_key = self._account_key(owner_id)
        with self._lock:
            self._vaults.pop(account_key, None)

    def set_provider(self, owner_id: str, provider: str, config: dict[str, Any]) -> None:
        name = str(provider or "").strip().lower()
        clean = self._validate(name, config)
        encoded = json.dumps(clean, separators=(",", ":"), sort_keys=True)
        self._vault_for(owner_id).store_credential(
            site=_VAULT_SITE,
            username=name,
            password=encoded,
            metadata={"provider": name},
        )

    def get_provider(self, owner_id: str, provider: str) -> dict[str, Any] | None:
        name = str(provider or "").strip().lower()
        if name not in SUPPORTED_PROVIDERS:
            raise ValueError("Unsupported AI provider")
        encoded = self._vault_for(owner_id).retrieve_credential(_VAULT_SITE, name)
        if encoded is None:
            return None
        try:
            decoded = json.loads(encoded)
        except (TypeError, ValueError) as exc:
            raise ValueError("Stored provider configuration is invalid") from exc
        return self._validate(name, decoded)

    def delete_provider(self, owner_id: str, provider: str) -> bool:
        name = str(provider or "").strip().lower()
        if name not in SUPPORTED_PROVIDERS:
            raise ValueError("Unsupported AI provider")
        return self._vault_for(owner_id).delete_credential(_VAULT_SITE, name)

    def export_backup_config(self, owner_id: str) -> dict[str, dict[str, Any]]:
        """Decrypt and validate every provider config for this owner for an encrypted backup.

        Callers must place the returned plaintext only inside a passphrase-
        encrypted archive. No master key or raw vault ciphertext is exported.
        """
        exported: dict[str, dict[str, Any]] = {}
        for provider in self.list_providers(owner_id):
            config = self.get_provider(owner_id, provider)
            if config is None:
                raise ValueError(
                    f"Provider backup aborted: configured {provider} credentials are unreadable"
                )
            exported[provider] = self._validate(provider, config)
        return exported

    def import_backup_config(
        self,
        owner_id: str,
        configs: dict[str, dict[str, Any]],
        *,
        _target_dir: str | Path | None = None,
    ) -> list[str]:
        """Atomically import validated provider configs into a fresh local vault.

        Existing provider vaults are never overwritten. The temporary vault is
        encrypted with this installation's keyring before no-overwrite publish.
        """
        account_key = self._account_key(owner_id)
        if not isinstance(configs, dict) or len(configs) > len(SUPPORTED_PROVIDERS):
            raise ValueError("Provider backup configuration is invalid")
        validated: dict[str, dict[str, Any]] = {}
        for provider, config in configs.items():
            name = str(provider or "").strip().lower()
            if name in validated:
                raise ValueError("Duplicate provider in backup configuration")
            validated[name] = self._validate(name, config)

        if self._root.is_symlink():
            raise ValueError("Provider data root cannot be a symlink")
        if not validated:
            return []
        account_dir = Path(_target_dir) if _target_dir is not None else self._root / account_key
        if account_dir.is_symlink():
            raise ValueError("Provider account directory cannot be a symlink")
        if _target_dir is not None:
            try:
                account_dir.resolve().relative_to(self._root.resolve())
            except ValueError as exc:
                raise ValueError("Provider import staging directory must be inside the data root") from exc
            if not account_dir.name.startswith(".elara-restore-"):
                raise ValueError("Provider import staging directory is invalid")
        account_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            account_dir.chmod(0o700)
        except OSError:
            pass
        destination = account_dir / "providers.vault"
        if destination.exists() or destination.is_symlink():
            raise ValueError("Provider vault already exists; import will not overwrite it")

        stage = Path(tempfile.mkdtemp(prefix=".elara-provider-import-", dir=account_dir))
        try:
            staged_vault_path = stage / "providers.vault"
            staged_vault = self._vault_factory(staged_vault_path)
            for provider, config in validated.items():
                staged_vault.store_credential(
                    site=_VAULT_SITE,
                    username=provider,
                    password=json.dumps(config, separators=(",", ":"), sort_keys=True),
                    metadata={"provider": provider},
                )
            # Construct the replacement handle before publication so a
            # factory failure cannot leave a published but untracked vault.
            published_vault = self._vault_factory(destination)
            # Hard-link publication is atomic and fails if a destination
            # appeared concurrently; it never replaces another vault.
            os.link(staged_vault_path, destination)
            if _target_dir is None:
                self._vaults[account_key] = published_vault
            return sorted(validated)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def build_account_settings(
        self,
        owner_id: str,
        base_settings=None,
        *,
        default_provider: str | None = None,
    ):
        """Build clean, account-specific settings with no inherited provider secrets.

        Global environment provider credentials are intentionally cleared first;
        only values retrieved from this account's encrypted vault are applied.
        WhatsApp is disabled in this core settings object until an account worker
        and its per-account channel settings are provisioned separately.
        """
        from elara.config import ElaraSettings

        base = base_settings or ElaraSettings.from_environment()
        account_key = self._account_key(owner_id)
        account_dir = self._root / account_key
        account_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            account_dir.chmod(0o700)
        except OSError:
            pass

        configured = self.list_providers(owner_id)
        # Ollama is installed and provisioned by the ELARA installer, not by
        # asking every household member to save a provider credential.
        if base.default_model and "ollama" not in configured:
            configured.append("ollama")
        if not configured:
            raise ValueError("ELARA local brain is not installed; rerun the installer.")
        selected = str(
            default_provider or base.primary_provider or base.default_provider or "ollama"
        ).strip().lower()
        if not selected:
            raise ValueError(
                "No primary AI provider is selected. The household Admin must choose one."
            )
        if selected == "ollama" and not base.default_model:
            raise ValueError("ELARA local brain model is missing; rerun the installer.")
        if selected not in configured:
            raise ValueError(
                f"Selected primary AI provider is not configured: {selected}"
            )

        fallback = str(base.fallback_provider or "").strip().lower()
        if fallback and fallback not in configured:
            raise ValueError(
                f"Selected fallback AI provider is not configured: {fallback}"
            )
        if fallback == selected:
            raise ValueError("Primary and fallback AI providers must be different.")

        values: dict[str, Any] = {
            "primary_provider": selected,
            "fallback_provider": fallback,
            "default_provider": selected,
            "gemini_api_key": "",
            "freellm_base_url": "",
            "freellm_model": "",
            "freellm_api_key": "",
            "magnitude_url": "",
            "ollama_url": "http://127.0.0.1:11434",
            "default_model": base.default_model if selected == "ollama" else "",
            "gemini_model": base.gemini_model,
            "memory_path": str(account_dir / "memories.json"),
        }

        for provider in configured:
            config = self.get_provider(owner_id, provider) or {}
            if provider == "gemini":
                values["gemini_api_key"] = config.get("api_key", "")
                if config.get("model"):
                    values["gemini_model"] = config["model"]
            elif provider == "freellm":
                values["freellm_base_url"] = config.get("base_url", "")
                values["freellm_model"] = config.get("model", "")
                values["freellm_api_key"] = config.get("api_key", "")
            elif provider == "magnitude":
                values["magnitude_url"] = config.get("url", "")
            elif provider == "ollama":
                values["ollama_url"] = config.get("url", values["ollama_url"])
                if selected == "ollama":
                    values["default_model"] = config.get("model", values["default_model"])

        whatsapp = replace(
            base.whatsapp,
            enabled=False,
            session_db=account_dir / "whatsapp" / "session.db",
            media_dir=account_dir / "whatsapp" / "media",
            verify_token="",
            access_token="",
            allowed_jids=[],
        )
        return replace(base, whatsapp=whatsapp, **values)

    def create_account_core(
        self,
        owner_id: str,
        base_settings=None,
        *,
        default_provider: str | None = None,
        core_factory=None,
        event_bus=None,
    ):
        """Construct a distinct ELARA Core and provider router for one account."""
        from elara.core import ElaraCore
        from elara.providers import create_provider_router

        settings = self.build_account_settings(
            owner_id,
            base_settings,
            default_provider=default_provider,
        )
        router = create_provider_router(settings)
        factory = core_factory or ElaraCore
        return factory(
            settings=settings,
            provider_router=router,
            memory_path=settings.memory_path,
            **({"event_bus": event_bus} if event_bus is not None else {}),
        )

    def list_providers(self, owner_id: str) -> list[str]:
        return sorted(
            item["username"]
            for item in self._vault_for(owner_id).list_credentials()
            if item["site"] == _VAULT_SITE and item["username"] in SUPPORTED_PROVIDERS
        )


# A reserved, server-owned identity for the one provider configuration shared
# by all family members in Central Server Mode. It is never derived from JWT
# claims and must only be mutated through admin-authorized API routes.
CENTRAL_PROVIDER_OWNER = "__elara_central_provider__"


class CentralProviderConfigStore:
    """Encrypted admin-managed provider configuration shared by all users.

    Each user's Core is still constructed separately (including memory path),
    but provider credentials/configuration come from this single vault.
    """

    def __init__(self, store: AccountProviderConfigStore | None = None, **store_kwargs):
        self._store = store or AccountProviderConfigStore(**store_kwargs)

    def set_provider(self, provider: str, config: dict[str, Any]) -> None:
        self._store.set_provider(CENTRAL_PROVIDER_OWNER, provider, config)

    def get_provider(self, provider: str) -> dict[str, Any] | None:
        return self._store.get_provider(CENTRAL_PROVIDER_OWNER, provider)

    def delete_provider(self, provider: str) -> bool:
        return self._store.delete_provider(CENTRAL_PROVIDER_OWNER, provider)

    def list_providers(self) -> list[str]:
        return self._store.list_providers(CENTRAL_PROVIDER_OWNER)

    def build_user_settings(
        self,
        user_id: str,
        base_settings=None,
        *,
        default_provider: str | None = None,
    ):
        """Load shared provider credentials but allocate a private user workspace."""
        import hashlib
        from dataclasses import replace

        if not str(user_id or "").strip():
            raise ValueError("Authenticated user ID is required")
        shared = self._store.build_account_settings(
            CENTRAL_PROVIDER_OWNER,
            base_settings,
            default_provider=default_provider,
        )
        user_key = hashlib.sha256(str(user_id).strip().lower().encode("utf-8")).hexdigest()
        data_dir = get_data_dir()
        user_dir = data_dir / "users" / user_key
        user_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            user_dir.chmod(0o700)
        except OSError:
            pass
        return replace(shared, memory_path=str(user_dir / "data" / "memories.json"))

    def create_user_core(
        self,
        user_id: str,
        base_settings=None,
        *,
        default_provider: str | None = None,
        core_factory=None,
        event_bus=None,
    ):
        """Create a distinct Core per user using the centrally managed provider."""
        from elara.core import ElaraCore
        from elara.providers import create_provider_router

        settings = self.build_user_settings(
            user_id,
            base_settings,
            default_provider=default_provider,
        )
        factory = core_factory or ElaraCore
        return factory(
            settings=settings,
            provider_router=create_provider_router(settings),
            memory_path=settings.memory_path,
            **({"event_bus": event_bus} if event_bus is not None else {}),
        )
