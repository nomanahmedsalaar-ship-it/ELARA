"""Safe one-time migration helpers for legacy ELARA data files."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path


class DataMigrationError(RuntimeError):
    """Raised when legacy data cannot be migrated without risking data loss."""


def _has_link_component(path: Path) -> bool:
    """Return True if any existing component is a symlink or Windows junction."""
    current = Path(path.anchor)
    is_junction = getattr(Path, "is_junction", lambda self: False)
    for part in path.parts[1:]:
        current = current / part
        if current.is_symlink() or is_junction(current):
            return True
    return False


def migrate_legacy_sqlite_database(
    legacy_path: str | Path,
    destination_path: str | Path,
) -> bool:
    """Copy a legacy SQLite database if and only if the destination is absent.

    SQLite's backup API captures committed data consistently, including data
    still present in a WAL file. The legacy source is never modified or removed.
    A temporary database is created beside the destination and published with
    an atomic hard-link operation, which cannot overwrite a concurrently-created
    destination. Returns True only when this call published the migrated DB.
    """
    source_path = Path(legacy_path).expanduser()
    destination = Path(destination_path).expanduser()

    # Do not silently follow a legacy-source symlink: migration must copy the
    # explicitly selected file, not an arbitrary target outside the legacy root.
    if _has_link_component(source_path):
        raise DataMigrationError("Legacy database source path must not contain symlinks or junctions")
    if not source_path.is_file():
        return False

    # Refuse a symlinked destination directory before and after mkdir. This
    # prevents an existing redirected parent from receiving migrated data.
    if _has_link_component(destination.parent):
        raise DataMigrationError("Migration destination parent path must not contain symlinks or junctions")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if _has_link_component(destination.parent):
        raise DataMigrationError("Migration destination parent path must not contain symlinks or junctions")

    if _has_link_component(destination):
        raise DataMigrationError("Migration destination path must not contain symlinks or junctions")
    if destination.exists():
        return False
    if source_path.resolve() == destination.resolve():
        return False

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.migration-",
        suffix=".tmp",
        dir=destination.parent,
    )
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        source_uri = source_path.resolve().as_uri() + "?mode=ro"
        source = sqlite3.connect(source_uri, uri=True, timeout=10)
        target = sqlite3.connect(str(temporary), timeout=10)
        try:
            source.backup(target)
            target.commit()
        finally:
            target.close()
            source.close()

        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass

        try:
            os.link(temporary, destination)
        except FileExistsError:
            return False
        except OSError as exc:
            raise DataMigrationError(
                "Could not safely publish migrated database; "
                "legacy data was left untouched"
            ) from exc
        return True
    except DataMigrationError:
        raise
    except Exception as exc:
        raise DataMigrationError(
            f"Could not migrate legacy database {source_path}; "
            "legacy data was left untouched"
        ) from exc
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass



def migrate_legacy_database_candidates(
    destination_path: str | Path,
    legacy_paths: tuple[str | Path, ...] | list[str | Path],
) -> Path:
    """Import the first existing legacy SQLite file into an absent destination."""
    destination = Path(destination_path).expanduser()
    # Keep the caller's original path so migrate_legacy_sqlite_database can
    # reject a symlink instead of silently resolving it to its target.
    for candidate in dict.fromkeys(Path(path).expanduser() for path in legacy_paths):
        if candidate.resolve() == destination.resolve():
            continue
        if not candidate.is_file():
            continue
        if migrate_legacy_sqlite_database(candidate, destination):
            break
        if destination.exists():
            break
    return destination
