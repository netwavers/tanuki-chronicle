"""
TANUKI Chronicle - Python Pydantic Models (v0.2 / Stage 8)

Provides runtime validation, serialization, DAG traversal, and Hypothesis World Tree
structures (Branching, Replay, Causal Diffs) for TANUKI Chronicle.
"""

from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
import json
from typing import Any, Dict, List, Optional, Set, Union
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


class BranchStatus(str, Enum):
    ACTIVE = "active"
    CONVERGED = "converged"
    FALSIFIED = "falsified"
    MERGED = "merged"
    ABANDONED = "abandoned"


class ReplayMode(str, Enum):
    VIRTUAL_DETERMINISTIC = "virtual_deterministic"
    LIVE_DIVERGENCE = "live_divergence"


class ReplayStatus(str, Enum):
    INITIALIZED = "initialized"
    PLAYING = "playing"
    PAUSED = "paused"
    COMPLETED = "completed"
    ABORTED = "aborted"


class MergeStrategy(str, Enum):
    FAST_FORWARD = "fast_forward"
    THREE_WAY_CAUSAL_MERGE = "three_way_causal_merge"
    SQUASH_LINEAGE = "squash_lineage"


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


ArtifactLineageNode = ArtifactNode


class CausalDiffRecord(BaseModel):
    modified_params: Dict[str, Any] = Field(default_factory=dict, description="Overridden parameters")
    injected_artifact_ids: List[str] = Field(default_factory=list, description="Injected CAS artifact IDs")
    overridden_tool_call: Optional[Dict[str, Any]] = Field(None, description="Injected tool config")
    reason: Optional[str] = Field(None, description="Hypothesis motivation")

    class Config:
        extra = "allow"


class HypothesisBranch(BaseModel):
    branch_id: str = Field(
        default_factory=lambda: f"br_{uuid.uuid4().hex[:12]}",
        description="Globally unique branch ID"
    )
    run_id: str = Field(..., description="Run ID of the world tree session")
    parent_branch_id: Optional[str] = Field(None, description="Parent branch ID, or None for main")
    fork_point_event_id: str = Field(..., description="Event ID where the fork occurred")
    fork_point_timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="UTC timestamp of fork"
    )
    hypothesis_label: str = Field(..., description="Summary title of the hypothesis")
    hypothesis_details: Optional[str] = Field(None, description="Extended description")
    causal_diff: CausalDiffRecord = Field(default_factory=CausalDiffRecord, description="Fork parameters delta")
    status: BranchStatus = Field(default=BranchStatus.ACTIVE, description="Branch lifecycle status")
    falsification_evidence: Optional[str] = Field(None, description="Reason if falsified")
    head_event_id: Optional[str] = Field(None, description="Tip event ID of branch")
    merkle_root_hash: Optional[str] = Field(None, description="Cumulative state hash")
    created_by_agent_id: str = Field(..., description="Creator agent or user UUID")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Creation timestamp"
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Last update timestamp"
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Domain metadata")

    class Config:
        extra = "allow"


class ReplaySession(BaseModel):
    replay_session_id: str = Field(
        default_factory=lambda: f"rep_{uuid.uuid4().hex[:12]}",
        description="Replay session ID"
    )
    source_run_id: str = Field(..., description="Source run ID")
    source_branch_id: str = Field(default="main", description="Source branch ID")
    start_event_id: str = Field(..., description="First event of replay")
    target_event_id: Optional[str] = Field(None, description="Target termination event")
    current_event_id: str = Field(..., description="Current cursor event ID")
    mode: ReplayMode = Field(default=ReplayMode.VIRTUAL_DETERMINISTIC, description="Playback mode")
    step_delay_ms: float = Field(default=500.0, ge=0, description="Step delay for UI")
    status: ReplayStatus = Field(default=ReplayStatus.INITIALIZED, description="Replay session status")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Creation timestamp"
    )

    class Config:
        extra = "allow"


class ForkRequest(BaseModel):
    run_id: str
    source_event_id: str
    source_branch_id: Optional[str] = None
    hypothesis_label: str
    hypothesis_details: Optional[str] = None
    causal_diff: Optional[CausalDiffRecord] = None
    created_by_agent_id: str


class BranchMergeRequest(BaseModel):
    target_branch_id: str
    merge_strategy: MergeStrategy = MergeStrategy.THREE_WAY_CAUSAL_MERGE
    decision_rationale: str
    reviewed_by_agent_id: str


class BranchDiffResponse(BaseModel):
    lca_event_id: str
    branch_a_id: str
    branch_a_events_count: int
    branch_b_id: str
    branch_b_events_count: int
    added_artifact_ids: List[str] = Field(default_factory=list)
    removed_artifact_ids: List[str] = Field(default_factory=list)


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

    def get_events_by_branch(self, branch_id: str) -> List[TanukiChronicleEvent]:
        """Filter events associated with a specific hypothesis branch."""
        return [
            ev for ev in self.events 
            if ev.world_tree and ev.world_tree.branch_id == branch_id
        ]

    def get_ancestor_ids(self, event_id: str) -> Set[str]:
        """Traverse backwards from event_id and collect all ancestral event IDs."""
        event_map = {ev.event_id: ev for ev in self.events}
        ancestors: Set[str] = set()
        queue = [event_id]

        while queue:
            curr = queue.pop(0)
            if curr in event_map:
                for pid in event_map[curr].parent_event_ids:
                    if pid not in ancestors:
                        ancestors.add(pid)
                        queue.append(pid)
        return ancestors

    def find_lca(self, event_id_a: str, event_id_b: str) -> Optional[str]:
        """
        Find the Lowest Common Ancestor (LCA) event between two event nodes.
        Returns the closest common ancestor ID or None.
        """
        if event_id_a == event_id_b:
            return event_id_a

        ancestors_a = self.get_ancestor_ids(event_id_a) | {event_id_a}
        ancestors_b = self.get_ancestor_ids(event_id_b) | {event_id_b}
        common = ancestors_a & ancestors_b
        if not common:
            return None

        # Return the most recent common ancestor by event index / timestamp
        for ev in reversed(self.events):
            if ev.event_id in common:
                return ev.event_id
        return None

    def validate_acyclic_invariant(self, new_event: TanukiChronicleEvent) -> bool:
        """
        Pre-flight check: verifies that appending new_event will not introduce a cycle.
        Returns True if acyclic, False if cycle is detected.
        """
        for parent_id in new_event.parent_event_ids:
            if parent_id == new_event.event_id:
                return False
            # Check if new_event is already an ancestor of parent_id
            ancestors_of_parent = self.get_ancestor_ids(parent_id)
            if new_event.event_id in ancestors_of_parent:
                return False
        return True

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
