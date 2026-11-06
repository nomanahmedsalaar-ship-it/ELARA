"""3D engine integration registry.

Phase 3 selects the rendering engine for the Agent Town and the owner
hologram. PlayCanvas is the preferred engine (full-featured scene graph,
entity/component model, assets via CDN or local bundle, runs well on the
investigator's HP ProBook 450 G4); Three.js is the documented fallback.

This module is a thin registry so ELARA can swap engines without rewriting
the visual foundation: anything that feeds the visual layer through the
EventBus -> AgentTown -> WebSocket channel sees no engine-specific code.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("elara.visuals.engine")


@dataclass(frozen=True)
class EngineConfig:
    """Runtime engine selection and capability notes."""

    name: str  # "playcanvas" | "three"
    version: str
    assets_url: str | None = None  # CDN or local bundle location
    local_bundle_path: str | None = None  # filesystem path for vendored builds
    fallback_to: str | None = None  # engine to fall back to

    def supports(self, feature: str) -> bool:
        """Feature gates used by the visual layer (extensible)."""
        return True


# Module-level registry - swapped at startup, never by user code after that.
_registry: dict[str, EngineConfig] = {}


def register(name: str, config: EngineConfig) -> None:
    _registry[name] = config


def get(name: str) -> EngineConfig | None:
    return _registry.get(name)


def list_engines() -> list[EngineConfig]:
    return list(_registry.values())


def resolve(name: str, fallback: str = "three") -> EngineConfig:
    """Return the requested engine, or the fallback if unavailable."""
    configured = get(name)
    if configured is not None:
        return configured
    fallback_cfg = get(fallback)
    if fallback_cfg is None:
        raise RuntimeError(f"No 3D engine configured (requested={name})")
    logger.warning("3D engine '%s' not found; falling back to '%s'", name, fallback)
    return fallback_cfg


def get_default() -> EngineConfig:
    """PlayCanvas preferred, Three.js fallback (locked Phase 3 choice)."""
    return resolve("playcanvas", fallback="three")
