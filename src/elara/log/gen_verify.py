#!/usr/bin/env python3
"""
Audit log verification CLI.

Usage:
    python -m elara.log.gen_verify [--directory data/audit] [--key-usage audit]
    python -m elara.log.gen_verify --help

Exit codes:
    0 = clean (chain valid)
    1 = tampered or unparseable
    2 = metadata/format errors
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .audit_writer import AuditLogWriter, VerificationReport
from .key_provider import AuditKeyUnavailable, create_key_provider


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify ELARA audit log HMAC chain integrity",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Verify default audit directory with SecurityEngine key
  python -m elara.log.gen_verify

  # Verify specific directory
  python -m elara.log.gen_verify --directory /path/to/audit

  # Verify with dev mode key (for testing)
  ELARA_AUDIT_DEV_MODE=1 python -m elara.log.gen_verify

Exit codes:
  0  Chain is valid and intact
  1  Chain is tampered, truncated, or key mismatch
  2  Metadata/format errors (missing meta, invalid JSON, etc.)
""",
    )
    parser.add_argument(
        "--directory",
        "-d",
        default="data/audit",
        help="Audit log directory (default: data/audit)",
    )
    parser.add_argument(
        "--key-usage",
        default="audit",
        help="Key usage identifier (default: audit)",
    )
    parser.add_argument(
        "--max-records",
        type=int,
        default=1_000_000,
        help="Maximum records to verify (default: 1,000,000)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output report as JSON",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Verbose output",
    )

    args = parser.parse_args()

    # Create key provider
    try:
        key_provider = create_key_provider(security_engine=None, dev_mode=None)
    except AuditKeyUnavailable as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    # Run verification
    report = AuditLogWriter.verify(
        directory=args.directory,
        key_provider=key_provider,
        max_records=args.max_records,
    )

    # Output results
    if args.json:
        output = {
            "valid": report.valid,
            "total_records": report.total_records,
            "total_files": report.total_files,
            "first_failed": report.first_failed,
            "truncated": report.truncated,
            "metadata_errors": report.metadata_errors,
            "exit_code": report.exit_code,
        }
        print(json.dumps(output, indent=2))
    else:
        print(f"Audit Log Verification Report")
        print(f"=" * 40)
        print(f"Directory: {args.directory}")
        print(f"Status: {'VALID' if report.valid else 'INVALID'}")
        print(f"Total Records: {report.total_records}")
        print(f"Total Files: {report.total_files}")
        print(f"Truncated: {report.truncated}")

        if report.metadata_errors:
            print(f"\nMetadata Errors:")
            for err in report.metadata_errors:
                print(f"  - {err}")

        if report.first_failed:
            print(f"\nFirst Failure:")
            for k, v in report.first_failed.items():
                print(f"  {k}: {v}")

        if report.valid:
            print(f"\n✓ Chain is intact and cryptographically valid")
        else:
            print(f"\n✗ Chain verification FAILED")

    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())