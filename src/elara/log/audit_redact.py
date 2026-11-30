"""
Structural JSON-aware redaction rules for audit logs.

This module provides pure-function redaction that operates on parsed JSON structures
(recursively) and falls back to regex-based scrubbing for non-JSON text.
"""

import json
import re
from typing import Any

# ─── Compiled regex patterns for secret detection ────────────────────────────

# Passwords: password = "hunter2" or password: hunter2
_PWD_PATTERN = re.compile(
    r"""(?i)
    (
        (password|pwd|passwd|pass)\s*[=:]\s*['"][^'"]{4,}['"]
    )|
    (
        \bpassword\s*=\s*\S+
    )
    """,
    re.VERBOSE,
)

# Tokens/API keys: api_key = "secret12345678" or api_key=secret12345678
_TOKEN_PATTERN = re.compile(
    r"""(?i)
    (
        api[_ -]?key|auth[_ -]?token|access[_ -]?token|refresh[_ -]?token
    )
    \s*[=:]?\s*['"](?P<quoted>[^'"]{8,})['"]
    |
    (
        api[_ -]?key|auth[_ -]?token|access[_ -]?token|refresh[_ -]?token
    )
    \s*[=:]?\s*(?P<unquoted>\S+)
    """,
    re.VERBOSE,
)

# Connection strings/URLs with credentials: postgresql://user:***@host/db
_URL_CREDS_PATTERN = re.compile(
    r"""(?i)
    (
        (mongodb(?:\+srv)?://|postgres(?:ql)?://|mysql://|redis://)
        [^:\s/]+:[^@\s]+@
    )
    """,
    re.VERBOSE,
)

# AWS access keys: AKIA..., ASIA..., etc. (20 chars after prefix)
_AWS_KEY_PATTERN = re.compile(
    r"""(?i)
    (AKIA|ASIA|ABIA|AROA|AGPA|AIDA)[0-9A-Z]{16}
    """,
    re.VERBOSE,
)

# GCP API keys: AIza + 35 chars
_GCP_KEY_PATTERN = re.compile(
    r"""AIza[0-9A-Za-z_-]{35}""",
    re.VERBOSE,
)

# Private key PEM blocks
_PRIVATE_KEY_PATTERN = re.compile(
    r"""(?is)
    -----BEGIN\s+[A-Z\s]*PRIVATE\s+KEY-----
    .*?
    -----END\s+[A-Z\s]*PRIVATE\s+KEY-----
    """,
    re.VERBOSE,
)

# JWTs: eyJ... (three base64url segments separated by dots)
_JWT_PATTERN = re.compile(
    r"""(?i)
    (?<![\w.-])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+\.?[A-Za-z0-9_-]*
    """,
    re.VERBOSE,
)

# Long base64-like strings adjacent to secret keys
_LONG_SECRET_PATTERN = re.compile(
    r"""(?i)
    (api[_ -]?key|token|secret)\s*[:=]\s*[A-Za-z0-9+/]{40,}={0,2}
    """,
    re.VERBOSE,
)

# MFA/OTP codes
_OTP_PATTERN = re.compile(
    r"""(?i)
    (otp|totp|2fa|code)\s*[=:]\s*['"][^'"]{4,}['"]
    """,
    re.VERBOSE,
)

# Sensitive key names that trigger structural redaction
_SENSITIVE_KEYS = {
    "password",
    "pwd",
    "passwd",
    "pass",
    "token",
    "api_key",
    "apikey",
    "auth",
    "bearer",
    "access_token",
    "refresh_token",
    "secret",
    "private_key",
    "cert_key",
    "otp",
    "totp",
    "2fa",
    "code",
    "connection",
    "uri",
    "dsn",
    "url",
}

# ─── Public API ─────────────────────────────────────────────────────────────


def redact_structured(value: Any, max_len: int = 256) -> Any:
    """
    Recursively redact sensitive values in a JSON-serializable structure.

    Args:
        value: Any JSON-serializable value (dict, list, str, int, bool, None)
        max_len: Maximum length for string values before truncation

    Returns:
        Redacted copy of the input structure with sensitive values replaced
    """
    if isinstance(value, dict):
        return {
            k: redact_structured(v, max_len)
            if k.lower() not in _SENSITIVE_KEYS
            else _redact_value(k, v, max_len)
            for k, v in value.items()
        }
    elif isinstance(value, list):
        return [redact_structured(item, max_len) for item in value]
    elif isinstance(value, str):
        return _redact_string(value, max_len)
    else:
        # int, float, bool, None - return as-is
        return value


def _redact_value(key: str, value: Any, max_len: int) -> Any:
    """Redact a value based on its key name."""
    if isinstance(value, str):
        return "[REDACTED]"
    elif isinstance(value, (dict, list)):
        # Nested structure under sensitive key - redact entirely
        return "[REDACTED]"
    else:
        # Non-string values under sensitive keys - still redact
        return "[REDACTED]"


def _redact_string(text: str, max_len: int) -> str:
    """Apply regex-based redaction to a string value."""
    if len(text) > max_len:
        text = text[:max_len] + "...(truncated)"

    # Apply all regex patterns, replacing matched portions with [REDACTED]
    # We need to be careful to not double-redact
    result = text

    # Replace private key blocks
    result = _PRIVATE_KEY_PATTERN.sub("[REDACTED]", result)

    # Replace JWTs
    result = _JWT_PATTERN.sub("[REDACTED]", result)

    # Replace AWS keys
    result = _AWS_KEY_PATTERN.sub("[REDACTED]", result)

    # Replace GCP keys
    result = _GCP_KEY_PATTERN.sub("[REDACTED]", result)

    # Replace URL credentials
    result = _URL_CREDS_PATTERN.sub(r"\2***REDACTED***@", result)

    # Replace tokens/api keys
    result = _TOKEN_PATTERN.sub("=[REDACTED]", result)

    # Replace passwords
    result = _PWD_PATTERN.sub("=[REDACTED]", result)

    # Replace long secrets
    result = _LONG_SECRET_PATTERN.sub("=[REDACTED]", result)

    # Replace OTP codes
    result = _OTP_PATTERN.sub("=[REDACTED]", result)

    return result


def redact_json(text: str, max_len: int = 256) -> str:
    """
    Parse JSON, apply structural redaction, and return JSON string.

    If parsing fails, fall back to regex-only redaction on the raw text.
    """
    try:
        parsed = json.loads(text)
        redacted = redact_structured(parsed, max_len)
        return json.dumps(redacted, separators=(",", ":"), ensure_ascii=True, sort_keys=True)
    except (json.JSONDecodeError, TypeError):
        # Fallback: regex-only on raw text
        return _redact_string(text, max_len)


def assert_no_secrets(text: str) -> None:
    """
    Assert that no raw secrets appear in the given text.

    Raises AssertionError if any secret pattern is found.
    Used in tests to verify redaction worked.
    """
    # Check for common secret patterns that should never appear
    secret_patterns = [
        _PWD_PATTERN,
        _TOKEN_PATTERN,
        _URL_CREDS_PATTERN,
        _AWS_KEY_PATTERN,
        _GCP_KEY_PATTERN,
        _PRIVATE_KEY_PATTERN,
        _JWT_PATTERN,
        _LONG_SECRET_PATTERN,
        _OTP_PATTERN,
    ]

    for pattern in secret_patterns:
        matches = pattern.findall(text)
        if matches:
            # Filter out [REDACTED] placeholders
            real_matches = [m for m in matches if "[REDACTED]" not in str(m)]
            if real_matches:
                raise AssertionError(f"Secret pattern found in audit log: {real_matches[:3]}")