"""
TANUKI Chronicle - Python Pydantic Models (v0.1)

Provides runtime validation, serialization, and DAG traversal structures
for TANUKI Chronicle event logs, execution traces, and artifact lineage.
"""

from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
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


class ExecutionTrace(BaseModel):
    run_id: str = Field(..., description="Task Run ID")
    root_event_id: Optional[str] = Field(None, description="Root event ID")
    events: List[TanukiChronicleEvent] = Field(default_factory=list, description="Chronological event list")

    def get_dag(self) -> Dict[str, List[str]]:
        """Returns adjacency list {child_event_id: [parent_event_ids]}"""
        return {ev.event_id: ev.parent_event_ids for ev in self.events}

    def get_artifact_lineage(self) -> Dict[str, List[str]]:
        """Maps output_artifact_id -> input_artifact_ids across events"""
        lineage: Dict[str, List[str]] = {}
        for ev in self.events:
            for out_art in ev.output_artifact_ids:
                lineage.setdefault(out_art, []).extend(ev.input_artifact_ids)
        return lineage
