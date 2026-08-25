"""
TANUKI Chronicle - Graph Visualization Protocol Pydantic Models (v0.1)

Provides runtime validation, serialization, and deserialization for
the World Tree Web Dashboard, REST APIs, and SSE data streams.
"""

from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Union
import uuid
from pydantic import BaseModel, Field

try:
    from tanuki_chronicle.models import EventStatus, EventType, ToolCallPayload, WorldTreeContext
except ImportError:
    from .models import EventStatus, EventType, ToolCallPayload, WorldTreeContext


class NodeType(str, Enum):
    EVENT = "event"
    ARTIFACT = "artifact"
    STAGE = "stage"
    HYPOTHESIS_BRANCH = "hypothesis_branch"
    DECISION = "decision"
    CLUSTER = "cluster"


class EdgeType(str, Enum):
    CAUSAL = "causal"
    ARTIFACT_INPUT = "artifact_input"
    ARTIFACT_OUTPUT = "artifact_output"
    DERIVATION = "derivation"
    BRANCH_FORK = "branch_fork"
    BRANCH_MERGE = "branch_merge"


class GraphNode(BaseModel):
    id: str = Field(..., description="Unique node identifier (UUID / CAS hash / Stage ID)")
    type: NodeType = Field(..., description="Semantic node category")
    label: str = Field(..., description="Primary label displayed on canvas")
    sub_label: Optional[str] = Field(None, description="Sub-label or agent name / tool name")
    event_type: Optional[EventType] = Field(None, description="Event discriminator if node represents an event")
    status: EventStatus = Field(default=EventStatus.IN_PROGRESS, description="Execution status")
    stage_id: Union[str, int] = Field(..., description="Stage group")
    agent_id: str = Field(..., description="Executing agent ID")
    agent_name: Optional[str] = Field(None, description="Executing agent name")
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="RFC 3339 UTC timestamp"
    )
    duration_ms: Optional[float] = Field(None, ge=0, description="Execution latency in ms")
    layer: int = Field(default=0, ge=0, description="Pre-computed topological layer for O(V) Sugiyama positioning")
    depth: int = Field(default=0, ge=0, description="Causal depth from root nodes")
    cluster_id: Optional[str] = Field(None, description="Cluster grouping ID for LOD rendering")
    cas_hash: Optional[str] = Field(None, description="Content-addressed storage hash")
    input_artifact_ids: List[str] = Field(default_factory=list, description="Antecedent artifacts consumed")
    output_artifact_ids: List[str] = Field(default_factory=list, description="Descendant artifacts produced")
    tool_call: Optional[ToolCallPayload] = Field(None, description="Tool execution payload")
    world_tree: Optional[WorldTreeContext] = Field(None, description="World Tree hypothesis context")
    metrics: Dict[str, float] = Field(default_factory=dict, description="Extensible execution metrics")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Custom metadata attributes")

    class Config:
        extra = "allow"


class GraphEdge(BaseModel):
    id: str = Field(..., description="Edge identifier (${source}->${target}:${type})")
    source: str = Field(..., description="Source node ID")
    target: str = Field(..., description="Target node ID")
    type: EdgeType = Field(default=EdgeType.CAUSAL, description="Edge semantic relationship")
    weight: float = Field(default=1.0, ge=0, description="Edge weight")
    label: Optional[str] = Field(None, description="Optional edge annotation")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Edge metadata")

    class Config:
        extra = "allow"


class ClusterSummary(BaseModel):
    total_nodes: int = Field(default=0, ge=0)
    status_counts: Dict[str, int] = Field(default_factory=dict)
    duration_ms: float = Field(default=0.0, ge=0)


class GraphCluster(BaseModel):
    id: str = Field(..., description="Cluster identifier")
    label: str = Field(..., description="Display title")
    type: str = Field(..., description="Grouping criterion ('stage' | 'agent' | 'hypothesis_branch')")
    node_ids: List[str] = Field(default_factory=list, description="Node IDs in cluster")
    collapsed: bool = Field(default=False, description="Whether cluster is collapsed")
    summary: ClusterSummary = Field(default_factory=ClusterSummary, description="LOD summary")

    class Config:
        extra = "allow"


class GraphStats(BaseModel):
    total_events: int = Field(default=0, ge=0)
    total_artifacts: int = Field(default=0, ge=0)
    total_stages: int = Field(default=0, ge=0)
    total_duration_ms: float = Field(default=0.0, ge=0)
    status_distribution: Dict[str, int] = Field(default_factory=dict)
    max_depth: int = Field(default=0, ge=0)
    max_width: int = Field(default=0, ge=0)


class ViewportHint(BaseModel):
    default_focus_node_id: Optional[str] = Field(None)
    suggested_zoom: float = Field(default=1.0)


class WorldTreeGraphResponse(BaseModel):
    run_id: str = Field(..., description="Task Run ID")
    schema_version: str = Field(default="v0.1", description="Protocol schema version")
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Generation timestamp"
    )
    root_node_ids: List[str] = Field(default_factory=list, description="Entrypoint root node IDs")
    terminal_node_ids: List[str] = Field(default_factory=list, description="Terminal leaf node IDs")
    nodes: List[GraphNode] = Field(default_factory=list, description="List of graph nodes")
    edges: List[GraphEdge] = Field(default_factory=list, description="List of graph edges")
    clusters: List[GraphCluster] = Field(default_factory=list, description="Hierarchical cluster groupings")
    stats: GraphStats = Field(default_factory=GraphStats, description="Graph statistics")
    viewport_hint: Optional[ViewportHint] = Field(None, description="Recommended initial camera positioning")

    class Config:
        extra = "allow"


class TimelineSpan(BaseModel):
    span_id: str = Field(..., description="Span unique identifier")
    parent_span_id: Optional[str] = Field(None, description="Parent span identifier")
    label: str = Field(..., description="Span title")
    agent_id: str = Field(..., description="Agent ID")
    agent_name: Optional[str] = Field(None, description="Agent display name")
    stage_id: Union[str, int] = Field(..., description="Stage ID")
    start_time: str = Field(..., description="Start UTC timestamp")
    end_time: Optional[str] = Field(None, description="End UTC timestamp")
    duration_ms: Optional[float] = Field(None, ge=0, description="Span latency in ms")
    status: EventStatus = Field(default=EventStatus.SUCCESS, description="Span status")
    event_ids: List[str] = Field(default_factory=list, description="Events covered by span")


class TimelineStageGroup(BaseModel):
    stage_id: Union[str, int] = Field(..., description="Stage ID")
    label: str = Field(..., description="Stage label")
    start_time: str = Field(..., description="Start timestamp")
    end_time: Optional[str] = Field(None, description="End timestamp")
    status: EventStatus = Field(default=EventStatus.SUCCESS, description="Stage overall status")
    spans: List[TimelineSpan] = Field(default_factory=list, description="Spans in stage")


class TimelineResponse(BaseModel):
    run_id: str = Field(..., description="Task Run ID")
    schema_version: str = Field(default="v0.1", description="Protocol schema version")
    start_time: str = Field(..., description="Run start timestamp")
    end_time: Optional[str] = Field(None, description="Run end timestamp")
    stages: List[TimelineStageGroup] = Field(default_factory=list, description="Stages and spans")


class ArtifactLineageGraphResponse(BaseModel):
    target_artifact_id: str = Field(..., description="Focal artifact ID")
    schema_version: str = Field(default="v0.1", description="Protocol schema version")
    nodes: List[GraphNode] = Field(default_factory=list, description="Lineage sub-graph nodes")
    edges: List[GraphEdge] = Field(default_factory=list, description="Lineage sub-graph edges")
    ancestor_artifact_ids: List[str] = Field(default_factory=list, description="Preceding artifact IDs")
    descendant_artifact_ids: List[str] = Field(default_factory=list, description="Subsequent artifact IDs")
    causal_event_ids: List[str] = Field(default_factory=list, description="Associated event IDs")


class ArtifactContentResponse(BaseModel):
    artifact_id: str = Field(...)
    content_hash: str = Field(...)
    name: str = Field(...)
    mime_type: str = Field(default="text/markdown")
    size_bytes: int = Field(default=0)
    content_preview: Optional[str] = Field(None)
    is_truncated: bool = Field(default=False)
    total_lines: Optional[int] = Field(None)
    byte_offset: int = Field(default=0)


class SSEEventFrame(BaseModel):
    event: str = Field(..., description="SSE event type ('event_append' | 'status_update' | 'branch_fork' | 'run_complete')")
    data: Dict[str, Any] = Field(default_factory=dict, description="Event frame payload")
