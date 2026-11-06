"""Base contract (interface) anchor.

This module exists so that every contract submodule can import the shared
``Interface`` base class without creating a circular dependency between the
contract submodules.
"""

from __future__ import annotations

__all__ = ["Interface"]


class Interface:
    """Base class for all ELARA contracts. Serves as a documentation anchor."""

    # Intentionally empty: marker base for structural contracts.
