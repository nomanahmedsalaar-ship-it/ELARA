from typing import TYPE_CHECKING

from elara.tools.decision import ToolDecision
from elara.tools.decision_parser import ToolDecisionParser

if TYPE_CHECKING:
    from elara.brain import BrainResponse


class ToolDecisionAdapter:
    def __init__(
        self,
        parser: ToolDecisionParser | None = None,
    ) -> None:
        self.parser = parser or ToolDecisionParser()

    def parse(self, response: "BrainResponse") -> ToolDecision:
        return self.parser.parse(response.content)
