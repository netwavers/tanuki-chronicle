"""
TANUKI Chronicle (知識と仮説の世界樹システム)

Core data plane and event logging infrastructure for multi-agent workflows,
causal DAG traces, and Merkle artifact lineage.
"""

from .models import (
    EventStatus,
    EventType,
    ToolCallPayload,
    WorldTreeContext,
    TanukiChronicleEvent,
    ArtifactNode,
    ArtifactLineageNode,
    ExecutionTrace,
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
    NoOpToolTraceContext,
    ChronicleRunContext,
    chronicle_run,
    trace_tool,
    record_artifact,
    record_decision,
    record_failure,
    stage_transition,
    agent_invoked,
    get_current_logger,
    set_current_logger,
)
from .trace import TraceAnalyzer
from .tree import ChronicleTree
from .vault import VaultExporter, generate_tanuki_hash
from .server import ChronicleServer, ChronicleAPIHandler, create_fastapi_app
from .graph_protocol import WorldTreeGraphBuilder

__version__ = "0.1.0"


__all__ = [
    "EventStatus",
    "EventType",
    "ToolCallPayload",
    "WorldTreeContext",
    "TanukiChronicleEvent",
    "ArtifactNode",
    "ArtifactLineageNode",
    "ExecutionTrace",
    "CASStore",
    "StorageBackend",
    "JsonlStorageBackend",
    "SqliteStorageBackend",
    "DualStorageBackend",
    "get_storage",
    "ChronicleLogger",
    "ToolTraceContext",
    "NoOpToolTraceContext",
    "ChronicleRunContext",
    "chronicle_run",
    "trace_tool",
    "record_artifact",
    "record_decision",
    "record_failure",
    "stage_transition",
    "agent_invoked",
    "get_current_logger",
    "set_current_logger",
    "TraceAnalyzer",
    "ChronicleTree",
    "VaultExporter",
    "generate_tanuki_hash",
    "ChronicleServer",
    "ChronicleAPIHandler",
    "create_fastapi_app",
    "WorldTreeGraphBuilder",
]


