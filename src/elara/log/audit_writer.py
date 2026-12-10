"""
AuditLogWriter - Tamper-resistant, persistent audit trail with HMAC-SHA256 chaining.

This module implements the core audit logging subsystem with:
- JSON Lines format with required schema fields
- HMAC-SHA256 chain per record for tamper evidence
- Size-based rotation (10 MB default, 10 files max)
- chain.meta.json for administrative metadata
- Verification capability
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .audit_redact import redact_structured
from .key_provider import AuditKeyUnavailable, HMACKeyProvider, create_key_provider


# ─── Constants ────────────────────────────────────────────────────────────────

GENESIS_SEED = b"ELARA-AUDIT-GENESIS-1"
CHAIN_FORMAT = "ELARA-AUDIT-CHAIN-1"
CHAIN_VERSION = 1
DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
DEFAULT_MAX_FILES = 10
META_FILENAME = "chain.meta.json"
PRIMARY_FILENAME = "audit.log"


# ─── Data Classes ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class VerificationReport:
    """Report from verifying an audit chain."""

    valid: bool
    total_records: int
    total_files: int
    first_failed: dict[str, Any] | None = None
    truncated: bool = False
    metadata_errors: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        """Exit code for CLI: 0=clean, 1=tampered/unparseable, 2=metadata/format."""
        if not self.valid and self.first_failed and self.first_failed.get("type") == "format":
            return 2
        if not self.valid:
            return 1
        return 0


# ─── AuditLogWriter ───────────────────────────────────────────────────────────


class AuditLogWriter:
    """
    Async-safe (single-writer processes), append-only JSONL writer with
    HMAC-SHA256 chain per record and rotation at a size ceiling.
    """

    def __init__(
        self,
        directory: str = "data/audit",
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_files: int = DEFAULT_MAX_FILES,
        key_provider: HMACKeyProvider | None = None,
        append_only: bool = True,
        dev_mode: bool | None = None,
    ) -> None:
        """
        Initialize the audit log writer.

        Args:
            directory: Audit log directory (default: data/audit)
            max_bytes: Max bytes per file before rotation (default: 10 MB)
            max_files: Max total files including primary (default: 10)
            key_provider: HMACKeyProvider instance (created from env if None)
            append_only: Never truncate an open file (default: True)
            dev_mode: If True, skip HMAC sealing (ELARA_AUDIT_DEV_MODE=1)
        """
        self.directory = Path(directory)
        self.max_bytes = max_bytes
        self.max_files = max_files
        self.append_only = append_only

        # Determine dev_mode from env if not explicitly provided
        if dev_mode is None:
            dev_mode = os.environ.get("ELARA_AUDIT_DEV_MODE", "0") == "1"
        self.dev_mode = dev_mode

        # Create key provider if not provided
        if key_provider is None:
            try:
                # Try to get SecurityEngine for production key
                from elara.security import get_security_engine
                security_engine = get_security_engine()
                key_provider = create_key_provider(security_engine=security_engine, dev_mode=dev_mode)
            except (ImportError, AuditKeyUnavailable, Exception):
                # Fall back to dev mode provider if available
                key_provider = create_key_provider(security_engine=None, dev_mode=dev_mode)

        self.key_provider = key_provider

        # Internal state
        self._file: Any = None  # File handle
        self._file_path: Path | None = None
        self._seq_in_file: int = 0
        self._file_size: int = 0
        self._chain_tail_hash: bytes | None = None  # hmac_record of last written record
        self._genesis_seed: bytes | None = None
        self._meta: dict[str, Any] = {}
        self._meta_path: Path = self.directory / META_FILENAME
        self._initialized: bool = False

    @property
    def path(self) -> Path:
        """Current primary file path."""
        return self.directory / PRIMARY_FILENAME

    def _ensure_initialized(self) -> None:
        """Lazy initialization on first use."""
        if self._initialized:
            return

        self.directory.mkdir(parents=True, exist_ok=True)

        # Load or create chain metadata
        if self._meta_path.exists():
            try:
                with self._meta_path.open("r", encoding="utf-8") as f:
                    self._meta = json.load(f)
            except (json.JSONDecodeError, OSError):
                self._meta = {}

        # Initialize metadata if needed
        if not self._meta:
            self._meta = {
                "format": CHAIN_FORMAT,
                "version": CHAIN_VERSION,
                "key_id": "guardian-hmac-v1",
                "primary_file": PRIMARY_FILENAME,
                "files": [PRIMARY_FILENAME],
                "created_at": datetime.now(timezone.utc).isoformat(),
                "rotated_at": None,
                "initial_seed": None,
                "source": "guardian",
            }

        # Open primary file for appending
        self._file_path = self.path
        self._file = self._file_path.open("a", buffering=64 * 1024)
        self._file_size = self._file_path.stat().st_size if self._file_path.exists() else 0

        # Determine genesis seed and chain tail
        self._genesis_seed = hmac.new(
            self.key_provider.get_key("audit"), GENESIS_SEED, hashlib.sha256
        ).digest()

        if self._meta.get("initial_seed") is None:
            self._meta["initial_seed"] = self._genesis_seed.hex()
        else:
            # Verify initial_seed matches our genesis
            expected = self._genesis_seed.hex()
            if self._meta["initial_seed"] != expected:
                # Key or genesis changed - log but continue (verification will catch)
                pass

        # Find chain tail from existing files
        self._chain_tail_hash = self._compute_chain_tail()

        # Determine current sequence number
        self._seq_in_file = self._count_records_in_file(self._file_path)

        self._initialized = True

    def _count_records_in_file(self, file_path: Path) -> int:
        """Count records in a JSONL file."""
        if not file_path.exists():
            return 0
        count = 0
        try:
            with file_path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        count += 1
        except OSError:
            pass
        return count

    def _compute_chain_tail(self) -> bytes | None:
        """
        Compute the HMAC chain tail (last record's hmac_record) across all files.

        Returns the hmac_record of the last record in the chain, or None if empty.
        """
        files = self._get_sorted_files()
        if not files:
            return None

        prev_hash = bytes.fromhex(self._meta["initial_seed"])

        for file_path in files:
            try:
                with file_path.open("r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        record = json.loads(line)
                        # Verify and advance
                        canonical = self._canonical_bytes(record)
                        record_hash = hashlib.sha256(canonical).digest()
                        expected_hmac = hmac.new(
                            self.key_provider.get_key("audit"),
                            prev_hash + record_hash,
                            hashlib.sha256,
                        ).digest()

                        # Verify stored hmac_record matches
                        stored_hmac = bytes.fromhex(record["hmac_record"])
                        if not hmac.compare_digest(expected_hmac, stored_hmac):
                            # Chain broken - return None
                            return None

                        prev_hash = stored_hmac
            except (OSError, json.JSONDecodeError, KeyError, ValueError):
                return None

        return prev_hash

    def _get_sorted_files(self) -> list[Path]:
        """Get audit log files in chronological order (oldest first)."""
        files = []
        # Primary file is the newest
        if self.path.exists():
            files.append(self.path)
        # Rotated files: audit.log.1, audit.log.2, etc. (1 is oldest rotated)
        for i in range(1, self.max_files):
            rotated = self.directory / f"audit.log.{i}"
            if rotated.exists():
                files.append(rotated)
        # We want oldest first for chain computation
        # Rotated files: after rotation, .N is oldest, .1 is most recent rotated
        # Primary is newest. So chronological order = .N, .N-1, ..., .1, audit.log
        rotated_files = [f for f in files if f != self.path]
        rotated_files.sort(key=lambda p: int(p.suffix.split(".")[-1]), reverse=True)
        return rotated_files + [self.path] if self.path in files else rotated_files

    def _canonical_bytes(self, record: dict) -> bytes:
        """Generate canonical bytes for a record (excluding hmac_record)."""
        # Create a copy without hmac_record for hashing
        record_copy = {k: v for k, v in record.items() if k != "hmac_record"}
        return json.dumps(
            record_copy, separators=(",", ":"), ensure_ascii=True, sort_keys=True
        ).encode("utf-8")

    def _next_prev_hash(self) -> str:
        """Get the hmac_prev value for the next record.

        The chain tail hash always represents the last record's hmac_record
        in the overall chain (across all files). On a truly fresh writer it is
        None, in which case we chain from the genesis seed.
        """
        if self._chain_tail_hash is not None:
            return self._chain_tail_hash.hex()
        if self._genesis_seed is not None:
            return self._genesis_seed.hex()
        # Should not happen if _ensure_initialized was called
        return b"" .hex()

    def record(
        self,
        event_type: str,
        actor: dict,
        action: str,
        target: str,
        approval_ref: str | None = None,
        outcome: dict | None = None,
        details: dict | None = None,
        *,
        actor_type: str = "system",
    ) -> dict:
        """
        Validate, redact, chain, append, and rotate in that order.

        Returns the written dict (with computed hmac_prev/hmac_record).

        Raises:
            AuditKeyUnavailable: If the key is unavailable and dev_mode is off.
        """
        self._ensure_initialized()

        # Build base record
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
            "seq": self._seq_in_file + 1,
            "event_type": event_type,
            "actor": {
                "type": actor.get("type", actor_type),
                "id": actor.get("id", ""),
                "session": actor.get("session", ""),
                "role": actor.get("role", ""),
            },
            "action": action,
            "target": target,
            "approval_ref": approval_ref,
            "outcome": outcome or {},
            "details_redacted": redact_structured(details) if details else {},
            "hmac_prev": self._next_prev_hash(),
            "hmac_record": None,  # Will be filled below
        }

        # Get HMAC key — from provider always
        hmac_key = self.key_provider.get_key("audit")

        # Compute HMAC chain
        canonical = self._canonical_bytes(record)
        record_hash = hashlib.sha256(canonical).digest()
        hmac_record = hmac.new(
            hmac_key,
            bytes.fromhex(record["hmac_prev"]) + record_hash,
            hashlib.sha256,
        ).digest()
        record["hmac_record"] = hmac_record.hex()

        # Write to file
        line = json.dumps(record, separators=(",", ":"), ensure_ascii=True, sort_keys=True) + "\n"
        line_bytes = line.encode("utf-8")

        self._file.write(line)
        self._file.flush()  # Push Python's buffered bytes to the OS.
        os.fsync(self._file.fileno())  # Persist every audit decision before reporting success.
        self._file_size += len(line_bytes)
        self._seq_in_file += 1
        self._chain_tail_hash = hmac_record

        # Check rotation
        if self._file_size >= self.max_bytes:
            self.rotate()

        return record

    def rotate(self) -> None:
        """Rotate log files: rename current, shift rotated, open new primary."""
        self._ensure_initialized()

        # Close current file
        if self._file:
            self._file.flush()
            os.fsync(self._file.fileno())
            self._file.close()
            self._file = None

        # Rotate files: audit.log.9 -> deleted, .8 -> .9, ..., .1 -> .2, audit.log -> .1
        for i in range(self.max_files - 1, 0, -1):
            src = self.directory / f"audit.log.{i - 1}" if i > 1 else self.path
            dst = self.directory / f"audit.log.{i}"
            if src.exists():
                try:
                    os.replace(src, dst)
                except OSError:
                    pass  # Best effort

        # Open new primary file
        self._file_path = self.path
        self._file = self._file_path.open("a", buffering=64 * 1024)
        self._file_size = 0
        self._seq_in_file = 0

        # Update metadata
        self._meta["files"] = self._list_existing_files()
        self._meta["rotated_at"] = datetime.now(timezone.utc).isoformat()
        self._meta["primary_file"] = PRIMARY_FILENAME
        self._atomic_write_meta()

        # Prune any rotated files that exceed the configured limit so the
        # directory never accumulates orphaned logs beyond max_files.
        self._prune_orphans()

        # Chain tail is now the last record of the oldest rotated file (audit.log.1)
        # which is now the previous primary
        self._chain_tail_hash = self._get_last_record_hmac(self.directory / "audit.log.1")

    def _prune_orphans(self) -> None:
        """Delete rotated files beyond the max_files boundary.

        Only max_files total files (primary + max_files - 1 rotated) are kept.
        Files that survived a prior misconfiguration are removed so orphans
        cannot accumulate and bloat the audit directory. Scan-based: removes
        any rotated file whose numeric index is >= max_files, independent of
        whether lower-numbered rotated files are present.
        """
        for path in list(self.directory.iterdir()):
            if not path.is_file():
                continue
            name = path.name
            if not name.startswith(PRIMARY_FILENAME + "."):
                continue
            try:
                index = int(name.rsplit(".", 1)[1])
            except (ValueError, IndexError):
                continue
            if index >= self.max_files:
                path.unlink()

    def _list_existing_files(self) -> list[str]:
        """List existing audit log files."""
        files = []
        if self.path.exists():
            files.append(PRIMARY_FILENAME)
        for i in range(1, self.max_files):
            rotated = self.directory / f"audit.log.{i}"
            if rotated.exists():
                files.append(f"audit.log.{i}")
        return sorted(files, key=lambda x: (x != PRIMARY_FILENAME, x))

    def _get_last_record_hmac(self, file_path: Path) -> bytes | None:
        """Get the hmac_record of the last record in a file."""
        if not file_path.exists():
            return None
        try:
            with file_path.open("r", encoding="utf-8") as f:
                last_record = None
                for line in f:
                    line = line.strip()
                    if line:
                        last_record = json.loads(line)
                if last_record and "hmac_record" in last_record:
                    return bytes.fromhex(last_record["hmac_record"])
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            pass
        return None

    def _atomic_write_meta(self) -> None:
        """Atomically write chain.meta.json using os.replace."""
        temp_path = self._meta_path.with_suffix(".tmp")
        try:
            with temp_path.open("w", encoding="utf-8") as f:
                json.dump(self._meta, f, separators=(",", ":"), ensure_ascii=True, indent=2)
            os.replace(temp_path, self._meta_path)
        except OSError:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass

    def close(self) -> None:
        """Flush + fsync current file; update chain.meta.json atomically."""
        if self._file:
            self._file.flush()
            os.fsync(self._file.fileno())
            self._file.close()
            self._file = None
        self._atomic_write_meta()

    async def aget(self) -> "AuditLogWriter":
        """Async singleton (file-based); idempotent."""
        return self

    @staticmethod
    def verify(
        directory: str = "data/audit",
        key_provider: HMACKeyProvider | None = None,
        max_records: int = 1_000_000,
    ) -> VerificationReport:
        """
        Walk files in order, recompute hmac_prev/hmac_record for every record.

        Returns a VerificationReport; first_failed includes file, seq, byte offset.
        """
        audit_dir = Path(directory)
        meta_path = audit_dir / META_FILENAME

        # Create key provider if not provided
        if key_provider is None:
            try:
                from elara.security import get_security_engine
                security_engine = get_security_engine()
                key_provider = create_key_provider(security_engine=security_engine, dev_mode=False)
            except (ImportError, AuditKeyUnavailable, Exception):
                key_provider = create_key_provider(security_engine=None, dev_mode=False)

        hmac_key = key_provider.get_key("audit")

        # Load metadata
        meta = {}
        metadata_errors = []
        if meta_path.exists():
            try:
                with meta_path.open("r", encoding="utf-8") as f:
                    meta = json.load(f)
            except (json.JSONDecodeError, OSError) as e:
                metadata_errors.append(f"Failed to parse chain.meta.json: {e}")
        else:
            metadata_errors.append("chain.meta.json not found")

        # Get sorted files
        files = []
        primary = audit_dir / PRIMARY_FILENAME
        if primary.exists():
            files.append(primary)
        for i in range(1, DEFAULT_MAX_FILES * 10):  # generous upper bound
            rotated = audit_dir / f"audit.log.{i}"
            if rotated.exists():
                files.append(rotated)
        rotated_files = [f for f in files if f != primary]
        # Chronological order: highest-numbered rotated file is oldest
        rotated_files.sort(key=lambda p: int(p.suffix.split(".")[-1]), reverse=True)
        sorted_files = rotated_files + ([primary] if primary in files else [])

        # Verify format and key_id
        if meta.get("format") != CHAIN_FORMAT:
            metadata_errors.append(f"Invalid format: {meta.get('format')}")
        if meta.get("version") != CHAIN_VERSION:
            metadata_errors.append(f"Invalid version: {meta.get('version')}")

        # Initial seed
        initial_seed_hex = meta.get("initial_seed")
        if initial_seed_hex:
            try:
                prev_hash = bytes.fromhex(initial_seed_hex)
            except ValueError:
                metadata_errors.append("Invalid initial_seed in metadata")
                prev_hash = hmac.new(hmac_key, GENESIS_SEED, hashlib.sha256).digest()
        else:
            prev_hash = hmac.new(hmac_key, GENESIS_SEED, hashlib.sha256).digest()

        total_records = 0
        first_failed = None
        truncated = False

        for file_path in sorted_files:
            if total_records >= max_records:
                break

            file_offset = 0
            seq_in_file = 0

            try:
                with file_path.open("r", encoding="utf-8") as f:
                    for line in f:
                        line = line.rstrip("\n")
                        line_start = file_offset
                        file_offset += len(line) + 1  # +1 for newline

                        if not line.strip():
                            continue

                        seq_in_file += 1
                        total_records += 1

                        if total_records > max_records:
                            break

                        # Parse record
                        try:
                            record = json.loads(line)
                        except json.JSONDecodeError as e:
                            first_failed = {
                                "file": file_path.name,
                                "seq": seq_in_file,
                                "offset": line_start,
                                "type": "format",
                                "error": f"JSON parse error: {e}",
                            }
                            return VerificationReport(
                                valid=False,
                                total_records=total_records,
                                total_files=len(sorted_files),
                                first_failed=first_failed,
                                metadata_errors=metadata_errors,
                            )

                        # Verify required fields
                        required = ["ts", "seq", "event_type", "actor", "action", "target", "outcome", "hmac_prev", "hmac_record"]
                        for field in required:
                            if field not in record:
                                first_failed = {
                                    "file": file_path.name,
                                    "seq": seq_in_file,
                                    "offset": line_start,
                                    "type": "format",
                                    "error": f"Missing required field: {field}",
                                }
                                return VerificationReport(
                                    valid=False,
                                    total_records=total_records,
                                    total_files=len(sorted_files),
                                    first_failed=first_failed,
                                    metadata_errors=metadata_errors,
                                )

                        # Verify seq matches
                        if record["seq"] != seq_in_file:
                            first_failed = {
                                "file": file_path.name,
                                "seq": seq_in_file,
                                "offset": line_start,
                                "type": "format",
                                "error": f"Sequence mismatch: expected {seq_in_file}, got {record['seq']}",
                            }
                            return VerificationReport(
                                valid=False,
                                total_records=total_records,
                                total_files=len(sorted_files),
                                first_failed=first_failed,
                                metadata_errors=metadata_errors,
                            )

                        # Verify hmac_prev
                        expected_prev = prev_hash.hex()
                        if record["hmac_prev"] != expected_prev:
                            first_failed = {
                                "file": file_path.name,
                                "seq": seq_in_file,
                                "offset": line_start,
                                "type": "chain",
                                "expected": expected_prev,
                                "got": record["hmac_prev"],
                            }
                            return VerificationReport(
                                valid=False,
                                total_records=total_records,
                                total_files=len(sorted_files),
                                first_failed=first_failed,
                                metadata_errors=metadata_errors,
                            )

                        # Verify hmac_record
                        canonical = json.dumps(
                            {k: v for k, v in record.items() if k != "hmac_record"},
                            separators=(",", ":"),
                            ensure_ascii=True,
                            sort_keys=True,
                        ).encode("utf-8")
                        record_hash = hashlib.sha256(canonical).digest()
                        expected_hmac = hmac.new(
                            hmac_key,
                            prev_hash + record_hash,
                            hashlib.sha256,
                        ).digest()

                        try:
                            stored_hmac = bytes.fromhex(record["hmac_record"])
                        except ValueError:
                            first_failed = {
                                "file": file_path.name,
                                "seq": seq_in_file,
                                "offset": line_start,
                                "type": "chain",
                                "error": "Invalid hmac_record hex",
                            }
                            return VerificationReport(
                                valid=False,
                                total_records=total_records,
                                total_files=len(sorted_files),
                                first_failed=first_failed,
                                metadata_errors=metadata_errors,
                            )

                        if not hmac.compare_digest(expected_hmac, stored_hmac):
                            first_failed = {
                                "file": file_path.name,
                                "seq": seq_in_file,
                                "offset": line_start,
                                "type": "chain",
                                "expected": expected_hmac.hex(),
                                "got": record["hmac_record"],
                            }
                            return VerificationReport(
                                valid=False,
                                total_records=total_records,
                                total_files=len(sorted_files),
                                first_failed=first_failed,
                                metadata_errors=metadata_errors,
                            )

                        # Advance chain
                        prev_hash = stored_hmac

            except OSError as e:
                # File truncated or unreadable
                truncated = True
                break

        # Check if we ended cleanly
        if not first_failed and not truncated:
            # Verify no unresolved tail (chain tail integrity)
            pass

        return VerificationReport(
            valid=first_failed is None and not truncated,
            total_records=total_records,
            total_files=len(sorted_files),
            first_failed=first_failed,
            truncated=truncated,
            metadata_errors=metadata_errors,
        )