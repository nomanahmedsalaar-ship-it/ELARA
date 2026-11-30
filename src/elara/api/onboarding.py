"""Compatibility shim — redirects to consolidated onboarding module.

Deprecated: Use elara.api.onboarding_consolidated instead.
"""
import warnings

warnings.warn(
    "elara.api.onboarding is deprecated; use elara.api.onboarding_consolidated",
    DeprecationWarning,
    stacklevel=2,
)

from elara.api.onboarding_consolidated import (
    onboarding_enabled,
    _load_state,
    _save_state,
    _fresh_state,
    _complete_step,
    _mark_completed,
    _why_not_ready,
    onboarding_step,
    onboarding_complete,
    onboarding_check_ready,
    onboarding_reset,
)