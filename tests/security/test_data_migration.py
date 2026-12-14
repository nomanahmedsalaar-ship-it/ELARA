from __future__ import annotations

import sqlite3

import pytest

from elara.data_migration import DataMigrationError, migrate_legacy_sqlite_database


def _make_database(path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        connection.execute("INSERT INTO sample VALUES (?)", (value,))


def test_migration_copies_committed_rows_and_preserves_legacy_source(tmp_path):
    legacy = tmp_path / "old" / "data" / "auth_users.db"
    destination = tmp_path / "new" / "auth_users.db"
    _make_database(legacy, "existing-account")

    assert migrate_legacy_sqlite_database(legacy, destination) is True
    assert legacy.exists()
    with sqlite3.connect(destination) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == (
            "existing-account",
        )


def test_existing_destination_is_never_overwritten(tmp_path):
    legacy = tmp_path / "legacy.db"
    destination = tmp_path / "current.db"
    _make_database(legacy, "legacy")
    _make_database(destination, "current")

    assert migrate_legacy_sqlite_database(legacy, destination) is False
    with sqlite3.connect(destination) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == ("current",)
    assert legacy.exists()


def test_missing_legacy_database_is_a_noop(tmp_path):
    destination = tmp_path / "data" / "auth_users.db"
    assert migrate_legacy_sqlite_database(tmp_path / "missing.db", destination) is False
    assert not destination.exists()


def test_corrupt_legacy_database_fails_without_deleting_source(tmp_path):
    legacy = tmp_path / "legacy.db"
    legacy.write_bytes(b"not a sqlite database")
    destination = tmp_path / "new.db"

    with pytest.raises(DataMigrationError):
        migrate_legacy_sqlite_database(legacy, destination)
    assert legacy.exists()
    assert not destination.exists()


def test_auth_database_path_imports_legacy_working_directory_database(tmp_path, monkeypatch):
    from elara.api import auth_routes

    legacy = tmp_path / "data" / "auth_users.db"
    _make_database(legacy, "old-data")
    destination_dir = tmp_path / "canonical"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ELARA_DATA_DIR", str(destination_dir))

    destination = auth_routes._users_db_path()

    assert destination == destination_dir / "auth_users.db"
    with sqlite3.connect(destination) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == ("old-data",)
    assert legacy.exists()


def test_default_task_store_imports_legacy_tasks_database(tmp_path, monkeypatch):
    from elara.tasks.repository import TaskStore

    legacy = tmp_path / "data" / "tasks.db"
    _make_database(legacy, "legacy-task-db")
    destination_dir = tmp_path / "canonical"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ELARA_DATA_DIR", str(destination_dir))

    store = TaskStore()

    assert store.db_path == destination_dir / "tasks.db"
    with sqlite3.connect(store.db_path) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == (
            "legacy-task-db",
        )
    assert legacy.exists()


def test_default_session_store_imports_legacy_sessions_database(tmp_path, monkeypatch):
    from elara.sessions.store import SessionStore

    legacy = tmp_path / "data" / "sessions.db"
    _make_database(legacy, "legacy-session-db")
    destination_dir = tmp_path / "canonical"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ELARA_DATA_DIR", str(destination_dir))

    store = SessionStore()

    assert store.db_path == destination_dir / "sessions.db"
    with sqlite3.connect(store.db_path) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == (
            "legacy-session-db",
        )
    assert legacy.exists()



def test_symlinked_legacy_source_is_rejected_without_touching_target(tmp_path):
    target = tmp_path / "real.db"
    legacy_link = tmp_path / "legacy.db"
    destination = tmp_path / "new.db"
    _make_database(target, "keep-me")
    try:
        legacy_link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is unavailable: {exc}")

    with pytest.raises(DataMigrationError, match="source must not be a symlink"):
        migrate_legacy_sqlite_database(legacy_link, destination)

    assert target.exists()
    assert not destination.exists()


def test_symlinked_destination_parent_is_rejected(tmp_path):
    legacy = tmp_path / "legacy.db"
    real_parent = tmp_path / "real-destination"
    redirected_parent = tmp_path / "redirected-destination"
    _make_database(legacy, "legacy")
    real_parent.mkdir()
    try:
        redirected_parent.symlink_to(real_parent, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlink creation is unavailable: {exc}")

    with pytest.raises(DataMigrationError, match="destination parent must not be a symlink"):
        migrate_legacy_sqlite_database(legacy, redirected_parent / "new.db")

    assert legacy.exists()
    assert not (real_parent / "new.db").exists()



def test_symlinked_ancestor_of_legacy_source_is_rejected(tmp_path):
    real_parent = tmp_path / "real-source"
    linked_parent = tmp_path / "linked-source"
    legacy = real_parent / "legacy.db"
    destination = tmp_path / "destination.db"
    _make_database(legacy, "source")
    try:
        linked_parent.symlink_to(real_parent, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlink creation is unavailable: {exc}")

    with pytest.raises(DataMigrationError, match="source path must not contain"):
        migrate_legacy_sqlite_database(linked_parent / "legacy.db", destination)

    assert legacy.exists()
    assert not destination.exists()


def test_symlinked_ancestor_of_destination_parent_is_rejected(tmp_path):
    legacy = tmp_path / "legacy.db"
    real_parent = tmp_path / "real-parent"
    linked_parent = tmp_path / "linked-parent"
    _make_database(legacy, "source")
    real_parent.mkdir()
    try:
        linked_parent.symlink_to(real_parent, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlink creation is unavailable: {exc}")

    with pytest.raises(DataMigrationError, match="destination parent path must not contain"):
        migrate_legacy_sqlite_database(legacy, linked_parent / "nested" / "new.db")

    assert legacy.exists()
    assert not (real_parent / "nested" / "new.db").exists()
