"""Tests for first-run persistent JWT secret provisioning."""

from __future__ import annotations

import os

import pytest

from elara.api import auth_routes


def test_jwt_secret_is_generated_once_and_persists_across_calls(tmp_path, monkeypatch):
    monkeypatch.delenv("ELARA_JWT_SECRET", raising=False)
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))

    first = auth_routes._get_jwt_secret()
    second = auth_routes._get_jwt_secret()

    assert len(first) >= 60
    assert second == first
    secret_file = tmp_path / "jwt_secret.key"
    assert secret_file.read_text(encoding="utf-8").strip() == first
    if os.name != "nt":
        assert secret_file.stat().st_mode & 0o777 == 0o600


def test_explicit_jwt_secret_takes_precedence_without_writing_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "explicit-test-secret")

    assert auth_routes._get_jwt_secret() == "explicit-test-secret"
    assert not (tmp_path / "jwt_secret.key").exists()


def test_empty_persisted_jwt_secret_fails_closed(tmp_path, monkeypatch):
    monkeypatch.delenv("ELARA_JWT_SECRET", raising=False)
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    (tmp_path / "jwt_secret.key").write_text("", encoding="utf-8")

    with pytest.raises(RuntimeError, match="secret is empty"):
        auth_routes._get_jwt_secret()


def test_auth_database_uses_stable_data_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    assert auth_routes._users_db_path() == tmp_path / "auth_users.db"
