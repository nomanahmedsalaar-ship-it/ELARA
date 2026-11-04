from enum import Enum


class AgentStatus(str, Enum):
    CREATED = "created"
    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
