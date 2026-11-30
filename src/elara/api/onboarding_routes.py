"""Compatibility shim — redirects to consolidated onboarding module.

Deprecated: Use elara.api.onboarding_consolidated instead.
"""
import warnings

warnings.warn(
    "elara.api.onboarding_routes is deprecated; use elara.api.onboarding_consolidated",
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
    _check_origin,
    _gate,
    check_ready,
    complete_onboarding,
    reset_onboarding,
    whatsapp_onboarding_status,
    whatsapp_onboarding_qr,
    whatsapp_onboarding_retry,
    whatsapp_onboarding_disconnect,
    whatsapp_onboarding_resume,
    register_onboarding_routes,
)