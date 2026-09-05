from dataclasses import dataclass


@dataclass(frozen=True)
class ToolApproval:
    tool_name: str
    approved: bool = False
