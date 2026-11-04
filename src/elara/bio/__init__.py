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
- Limb: Device management / Motor action execution
- Creator: YouTube/content creation
"""

from elara.bio.artisan import (
    ArtisanCell,
    CodeOrganelle,
    CodeOrganelleState,
    TDDCycle,
    TDDPhase,
)
from elara.bio.cell import (
    BioCell,
    CellKind,
    CellRegistry,
    CellState,
    get_capabilities_for_cell_kind,
    get_cell_kinds_for_capability,
)
from elara.bio.hippocampus import HippocampusCell, MemoryQueryResult
from elara.bio.organelle import (
    CommunicationOrganelle,
    ImmuneOrganelle,
    MemoryOrganelle,
    Organelle,
    ProcessingOrganelle,
)
from elara.memory import MemoryLayer
from elara.bio.scout import (
    BrowserOrganelle,
    ResearchReport,
    ScoutCell,
    WebSearchOrganelle,
)
from elara.bio.cortex import (
    CortexCell,
    PlanningOrganelle,
    SubTask,
    Workflow,
    WorkflowState,
    infer_capability,
    split_subtasks,
)
from elara.bio.sensory import (
    DEFAULT_VOICE,
    NucleusOrganelle,
    SensoryCell,
    STTOrganelle,
    TTSAganelle,
    VOICES,
    VoiceSession,
    load_voice_server_module,
    register_sensory_with_orchestrator,
    sentence_chunks,
    transcribe,
    tts_stream_chunks,
)
from elara.bio.motor import (
    ActionOrganelle,
    ActionRecord,
    ConsentOrganelle,
    MotorCell,
    MotorNucleusOrganelle,
    register_motor_with_orchestrator,
)
from elara.bio.quality import (
    AnalysisOrganelle,
    AnalysisResult,
    QualityCell,
    QualityNucleusOrganelle,
    register_quality_with_orchestrator,
    ReviewOrganelle,
    ReviewResult,
    TestOrganelle,
    TestResult,
    VerificationOrganelle,
    VerificationResult,
)
from elara.bio.youtube import (
    AnalyticsData,
    PrivacyStatus,
    ScheduledVideo,
    UploadProgress,
    UploadStatus,
    VideoMetadata,
    YouTubeAPIError,
    YouTubeCell,
    YouTubeOrganelle,
)

__all__ = [
    # Core
    "BioCell",
    "CellKind",
    "CellRegistry",
    "CellState",
    "Organelle",
    "MemoryLayer",
    # Artisan (coding cell)
    "ArtisanCell",
    "CodeOrganelle",
    "CodeOrganelleState",
    "TDDCycle",
    "TDDPhase",
    # Hippocampus cell
    "HippocampusCell",
    "MemoryQueryResult",
    # Organelle types
    "MemoryOrganelle",
    "ProcessingOrganelle",
    "CommunicationOrganelle",
    "ImmuneOrganelle",
    # Scout (research cell)
    "ScoutCell",
    "BrowserOrganelle",
    "WebSearchOrganelle",
    "ResearchReport",
    # Cortex (master orchestration)
    "CortexCell",
    "PlanningOrganelle",
    "SubTask",
    "Workflow",
    "WorkflowState",
    "infer_capability",
    "split_subtasks",
    # Sensory (voice/perception)
    "SensoryCell",
    "STTOrganelle",
    "TTSAganelle",
    "NucleusOrganelle",
    "VoiceSession",
    "VOICES",
    "DEFAULT_VOICE",
    "load_voice_server_module",
    "register_sensory_with_orchestrator",
    "transcribe",
    "tts_stream_chunks",
    "sentence_chunks",
    # Motor (action execution with consent gate)
    "MotorCell",
    "ActionOrganelle",
    "ActionRecord",
    "ConsentOrganelle",
    "MotorNucleusOrganelle",
    "register_motor_with_orchestrator",
    # Quality (testing/validation)
    "QualityCell",
    "TestOrganelle",
    "TestResult",
    "AnalysisOrganelle",
    "AnalysisResult",
    "ReviewOrganelle",
    "ReviewResult",
    "VerificationOrganelle",
    "VerificationResult",
    "QualityNucleusOrganelle",
    "register_quality_with_orchestrator",
    # YouTube/creator
    "YouTubeCell",
    "YouTubeOrganelle",
    "YouTubeAPIError",
    "UploadStatus",
    "PrivacyStatus",
    "VideoMetadata",
    "UploadProgress",
    "AnalyticsData",
    "ScheduledVideo",
]
