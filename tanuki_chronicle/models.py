"""
TANUKI Chronicle - Python Pydantic Models (v0.1)

Provides runtime validation, serialization, and DAG traversal structures
for TANUKI Chronicle event logs, execution traces, and artifact lineage.
"""

from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
import json
from typing import Any, Dict, List, Optional, Union
import uuid
from pydantic import BaseModel, Field, field_validator, model_validator


class EventStatus(str, Enum):
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    FAILURE = "failure"
    RETRIED = "retried"
    SKIPPED = "skipped"
    BLOCKED = "blocked"


class EventType(str, Enum):
    TASK_INIT = "task_init"
    STAGE_TRANSITION = "stage_transition"
    AGENT_INVOKED = "agent_invoked"
    TOOL_CALL_STARTED = "tool_call_started"
    TOOL_CALL_COMPLETED = "tool_call_completed"
    ARTIFACT_CREATED = "artifact_created"
    ARTIFACT_CONSUMED = "artifact_consumed"
    ARTIFACT_UPDATED = "artifact_updated"
    REVIEW_EVALUATED = "review_evaluated"
    HYPOTHESIS_BRANCHED = "hypothesis_branched"
    BRANCH_MERGED = "branch_merged"
    FAILURE_CAPTURED = "failure_captured"
    TASK_COMPLETED = "task_completed"


class ToolCallPayload(BaseModel):
    tool_name: str = Field(..., description="Tool or action name")
    call_id: Optional[str] = Field(None, description="Unique invocation correlation ID")
    arguments: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Input parameters")
    result_summary: Optional[str] = Field(None, description="Summary or snippet of output")
    duration_ms: Optional[float] = Field(None, ge=0, description="Latency in milliseconds")
    error: Optional[str] = Field(None, description="Error message if failed")

    class Config:
        extra = "allow"


class WorldTreeContext(BaseModel):
    branch_id: Optional[str] = Field(None, description="Hypothesis branch ID")
    hypothesis_id: Optional[str] = Field(None, description="Theory identifier")
    commit_id: Optional[str] = Field(None, description="Snapshot checkpoint hash")
    parent_commit_ids: List[str] = Field(default_factory=list, description="Preceding commit hashes")
    falsification_note: Optional[str] = Field(None, description="Falsification rationale")

    class Config:
        extra = "allow"


class TanukiChronicleEvent(BaseModel):
    event_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Globally unique event identifier (UUID v4)"
    )
    run_id: str = Field(..., description="Top-level run/task ID")
    stage_id: Union[str, int] = Field(..., description="Stage name or index")
    agent_id: str = Field(..., description="Agent UUID or identifier")
    agent_name: Optional[str] = Field(None, description="Persona name of agent")
    
    # Causal DAG references
    parent_event_id: Optional[str] = Field(None, description="Backwards compatible single parent")
    parent_event_ids: List[str] = Field(default_factory=list, description="DAG antecedent event IDs")
    
    event_type: EventType = Field(..., description="Lifecycle event type")
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="ISO 8601 UTC timestamp"
    )
    
    # Artifact Lineage references
    input_artifact_id: Optional[str] = Field(None, description="Scalar alias for input artifact")
    input_artifact_ids: List[str] = Field(default_factory=list, description="List of input artifact IDs")
    output_artifact_id: Optional[str] = Field(None, description="Scalar alias for output artifact")
    output_artifact_ids: List[str] = Field(default_factory=list, description="List of output artifact IDs")
    
    tool_call: Optional[ToolCallPayload] = Field(None, description="Tool execution payload")
    status: EventStatus = Field(default=EventStatus.IN_PROGRESS, description="Execution status")
    
    world_tree: Optional[WorldTreeContext] = Field(None, description="World Tree branch metadata")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Custom extensible metadata")

    @model_validator(mode="after")
    def synchronize_compat_fields(self) -> TanukiChronicleEvent:
        # Sync parent_event_id <-> parent_event_ids
        if self.parent_event_id and self.parent_event_id not in self.parent_event_ids:
            self.parent_event_ids.insert(0, self.parent_event_id)
        elif not self.parent_event_id and self.parent_event_ids:
            self.parent_event_id = self.parent_event_ids[0]

        # Sync input_artifact_id <-> input_artifact_ids
        if self.input_artifact_id and self.input_artifact_id not in self.input_artifact_ids:
            self.input_artifact_ids.insert(0, self.input_artifact_id)
        elif not self.input_artifact_id and self.input_artifact_ids:
            self.input_artifact_id = self.input_artifact_ids[0]

        # Sync output_artifact_id <-> output_artifact_ids
        if self.output_artifact_id and self.output_artifact_id not in self.output_artifact_ids:
            self.output_artifact_ids.insert(0, self.output_artifact_id)
        elif not self.output_artifact_id and self.output_artifact_ids:
            self.output_artifact_id = self.output_artifact_ids[0]

        return self

    def to_json_line(self) -> str:
        """Serialize event to a single-line JSON string without embedded newlines."""
        return self.model_dump_json(exclude_none=False)

    @classmethod
    def from_json_line(cls, line: str) -> TanukiChronicleEvent:
        """Parse event from a single JSON line."""
        return cls.model_validate_json(line)

    class Config:
        extra = "allow"


class ArtifactNode(BaseModel):
    artifact_id: str = Field(..., description="Unique artifact ID or CAS hash")
    content_hash: str = Field(..., description="SHA-256 / BLAKE3 hash of content")
    uri: str = Field(..., description="Storage URI or relative path")
    name: str = Field(..., description="Display filename or title")
    mime_type: str = Field(default="text/markdown", description="MIME type")
    size_bytes: int = Field(default=0, ge=0, description="Byte size")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Creation timestamp"
    )
    created_by_event_id: str = Field(..., description="Event that produced this artifact")
    derived_from_artifact_ids: List[str] = Field(default_factory=list, description="Antecedent artifacts")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata tags")

    class Config:
        extra = "allow"


class ArtifactLineageNode(BaseModel):
    artifact_id: str = Field(..., description="Unique artifact ID or CAS hash")
    name: Optional[str] = Field(None, description="Artifact display name or filename")
    content_hash: Optional[str] = Field(None, description="SHA-256 hash of content")
    mime_type: Optional[str] = Field(None, description="MIME type")
    size_bytes: Optional[int] = Field(None, description="Byte size")
    uri: Optional[str] = Field(None, description="Storage URI or relative path")

    # Producing event details
    producing_event_id: Optional[str] = Field(None, description="Event ID that created this artifact")
    producing_event_type: Optional[EventType] = Field(None, description="Event type of creator")
    stage_id: Optional[Union[str, int]] = Field(None, description="Pipeline stage ID")
    agent_id: Optional[str] = Field(None, description="Agent ID that created this artifact")
    agent_name: Optional[str] = Field(None, description="Agent persona name")
    timestamp: Optional[str] = Field(None, description="Creation timestamp")
    status: Optional[EventStatus] = Field(None, description="Event execution status")

    # Associated tool calls, decisions, and intermediate events
    decision_or_notes: Optional[str] = Field(None, description="Decision reason, review notes, or title")
    tool_calls: List[ToolCallPayload] = Field(default_factory=list, description="Tool calls leading to this artifact")
    intermediate_event_ids: List[str] = Field(default_factory=list, description="Intermediate causal event IDs")

    # Antecedent (parent) input artifact nodes
    parents: List[ArtifactLineageNode] = Field(default_factory=list, description="Antecedent input artifact nodes")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Extensible metadata tags")

    class Config:
        extra = "allow"


ArtifactLineageNode.model_rebuild()


class ExecutionTrace(BaseModel):
    run_id: str = Field(..., description="Task Run ID")
    root_event_id: Optional[str] = Field(None, description="Root event ID")
    events: List[TanukiChronicleEvent] = Field(default_factory=list, description="Chronological event list")

    def get_dag(self) -> Dict[str, List[str]]:
        """Returns adjacency list {child_event_id: [parent_event_ids]}"""
        return {ev.event_id: list(ev.parent_event_ids) for ev in self.events}

    def get_artifact_lineage(self) -> Dict[str, List[str]]:
        """Maps output_artifact_id -> input_artifact_ids across events"""
        lineage: Dict[str, List[str]] = {}
        for ev in self.events:
            for out_art in ev.output_artifact_ids:
                if out_art not in lineage:
                    lineage[out_art] = []
                for inp in ev.input_artifact_ids:
                    if inp not in lineage[out_art]:
                        lineage[out_art].append(inp)
        return lineage

    def get_events_by_type(self, event_type: Union[EventType, str]) -> List[TanukiChronicleEvent]:
        """Filter events by event type."""
        ev_type = event_type if isinstance(event_type, EventType) else EventType(event_type)
        return [ev for ev in self.events if ev.event_type == ev_type]

    def get_events_by_stage(self, stage_id: Union[str, int]) -> List[TanukiChronicleEvent]:
        """Filter events by stage ID."""
        return [ev for ev in self.events if str(ev.stage_id) == str(stage_id)]

    def get_events_by_agent(self, agent_id: str) -> List[TanukiChronicleEvent]:
        """Filter events by agent ID."""
        return [ev for ev in self.events if ev.agent_id == agent_id]

    def topological_sort(self) -> List[TanukiChronicleEvent]:
        """
        Sort events in causal topological order (parents before children).
        Maintains chronological order when ties occur.
        """
        event_map = {ev.event_id: ev for ev in self.events}
        in_degree: Dict[str, int] = {ev.event_id: 0 for ev in self.events}
        children_map: Dict[str, List[str]] = {ev.event_id: [] for ev in self.events}

        for ev in self.events:
            for pid in ev.parent_event_ids:
                if pid in event_map:
                    in_degree[ev.event_id] += 1
                    children_map[pid].append(ev.event_id)

        # Queue nodes with in_degree 0
        queue = [ev.event_id for ev in self.events if in_degree[ev.event_id] == 0]
        sorted_events: List[TanukiChronicleEvent] = []

        while queue:
            curr_id = queue.pop(0)
            sorted_events.append(event_map[curr_id])
            for child_id in children_map[curr_id]:
                in_degree[child_id] -= 1
                if in_degree[child_id] == 0:
                    queue.append(child_id)

        if len(sorted_events) != len(self.events):
            # If cycle detected or unresolved references, fallback to original order
            return self.events
        return sorted_events

    class Config:
        extra = "allow"
