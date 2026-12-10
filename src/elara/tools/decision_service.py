from typing import TYPE_CHECKING

from elara.tools.base import ToolResult
from elara.tools.decision import ToolDecision
from elara.tools.decision_runner import ToolDecisionRunner
from elara.tools.ollama_decision import OllamaDecisionAdapter

if TYPE_CHECKING:
    from elara.brain import BrainResponse


class ToolDecisionService:
    def __init__(
        self,
        adapter: OllamaDecisionAdapter,
        runner: ToolDecisionRunner,
    ) -> None:
        self.adapter = adapter
        self.runner = runner

    def handle(self, response: "BrainResponse") -> ToolResult | None:
        decision = self.adapter.parse(response)
        return self.runner.run(decision)

    def run_decision(
        self,
        decision: ToolDecision,
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> ToolResult | None:
        return self.runner.run(
            decision,
            user_id=user_id,
            session_id=session_id,
        )
