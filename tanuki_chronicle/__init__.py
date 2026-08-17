"""
TANUKI Chronicle (知識と仮説の世界樹システム)

Core data plane, event logging infrastructure, hypothesis world tree,
deterministic/live replay engine, and REST/SSE dashboard for multi-agent systems.
"""

from .models import (
    EventStatus,
    EventType,
    ToolCallPayload,
    WorldTreeContext,
    TanukiChronicleEvent,
    ArtifactNode,
    ExecutionTrace,
    BranchStatus,
    ReplayMode,
    ReplayStatus,
    CausalDiffRecord,
    HypothesisBranch,
    ReplaySession,
    BranchMergeRecord,
    CausalDiffResponse,
    CyclicCausalityException,
    BranchNotFoundException,
)
from .cas import CASStore
from .storage import (
    StorageBackend,
    JsonlStorageBackend,
    SqliteStorageBackend,
    DualStorageBackend,
    get_storage,
)
from .logger import (
    ChronicleLogger,
    ToolTraceContext,
    get_current_logger,
    set_current_logger,
)
from .trace import TraceAnalyzer
from .branch import BranchManager
from .replay import ReplayEngine
from .server import ChronicleServer

__version__ = "0.2.0"

__all__ = [
    "EventStatus",
    "EventType",
    "ToolCallPayload",
    "WorldTreeContext",
    "TanukiChronicleEvent",
    "ArtifactNode",
    "ExecutionTrace",
    "BranchStatus",
    "ReplayMode",
    "ReplayStatus",
    "CausalDiffRecord",
    "HypothesisBranch",
    "ReplaySession",
    "BranchMergeRecord",
    "CausalDiffResponse",
    "CyclicCausalityException",
    "BranchNotFoundException",
    "CASStore",
    "StorageBackend",
    "JsonlStorageBackend",
    "SqliteStorageBackend",
    "DualStorageBackend",
    "get_storage",
    "ChronicleLogger",
    "ToolTraceContext",
    "get_current_logger",
    "set_current_logger",
    "TraceAnalyzer",
    "BranchManager",
    "ReplayEngine",
    "ChronicleServer",
]
