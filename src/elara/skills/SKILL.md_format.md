# ELARA SKILL.md Format

ELARA's skill format is the same as Hermes' SKILL.md: a **YAML frontmatter block** + **markdown body**. Every skill is a directory containing a `SKILL.md` file (optional `skill.py` module for executable logic).

## File Structure

```
skill_name/
├── SKILL.md          # Required manifest + documentation
└── skill.py          # Optional executable module (execute(), on_load(), on_unload())
```

## SKILL.md Format

```markdown
---
name: skill-name
version: 1.0.0
description: Brief one-line description
author: Name (handle), Organization
license: MIT
category: general
dependencies: [dependency_skill, another_skill]
min_elara_version: 0.1.0
provides: [tool_name_1, tool_name_2]
tags: [tag1, tag2]
---

# Skill Title

Markdown body documentation...

## When to Use

...

## Procedure

...

## References

- `references/file.md` — linked file
- `scripts/file.py` — script
```

## Frontmatter Fields

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `name` | string | **Yes** | — | Unique skill name (lowercase, hyphens) |
| `version` | string | No | `0.1.0` | Semver version |
| `description` | string | No | `""` | One-line description |
| `author` | string | No | `""` | Author name and handle |
| `license` | string | No | `MIT` | License |
| `category` | string | No | `general` | Category (general, productivity, research, etc.) |
| `dependencies` | list | No | `[]` | Skill names this skill depends on |
| `min_elara_version` | string | No | `0.1.0` | Minimum ELARA version required |
| `provides` | list | No | `[]` | Named capabilities/tools the skill provides |
| `tags` | list | No | `[]` | Free-form tags |

## Notes

- The YAML frontmatter must be the **first thing** in the file, delimited by `---` on its own line.
- The parser extracts only the fields above; any extra YAML keys are preserved but ignored by the engine.
- Linked assets (scripts, references, templates) are copied alongside SKILL.md and referenced by relative path in the body.
- Linked file references use backticks with a colon + bracket list:
  - `` `scripts/fetch_transcript.py` ``
  - `` `references/api-endpoints.md` ``
  - `` `templates/pr-body.md` ``

## Engine Integration

The ELARA `SkillRegistry` discovers skills by scanning for `SKILL.md` files. It parses the YAML frontmatter with `yaml.safe_load` and constructs a `SkillManifest`. The optional `skill.py` module is loaded dynamically via `importlib` and hooks (`execute`, `on_load`, `on_unload`) are registered with the `SkillExecutor`.
