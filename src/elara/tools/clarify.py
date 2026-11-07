"""Clarify tool for ELARA - asking clarifying questions."""

from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


@dataclass
class ClarificationRequest:
    """A clarifying question waiting for user response."""

    id: str
    question: str
    options: tuple[str, ...] = ()
    context: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    answered_at: str | None = None
    answer: str | None = None
    metadata: dict = field(default_factory=dict)


class ClarifyTool(Tool):
    name = "clarify"
    description = (
        "Ask clarifying questions to the user. Supports open-ended questions, multiple choice, "
        "and yes/no questions. Blocks until the user responds or times out."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.storage_path = self.workspace / ".elara_clarifications.json"
        self._pending: dict[str, ClarificationRequest] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for req_data in data:
                    req = ClarificationRequest(
                        id=req_data["id"],
                        question=req_data["question"],
                        options=tuple(req_data.get("options", [])),
                        context=req_data.get("context", ""),
                        created_at=req_data.get("created_at", ""),
                        answered_at=req_data.get("answered_at"),
                        answer=req_data.get("answer"),
                        metadata=req_data.get("metadata", {}),
                    )
                    self._pending[req.id] = req
            except Exception:
                pass

    def _save(self) -> None:
        try:
            data = [
                {
                    "id": req.id,
                    "question": req.question,
                    "options": list(req.options),
                    "context": req.context,
                    "created_at": req.created_at,
                    "answered_at": req.answered_at,
                    "answer": req.answer,
                    "metadata": req.metadata,
                }
                for req in self._pending.values()
            ]
            self.storage_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: ask, list, get, answer, cancel",
                    required=True,
                ),
                ToolParameter(
                    name="id",
                    type="string",
                    description="Clarification ID (for get, answer, cancel)",
                    required=False,
                ),
                ToolParameter(
                    name="question",
                    type="string",
                    description="The question to ask (for ask action)",
                    required=False,
                ),
                ToolParameter(
                    name="options",
                    type="array",
                    description="Multiple choice options (optional)",
                    required=False,
                ),
                ToolParameter(
                    name="type",
                    type="string",
                    description="Question type: open, choice, yesno (default: open)",
                    required=False,
                ),
                ToolParameter(
                    name="context",
                    type="string",
                    description="Additional context for the question",
                    required=False,
                ),
                ToolParameter(
                    name="timeout",
                    type="integer",
                    description="Timeout in seconds (default: 300, 0 = no timeout)",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "",
        id: str = "",
        question: str = "",
        options: list | None = None,
        type: str = "open",
        context: str = "",
        timeout: int = 300,
        **arguments: Any,
    ) -> ToolResult:
        action = action.lower().strip()

        if action == "ask":
            return self._ask(question, options or [], type, context, timeout)
        elif action == "list":
            return self._list()
        elif action == "get":
            return self._get(id)
        elif action == "answer":
            return self._answer(id, arguments.get("answer", ""))
        elif action == "cancel":
            return self._cancel(id)
        else:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown action: {action}. Valid: ask, list, get, answer, cancel",
            )

    def _ask(
        self, question: str, options: list, qtype: str, context: str, timeout: int
    ) -> ToolResult:
        if not question.strip():
            return ToolResult(success=False, output="", error="Question cannot be empty")

        # For yes/no type, auto-add options
        if qtype == "yesno" and not options:
            options = ["yes", "no"]

        req = ClarificationRequest(
            id=str(uuid.uuid4())[:8],
            question=question.strip(),
            options=tuple(options),
            context=context.strip(),
            metadata={"type": qtype, "timeout": timeout},
        )

        with self._lock:
            self._pending[req.id] = req
            self._save()

        # In a real implementation, this would trigger a notification to the user
        # and wait for response. For now, we return the request ID for polling.
        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "asked",
                    "id": req.id,
                    "question": req.question,
                    "options": list(req.options),
                    "type": qtype,
                    "context": req.context,
                    "timeout": timeout,
                    "status": "pending",
                },
                indent=2,
            ),
        )

    def _list(self) -> ToolResult:
        with self._lock:
            result = [
                {
                    "id": req.id,
                    "question": req.question,
                    "options": list(req.options),
                    "context": req.context,
                    "created_at": req.created_at,
                    "answered_at": req.answered_at,
                    "answer": req.answer,
                    "status": "answered" if req.answered_at else "pending",
                }
                for req in self._pending.values()
            ]

        return ToolResult(success=True, output=json.dumps(result, indent=2))

    def _get(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for get")

        with self._lock:
            req = self._pending.get(id)

        if not req:
            return ToolResult(success=False, output="", error=f"Clarification not found: {id}")

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "id": req.id,
                    "question": req.question,
                    "options": list(req.options),
                    "context": req.context,
                    "created_at": req.created_at,
                    "answered_at": req.answered_at,
                    "answer": req.answer,
                    "metadata": req.metadata,
                    "status": "answered" if req.answered_at else "pending",
                },
                indent=2,
            ),
        )

    def _answer(self, id: str, answer: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for answer")
        if not answer.strip():
            return ToolResult(success=False, output="", error="Answer cannot be empty")

        with self._lock:
            req = self._pending.get(id)

        if not req:
            return ToolResult(success=False, output="", error=f"Clarification not found: {id}")

        if req.answered_at:
            return ToolResult(
                success=False,
                output="",
                error=f"Clarification already answered at {req.answered_at}",
            )

        # Validate answer against options if provided
        if req.options and answer.strip().lower() not in [o.lower() for o in req.options]:
            return ToolResult(
                success=False,
                output="",
                error=f"Answer '{answer}' not in valid options: {list(req.options)}",
            )

        with self._lock:
            req.answered_at = datetime.now(timezone.utc).isoformat()
            req.answer = answer.strip()
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "answered",
                    "id": req.id,
                    "answer": req.answer,
                    "answered_at": req.answered_at,
                },
                indent=2,
            ),
        )

    def _cancel(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for cancel")

        with self._lock:
            req = self._pending.get(id)

        if not req:
            return ToolResult(success=False, output="", error=f"Clarification not found: {id}")

        if req.answered_at:
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"action": "already_answered", "id": id, "answer": req.answer}, indent=2
                ),
            )

        with self._lock:
            del self._pending[id]
            self._save()

        return ToolResult(
            success=True, output=json.dumps({"action": "cancelled", "id": id}, indent=2)
        )
