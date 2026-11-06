"""Skills and Sessions tools for ELARA."""

from __future__ import annotations

import json
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema

# Use module-level singletons
from elara.skills.engine import get_skills_engine
from elara.sessions.manager import get_session_manager


# -------------------------------------------------------------------------
# Skills Tools
# -------------------------------------------------------------------------


class SkillsListTool(Tool):
    name = "skills_list"
    description = "List all available skills (installed and builtin)."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="loaded_only",
                    type="boolean",
                    description="Only show currently loaded skills",
                    required=False,
                ),
                ToolParameter(
                    name="include_builtin",
                    type="boolean",
                    description="Include built-in skills",
                    required=False,
                ),
            ),
        )

    def execute(self, loaded_only: bool = False, include_builtin: bool = True, **arguments: Any) -> ToolResult:
        try:
            engine = get_skills_engine()
            if loaded_only:
                skills = engine.list_loaded()
            else:
                skills = engine.list_all()

            result = []
            for skill in skills:
                if not include_builtin:
                    # Check if skill is from builtin dir
                    source = skill.manifest.source_path
                    if "skills_builtin" in source:
                        continue
                result.append({
                    "id": skill.unique_id,
                    "name": skill.name,
                    "version": skill.version,
                    "description": skill.manifest.description,
                    "state": skill.state.value,
                    "loaded_at": skill.loaded_at.isoformat() if skill.loaded_at else None,
                    "dependencies": skill.manifest.dependencies,
                    "tags": skill.manifest.tags,
                })

            return ToolResult(
                success=True,
                output=json.dumps(result, indent=2),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=str(exc))


class SkillViewTool(Tool):
    name = "skill_view"
    description = "View detailed information about a specific skill."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="skill_id",
                    type="string",
                    description="Skill name or unique_id (name@version)",
                    required=True,
                ),
            ),
        )

    def execute(self, skill_id: str = "", **arguments: Any) -> ToolResult:
        if not skill_id.strip():
            return ToolResult(success=False, output="", error="skill_id cannot be empty")

        try:
            engine = get_skills_engine()
            skill = engine.get_skill(skill_id)
            if not skill:
                return ToolResult(success=False, output="", error=f"Skill not found: {skill_id}")

            manifest = skill.manifest
            output = {
                "id": skill.unique_id,
                "name": skill.name,
                "version": skill.version,
                "description": manifest.description,
                "author": manifest.author,
                "license": manifest.license,
                "category": manifest.category,
                "dependencies": manifest.dependencies,
                "min_elara_version": manifest.min_elara_version,
                "provides": manifest.provides,
                "tags": manifest.tags,
                "state": skill.state.value,
                "loaded_at": skill.loaded_at.isoformat() if skill.loaded_at else None,
                "error": skill.error,
                "source_path": manifest.source_path,
                "body_preview": manifest.body[:500] + "..." if len(manifest.body) > 500 else manifest.body,
            }

            return ToolResult(
                success=True,
                output=json.dumps(output, indent=2),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=str(exc))


class SkillManageTool(Tool):
    name = "skill_manage"
    description = "Install, load, unload, reload, or uninstall a skill."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action to perform: install, load, unload, reload, uninstall",
                    required=True,
                ),
                ToolParameter(
                    name="skill_id",
                    type="string",
                    description="Skill name/ID (for load/unload/reload/uninstall) or source path (for install)",
                    required=True,
                ),
                ToolParameter(
                    name="overwrite",
                    type="boolean",
                    description="For install: overwrite existing skill",
                    required=False,
                ),
                ToolParameter(
                    name="force",
                    type="boolean",
                    description="For unload/uninstall: force even if dependents exist",
                    required=False,
                ),
            ),
        )

    def execute(
        self, action: str = "", skill_id: str = "", overwrite: bool = False, force: bool = False, **arguments: Any
    ) -> ToolResult:
        if not action.strip():
            return ToolResult(success=False, output="", error="action cannot be empty")
        if not skill_id.strip():
            return ToolResult(success=False, output="", error="skill_id cannot be empty")

        try:
            engine = get_skills_engine()
            action = action.lower().strip()

            if action == "install":
                manifest = engine.install_skill(skill_id, overwrite=overwrite)
                return ToolResult(
                    success=True,
                    output=json.dumps({
                        "action": "installed",
                        "skill": manifest.unique_id,
                        "message": f"Skill '{manifest.name}' installed successfully",
                    }, indent=2),
                )

            elif action == "load":
                skill = engine.load_skill(skill_id)
                return ToolResult(
                    success=True,
                    output=json.dumps({
                        "action": "loaded",
                        "skill": skill.unique_id,
                        "message": f"Skill '{skill.name}' loaded successfully",
                    }, indent=2),
                )

            elif action == "unload":
                success = engine.unload_skill(skill_id, force=force)
                if success:
                    return ToolResult(
                        success=True,
                        output=json.dumps({
                            "action": "unloaded",
                            "skill": skill_id,
                            "message": f"Skill '{skill_id}' unloaded successfully",
                        }, indent=2),
                    )
                else:
                    return ToolResult(success=False, output="", error=f"Skill not loaded or not found: {skill_id}")

            elif action == "reload":
                skill = engine.reload_skill(skill_id)
                return ToolResult(
                    success=True,
                    output=json.dumps({
                        "action": "reloaded",
                        "skill": skill.unique_id,
                        "message": f"Skill '{skill.name}' reloaded successfully",
                    }, indent=2),
                )

            elif action == "uninstall":
                success = engine.uninstall_skill(skill_id)
                if success:
                    return ToolResult(
                        success=True,
                        output=json.dumps({
                            "action": "uninstalled",
                            "skill": skill_id,
                            "message": f"Skill '{skill_id}' uninstalled successfully",
                        }, indent=2),
                    )
                else:
                    return ToolResult(success=False, output="", error=f"Skill not found or cannot uninstall: {skill_id}")

            else:
                return ToolResult(success=False, output="", error=f"Unknown action: {action}. Valid: install, load, unload, reload, uninstall")

        except Exception as exc:
            return ToolResult(success=False, output="", error=str(exc))


# -------------------------------------------------------------------------
# Sessions Tools
# -------------------------------------------------------------------------


class SessionSearchTool(Tool):
    name = "session_search"
    description = "Search conversation sessions by content (full-text) or list recent sessions."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="query",
                    type="string",
                    description="Search query (optional). If empty, lists recent sessions.",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Limit search to a specific session",
                    required=False,
                ),
                ToolParameter(
                    name="limit",
                    type="integer",
                    description="Maximum results to return",
                    required=False,
                ),
                ToolParameter(
                    name="mode",
                    type="string",
                    description="Search mode: 'messages' (full-text), 'sessions' (session summaries), 'list' (recent)",
                    required=False,
                ),
            ),
        )

    def execute(
        self, query: str = "", session_id: str = "", limit: int = 20, mode: str = "messages", **arguments: Any
    ) -> ToolResult:
        try:
            manager = get_session_manager()
            mode = mode.lower().strip()

            if mode == "list" or not query.strip():
                sessions = manager.list_sessions(limit=limit)
                result = [s.__dict__ for s in sessions]
                return ToolResult(success=True, output=json.dumps(result, indent=2))

            if mode == "sessions":
                results = manager.search_sessions(query, limit=limit)
                return ToolResult(success=True, output=json.dumps(results, indent=2))

            # Default: messages search
            results = manager.search_messages(query, session_id=session_id or None, limit=limit)
            return ToolResult(success=True, output=json.dumps(results, indent=2))

        except Exception as exc:
            return ToolResult(success=False, output="", error=str(exc))


class SessionManageTool(Tool):
    name = "session_manage"
    description = "Create, resume, pause, end, archive, or delete a session."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: create, resume, pause, end, archive, delete, current",
                    required=True,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Session ID (required for resume, pause, end, archive, delete)",
                    required=False,
                ),
                ToolParameter(
                    name="title",
                    type="string",
                    description="Title for new session (create action)",
                    required=False,
                ),
                ToolParameter(
                    name="metadata",
                    type="object",
                    description="Metadata for new session (create action)",
                    required=False,
                ),
            ),
        )

    def execute(
        self, action: str = "", session_id: str = "", title: str = "", metadata: dict | None = None, **arguments: Any
    ) -> ToolResult:
        if not action.strip():
            return ToolResult(success=False, output="", error="action cannot be empty")

        try:
            manager = get_session_manager()
            action = action.lower().strip()

            if action == "create":
                session = manager.create_session(title=title, metadata=metadata or {})
                return ToolResult(
                    success=True,
                    output=json.dumps({
                        "action": "created",
                        "session_id": session.id,
                        "title": session.title,
                        "message": f"Session '{session.title}' created",
                    }, indent=2),
                )

            elif action == "current":
                current = manager.get_current()
                if current:
                    return ToolResult(
                        success=True,
                        output=json.dumps({
                            "session_id": current.id,
                            "title": current.title,
                            "state": current.state.value,
                            "message_count": current.message_count,
                        }, indent=2),
                    )
                else:
                    return ToolResult(success=True, output=json.dumps({"session_id": None}, indent=2))

            elif action in ("resume", "pause", "end", "archive", "delete"):
                if not session_id.strip():
                    return ToolResult(success=False, output="", error=f"session_id required for {action}")

                if action == "resume":
                    session = manager.resume_session(session_id)
                    return ToolResult(
                        success=True,
                        output=json.dumps({
                            "action": "resumed",
                            "session_id": session.id,
                            "title": session.title,
                            "state": session.state.value,
                        }, indent=2),
                    )
                elif action == "pause":
                    session = manager.pause_session(session_id)
                    return ToolResult(
                        success=True,
                        output=json.dumps({
                            "action": "paused",
                            "session_id": session.id,
                            "title": session.title,
                            "state": session.state.value,
                        }, indent=2),
                    )
                elif action == "end":
                    session = manager.end_session(session_id)
                    return ToolResult(
                        success=True,
                        output=json.dumps({
                            "action": "ended",
                            "session_id": session.id,
                            "title": session.title,
                            "state": session.state.value,
                        }, indent=2),
                    )
                elif action == "archive":
                    session = manager.archive_session(session_id)
                    return ToolResult(
                        success=True,
                        output=json.dumps({
                            "action": "archived",
                            "session_id": session.id,
                            "title": session.title,
                            "state": session.state.value,
                        }, indent=2),
                    )
                elif action == "delete":
                    success = manager.delete_session(session_id)
                    if success:
                        return ToolResult(
                            success=True,
                            output=json.dumps({
                                "action": "deleted",
                                "session_id": session_id,
                                "message": "Session deleted",
                            }, indent=2),
                        )
                    else:
                        return ToolResult(success=False, output="", error="Session not found")

            else:
                return ToolResult(success=False, output="", error=f"Unknown action: {action}")

        except Exception as exc:
            return ToolResult(success=False, output="", error=str(exc))