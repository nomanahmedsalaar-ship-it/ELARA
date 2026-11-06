"""Contracts package: structural interfaces for the Core Intelligence & Orchestration layer.

Per the ELARA target architecture, all cross-module communication goes through
these interfaces. A module implements a contract by providing the methods
listed here; modules never import each other's internals.

This package is dependency-free so any module can import it.
"""

from __future__ import annotations

from elara.contracts.interface import Interface  # noqa: E402
from elara.contracts.model_contracts import (  # noqa: E402
    IBrainProvider,
    IModelRouter,
)
from elara.contracts.agent_contracts import (  # noqa: E402
    IAgent,
    IAgentRegistry,
    IAgentRuntime,
    AgentStatus,
)
from elara.contracts.execution_contracts import (  # noqa: E402
    IExecutionBridge,
    IExecutionPlanner,
    IExecutionService,
    IToolSafetyPolicy,
)
from elara.contracts.memory_contracts import (  # noqa: E402
    IMemoryRetriever,
    IMemoryStore,
    IMemoryWriter,
    MemoryLayer,
    MemoryPriority,
)
from elara.contracts.tool_contracts import (  # noqa: E402
    IApprovalManager,
    ITool,
    IToolExecutor,
    IToolRegistry,
    IToolSafetyPolicy,
    ToolCategory,
)
from elara.contracts.skill_contracts import (  # noqa: E402
    ISkillsEngine,
    ISkillRegistry,
)
from elara.contracts.session_contracts import (  # noqa: E402
    ISessionManager,
    ISessionStore,
)

__all__ = [
    "Interface",
    "IAgent",
    "IAgentRegistry",
    "IAgentRuntime",
    "AgentStatus",
    "ITool",
    "IToolRegistry",
    "IToolExecutor",
    "IApprovalManager",
    "IExecutionPlanner",
    "IExecutionService",
    "IExecutionBridge",
    "IToolSafetyPolicy",
    "ToolCategory",
    "IModelRouter",
    "IBrainProvider",
    "IMemoryStore",
    "IMemoryRetriever",
    "IMemoryWriter",
    "MemoryLayer",
    "MemoryPriority",
    "ISkillsEngine",
    "ISkillRegistry",
    "ISessionManager",
    "ISessionStore",
]
