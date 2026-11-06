"""SKILL.md parser — extracts YAML frontmatter and markdown body."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from elara.skills.skill import SkillManifest


class SkillParseError(Exception):
    """Raised when SKILL.md parsing fails."""

    pass


_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)


def parse_skill_file(path: Path | str) -> SkillManifest:
    """Parse a SKILL.md file into a SkillManifest.

    Expected format:
    ---
    name: my_skill
    version: 1.0.0
    description: Does something useful
    dependencies: [other_skill, another_skill]
    ---
    # My Skill

    Markdown body content...
    """
    path = Path(path)
    if not path.is_file():
        raise SkillParseError(f"Skill file not found: {path}")

    content = path.read_text(encoding="utf-8")

    match = _FRONTMATTER_RE.match(content)
    if match:
        frontmatter_text, body = match.groups()
        try:
            frontmatter = yaml.safe_load(frontmatter_text) or {}
        except yaml.YAMLError as exc:
            raise SkillParseError(f"Invalid YAML frontmatter in {path}: {exc}") from exc
    else:
        # No frontmatter — derive from filename and use whole file as body
        frontmatter = {}
        body = content

    name = frontmatter.get("name") or path.parent.name
    version = str(frontmatter.get("version", "0.1.0"))
    description = str(frontmatter.get("description", "")).strip()
    author = str(frontmatter.get("author", "")).strip()
    license_ = str(frontmatter.get("license", "MIT")).strip()
    category = str(frontmatter.get("category", "general")).strip()

    dependencies = frontmatter.get("dependencies", [])
    if isinstance(dependencies, str):
        dependencies = [d.strip() for d in dependencies.split(",") if d.strip()]
    elif not isinstance(dependencies, list):
        dependencies = []
    dependencies = [str(d).strip() for d in dependencies if str(d).strip()]

    min_elara_version = str(frontmatter.get("min_elara_version", "0.1.0")).strip()

    provides = frontmatter.get("provides", [])
    if isinstance(provides, str):
        provides = [p.strip() for p in provides.split(",") if p.strip()]
    elif not isinstance(provides, list):
        provides = []
    provides = [str(p).strip() for p in provides if str(p).strip()]

    tags = frontmatter.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    elif not isinstance(tags, list):
        tags = []
    tags = [str(t).strip() for t in tags if str(t).strip()]

    return SkillManifest(
        name=name,
        version=version,
        description=description,
        author=author,
        license=license_,
        category=category,
        dependencies=dependencies,
        min_elara_version=min_elara_version,
        provides=provides,
        tags=tags,
        body=body.strip(),
        source_path=str(path),
    )


def write_skill_file(path: Path | str, manifest: SkillManifest) -> None:
    """Write a SkillManifest to a SKILL.md file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    frontmatter = {
        "name": manifest.name,
        "version": manifest.version,
        "description": manifest.description,
        "author": manifest.author,
        "license": manifest.license,
        "category": manifest.category,
        "dependencies": manifest.dependencies,
        "min_elara_version": manifest.min_elara_version,
        "provides": manifest.provides,
        "tags": manifest.tags,
    }

    yaml_text = yaml.dump(frontmatter, sort_keys=False, allow_unicode=True)
    content = f"---\n{yaml_text}---\n\n{manifest.body}\n"
    path.write_text(content, encoding="utf-8")