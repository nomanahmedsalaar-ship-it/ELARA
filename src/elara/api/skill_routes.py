"""Skill Management API — list, install, uninstall ELARA skills.

Real backend endpoints for the skill marketplace.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field

from elara.config import ElaraSettings
from elara.api.auth_routes import get_current_user

logger = logging.getLogger("elara.api.skills")

# ---------------------------------------------------------------------------
# Skill store (filesystem-backed)
# ---------------------------------------------------------------------------

_SETTINGS = ElaraSettings.from_environment()
_SKILLS_DIR = os.path.join(os.getcwd(), "data", "skills")
os.makedirs(_SKILLS_DIR, exist_ok=True)


def _list_skill_dirs() -> list[str]:
    if not os.path.isdir(_SKILLS_DIR):
        return []
    return [
        d for d in os.listdir(_SKILLS_DIR)
        if not os.path.islink(os.path.join(_SKILLS_DIR, d))
        and os.path.isdir(os.path.join(_SKILLS_DIR, d))
    ]


def _skill_manifest(path: str) -> dict[str, Any]:
    md = os.path.join(path, "SKILL.md")
    if not os.path.isfile(md):
        return {"name": os.path.basename(path), "description": "", "installed": True}
    try:
        with open(md, "r", encoding="utf-8") as f:
            head = f.read(2048)
        desc = ""
        for line in head.splitlines():
            if line.startswith("#"):
                desc = line.lstrip("#").strip()
                break
        return {"name": os.path.basename(path), "description": desc, "installed": True}
    except Exception:
        return {"name": os.path.basename(path), "description": "", "installed": True}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class SkillResponse(BaseModel):
    id: str
    name: str
    description: str
    installed: bool
    installed_at: str | None = None


class SkillListResponse(BaseModel):
    skills: list[SkillResponse]
    total: int


class InstallResponse(BaseModel):
    id: str
    message: str


class UninstallResponse(BaseModel):
    id: str
    message: str


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------

def _require_admin(request: Request) -> str:
    identity = get_current_user(request)
    owner = str(identity.get("sub", ""))
    if identity.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    return owner


def _skill_target(skill_id: str) -> str:
    """Resolve a direct child of the skills directory; reject traversal and symlinks."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", skill_id):
        raise HTTPException(status_code=400, detail="Invalid skill identifier")
    root = os.path.realpath(_SKILLS_DIR)
    target = os.path.join(root, skill_id)
    resolved = os.path.realpath(target)
    if os.path.dirname(resolved) != root or os.path.islink(target):
        raise HTTPException(status_code=400, detail="Invalid skill path")
    return target


def register_routes(app: FastAPI) -> None:
    @app.get("/v1/skills", response_model=SkillListResponse)
    def list_skills(request: Request) -> SkillListResponse:
        """List server-wide installed skills for administrators."""
        _require_admin(request)
        dirs = _list_skill_dirs()
        skills = []
        for d in dirs:
            path = os.path.join(_SKILLS_DIR, d)
            manifest = _skill_manifest(path)
            installed_at = datetime.fromtimestamp(
                os.path.getctime(path), tz=timezone.utc
            ).isoformat()
            skills.append(SkillResponse(
                id=d,
                name=manifest.get("name", d),
                description=manifest.get("description", ""),
                installed=True,
                installed_at=installed_at,
            ))
        return SkillListResponse(skills=skills, total=len(skills))

    @app.post("/v1/skills/install", response_model=InstallResponse, status_code=status.HTTP_201_CREATED)
    def install_skill(name: str, request: Request) -> InstallResponse:
        """Install a server-wide skill; restricted to administrators."""
        _require_admin(request)
        safe = name.strip().replace(" ", "_")
        target = _skill_target(safe)
        if os.path.exists(target):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Skill already installed",
            )
        os.makedirs(target, exist_ok=True)
        # Create a minimal SKILL.md so it's valid
        with open(os.path.join(target, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write(f"# {name}\n\nInstalled via ELARA dashboard.\n")
        logger.info("Installed skill: %s -> %s", name, target)
        return InstallResponse(id=safe, message=f"Skill '{name}' installed")

    @app.delete("/v1/skills/{skill_id}", response_model=UninstallResponse)
    def uninstall_skill(skill_id: str, request: Request) -> UninstallResponse:
        """Uninstall a server-wide skill; restricted to administrators."""
        _require_admin(request)
        target = _skill_target(skill_id)
        if not os.path.exists(target):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Skill not found",
            )
        shutil.rmtree(target, ignore_errors=True)
        logger.info("Uninstalled skill: %s", skill_id)
        return UninstallResponse(id=skill_id, message=f"Skill '{skill_id}' uninstalled")
