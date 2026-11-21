"""
Help & Documentation API routes for ELARA.

Provides endpoints for the Web UI Help Center:
- GET /api/help/docs - Get documentation tree structure
- GET /api/help/search - Search documentation
- GET /api/help/commands - Get command reference
- GET /api/help/guide - Get guide sections (getting-started, commands, guides, faq)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

# Documentation directory
DOCS_DIR = Path(__file__).parent.parent.parent.parent / "docs"


def _parse_markdown_file(filepath: Path) -> dict[str, Any]:
    """Parse a markdown file and extract structure."""
    content = filepath.read_text(encoding="utf-8")
    lines = content.splitlines()

    # Extract title (first # heading)
    title = filepath.stem.replace("-", " ").title()
    for line in lines:
        if line.startswith("# "):
            title = line[2:].strip()
            break

    # Extract sections (## headings)
    sections = []
    current_section = None
    for i, line in enumerate(lines):
        if line.startswith("## "):
            if current_section:
                sections.append(current_section)
            current_section = {
                "id": re.sub(r"[^a-z0-9]+", "-", line[3:].strip().lower()).strip("-"),
                "title": line[3:].strip(),
                "level": 2,
                "content": [],
            }
        elif line.startswith("### ") and current_section:
            current_section["content"].append({
                "type": "subsection",
                "title": line[4:].strip(),
            })
        elif current_section and line.strip() and not line.startswith("#"):
            # Add paragraph content
            if current_section["content"] and current_section["content"][-1].get("type") == "text":
                current_section["content"][-1]["text"] += " " + line.strip()
            else:
                current_section["content"].append({
                    "type": "text",
                    "text": line.strip(),
                })

    if current_section:
        sections.append(current_section)

    return {
        "id": filepath.stem,
        "title": title,
        "path": filepath.name,
        "sections": sections,
        "raw_content": content,
    }


def _build_docs_tree() -> list[dict[str, Any]]:
    """Build the documentation tree structure from markdown files."""
    docs = []

    # Order of documentation files (main sections first)
    doc_order = [
        ("installation.md", "Installation & Setup", "installation", 1),
        ("onboarding.md", "First-Time Onboarding", "onboarding", 2),
        ("features.md", "Features & Capabilities", "features", 3),
        ("commands.md", "Command Reference", "commands", 4),
        ("agents.md", "Agents & Orchestration", "agents", 5),
        ("memory.md", "Memory System", "memory", 6),
        ("integrations.md", "Integrations & Tools", "integrations", 7),
        ("voice.md", "Voice Interaction", "voice", 8),
        ("security.md", "Security & Permissions", "security", 9),
        ("troubleshooting.md", "Troubleshooting & FAQ", "troubleshooting", 10),
        ("updates.md", "Updates & Configuration", "updates", 11),
        ("voice.md", "Voice Interaction", "voice", 12),
        # Legal docs
        ("terms.md", "Terms of Service", "terms", 13),
        ("privacy.md", "Privacy Policy", "privacy", 14),
        ("data-handling.md", "Data Handling & Retention", "data-handling", 15),
        ("permissions.md", "Permissions & Consent", "permissions", 16),
    ]

    for filename, display_title, section_id, order in doc_order:
        filepath = DOCS_DIR / filename
        if filepath.exists():
            parsed = _parse_markdown_file(filepath)
            doc = {
                "id": section_id,
                "title": display_title,
                "parent_id": None,
                "level": 1,
                "order": order,
                "filename": filename,
                "badge": None,
            }
            docs.append(doc)

            # Add subsections as children
            for section in parsed.get("sections", []):
                subsection = {
                    "id": f"{section_id}-{section['id']}",
                    "title": section["title"],
                    "parent_id": section_id,
                    "level": 2,
                    "order": order,
                    "filename": filename,
                }
                docs.append(subsection)

    return docs


def _search_docs(query: str, limit: int = 20) -> list[dict[str, Any]]:
    """Search documentation content."""
    query_lower = query.lower()
    results = []

    for filepath in DOCS_DIR.glob("*.md"):
        try:
            content = filepath.read_text(encoding="utf-8")
        except Exception:
            continue

        # Find matching lines
        lines = content.splitlines()
        matches = []
        for i, line in enumerate(lines):
            if query_lower in line.lower():
                # Get context (2 lines before and after)
                start = max(0, i - 2)
                end = min(len(lines), i + 3)
                context = "\n".join(lines[start:end])
                matches.append({
                    "line": i + 1,
                    "context": context,
                })

        if matches:
            # Use first match as snippet
            snippet = matches[0]["context"][:300]
            results.append({
                "id": filepath.stem,
                "title": filepath.stem.replace("-", " ").title(),
                "filename": filepath.name,
                "snippet": snippet,
                "matches": len(matches),
                "score": len(matches),  # Simple scoring
            })

    # Sort by score descending
    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]


def _get_commands_reference() -> list[dict[str, Any]]:
    """Get the CLI command reference from the command registry."""
    # This mirrors the COMMAND_REGISTRY in cli/main.py
    commands = [
        {
            "name": "status",
            "description": "Show server and service status",
            "category": "System",
            "arguments": "--json",
        },
        {
            "name": "doctor",
            "description": "Run dependency and system health checks",
            "category": "System",
            "arguments": "--fix, --json",
        },
        {
            "name": "tools",
            "description": "List, enable, disable tools",
            "category": "Tools",
            "arguments": "list|enable|disable|info [--json]",
        },
        {
            "name": "agents",
            "description": "List, start, stop agents",
            "category": "Agents",
            "arguments": "list|start|stop|logs [--json]",
        },
        {
            "name": "config",
            "description": "Get/set configuration",
            "category": "Configuration",
            "arguments": "get|set|show|reset|providers|path [--json]",
        },
        {
            "name": "update",
            "description": "Check and apply updates",
            "category": "Maintenance",
            "arguments": "--check, --channel, --version",
        },
        {
            "name": "rollback",
            "description": "Roll back to previous version",
            "category": "Maintenance",
            "arguments": "to|list [--json]",
        },
        {
            "name": "repair",
            "description": "Diagnose and fix installation issues",
            "category": "Maintenance",
            "arguments": "--fix",
        },
        {
            "name": "uninstall",
            "description": "Remove ELARA",
            "category": "Maintenance",
            "arguments": "--force, --keep-data, --keep-config",
        },
        {
            "name": "admin",
            "description": "Admin bootstrap — create the first admin (first run)",
            "category": "Admin",
            "arguments": "create",
        },
        {
            "name": "onboard",
            "description": "Launch and manage first-run wizard",
            "category": "Setup",
            "arguments": "",
        },
        {
            "name": "start",
            "description": "Start the server",
            "category": "Server",
            "arguments": "",
        },
        {
            "name": "stop",
            "description": "Stop the server",
            "category": "Server",
            "arguments": "",
        },
        {
            "name": "restart",
            "description": "Restart the server",
            "category": "Server",
            "arguments": "",
        },
        {
            "name": "logs",
            "description": "Tail server logs",
            "category": "Server",
            "arguments": "--follow, --agent",
        },
        {
            "name": "version",
            "description": "Print version info",
            "category": "System",
            "arguments": "",
        },
        {
            "name": "help",
            "description": "Show help for a command",
            "category": "Help",
            "arguments": "[command]",
        },
    ]
    return commands


def _get_guide_section(section: str) -> dict[str, Any]:
    """Get a specific guide section."""
    guides = {
        "getting-started": {
            "title": "Getting Started with ELARA",
            "summary": "Quick start guide for new ELARA users.",
            "body": "ELARA is your Personal AI Operating Layer. This guide will help you get up and running quickly.",
            "steps": [
                "Install ELARA using the one-command installer: `curl -fsSL https://get.elara.ai | bash`",
                "Run `elara start` to start the server",
                "Open http://127.0.0.1:8000/ui/ in your browser",
                "Complete the onboarding wizard at http://127.0.0.1:8000/onboarding/",
                "Start chatting with ELARA!",
            ],
            "notes": "For WhatsApp integration, scan the QR code shown during onboarding or run `elara onboard`.",
        },
        "commands": {
            "title": "Command Reference Guide",
            "summary": "Complete reference for all CLI and chat commands.",
            "body": "ELARA provides two command interfaces: the CLI (`elara` command) and WhatsApp chat commands (starting with `/`).",
            "steps": [
                "CLI: Run `elara --help` to see all commands",
                "CLI: Run `elara <command> --help` for command-specific help",
                "CLI: Run `elara help <command>` for interactive help",
                "WhatsApp: Send `/help` to see all chat commands",
                "WhatsApp: Send `/commands` for detailed reference",
            ],
        },
        "guides": {
            "title": "Guides & Tutorials",
            "summary": "Step-by-step tutorials for common tasks.",
            "body": "Learn how to use ELARA's features effectively.",
            "steps": [
                "Configure AI providers: `elara config providers`",
                "Set up memory: Automatic (enabled by default)",
                "Use tools: ELARA has file, web, terminal, and browser tools",
                "Create agents: `elara agents start <name>`",
                "Voice interaction: Use the microphone in the UI or send voice messages on WhatsApp",
            ],
        },
        "faq": {
            "title": "Frequently Asked Questions",
            "summary": "Common questions and answers.",
            "body": "Quick answers to common ELARA questions.",
            "steps": [
                "Q: How do I reset my configuration? A: Run `elara config reset --confirm`",
                "Q: How do I update ELARA? A: Run `elara update`",
                "Q: Where is my data stored? A: In `~/.elara/data/` (configurable via ELARA_DATA_DIR)",
                "Q: Can I use ELARA offline? A: Yes, with local providers like Ollama",
                "Q: How do I backup my data? A: Copy the `~/.elara/data/` directory",
            ],
        },
    }

    return guides.get(section, {"title": "Not Found", "summary": f"Guide section '{section}' not found."})


def register_help_routes(app: APIRouter) -> None:
    """Register help & documentation API routes."""

    @app.get("/api/help/docs")
    async def get_docs() -> JSONResponse:
        """Get the documentation tree structure."""
        docs = _build_docs_tree()
        return JSONResponse(docs)

    @app.get("/api/help/search")
    async def search_docs(
        q: str = Query(..., description="Search query"),
        limit: int = Query(20, ge=1, le=100, description="Max results"),
    ) -> JSONResponse:
        """Search documentation."""
        results = _search_docs(q, limit)
        return JSONResponse(results)

    @app.get("/api/help/commands")
    async def get_commands() -> JSONResponse:
        """Get command reference."""
        commands = _get_commands_reference()
        return JSONResponse(commands)

    @app.get("/api/help/guide")
    async def get_guide(
        section: str = Query("getting-started", description="Guide section"),
    ) -> JSONResponse:
        """Get a guide section."""
        guide = _get_guide_section(section)
        return JSONResponse(guide)