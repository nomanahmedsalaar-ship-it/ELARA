"""Shared pytest configuration for the Blocker 4 test suite."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Real endpoints need a JWT secret to encode/decode tokens.
os.environ.setdefault("ELARA_JWT_SECRET", "test-secret-for-blocker4-tests")

# B5 guard: forbid auto-grant environment variable
if os.environ.get("ELARA_CONSENT_AUTO_GRANT") == "1":
    raise RuntimeError(
        "ELARA_CONSENT_AUTO_GRANT=1 is forbidden. "
        "Consent must be granted explicitly via grant_consent()."
    )

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))
