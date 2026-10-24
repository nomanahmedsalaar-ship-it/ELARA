"""Bio package for ELARA — the digital organism.

ELARA Colony Cells:
- Nucleus: Core identity + cell registry
- Cytoplasm: Morphogenesis + energy management  
- Sentinel: Immune system + communication bus
- Executor: Task execution engine
- Hippocampus: Layered memory management
- Cortex: Master orchestration
- Sensory: Voice/perception input
- Scout: Browser/research agent
- Artisan: Code generation
- Quality: Testing/validation
- Limb: Device management
"""

from elara.bio.cell import (
    BioCell,
    CellKind,
    CellRegistry,
    CellState,
    get_capabilities_for_cell_kind,
    get_cell_kinds_for_capability,
)
from elara.bio.organelle import (
    CommunicationOrganelle,
    ImmuneOrganelle,
    MemoryOrganelle,
    Organelle,
    ProcessingOrganelle,
)

__all__ = [
    # Core
    "BioCell",
    "CellKind",
    "CellRegistry",
    "CellState",
    "Organelle",
    # Organelle types
    "MemoryOrganelle",
    "ProcessingOrganelle",
    "CommunicationOrganelle",
    "ImmuneOrganelle",
]
