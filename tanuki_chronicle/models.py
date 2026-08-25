"""
TANUKI Chronicle - Python Pydantic Models (v0.2)

Provides runtime validation, serialization, Content-Addressable Event CID calculation,
OpenTelemetry-compatible Spans, Causal DAG verification, and Merkle Artifact Lineage.
"""

from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import uuid
from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    SPAN_STARTED = "span_started"
    SPAN_COMPLETED = "span_completed"
    TOOL_CALL_STARTED = "tool_call_started"
    TOOL_CALL_COMPLETED = "tool_call_completed"
    ARTIFACT_CREATED = "artifact_created"
    ARTIFACT_CONSUMED = "artifact_consumed"
    ARTIFACT_SUPERSEDED = "artifact_superseded"
    ARTIFACT_UPDATED = "artifact_updated"  # Maintained for backwards compatibility
    REVIEW_EVALUATED = "review_evaluated"
    HYPOTHESIS_BRANCHED = "hypothesis_branched"
    BRANCH_MERGED = "branch_merged"
    FAILURE_CAPTURED = "failure_captured"
    TASK_COMPLETED = "task_completed"


class ToolCallPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    tool_name: str = Field(..., description="Tool or action name")
    invocation_id: Optional[str] = Field(None, description="Unique client-issued idempotency key")
    call_id: Optional[str] = Field(None, description="Invocation correlation ID")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="Input parameters")
    result_summary: Optional[str] = Field(None, description="Summary or snippet of output")
    duration_ms: Optional[float] = Field(None, ge=0, description="Latency in milliseconds")
    error: Optional[str] = Field(None, description="Error message if failed")


class WorldTreeContext(BaseModel):
    model_config = ConfigDict(extra="allow")

    branch_id: Optional[str] = Field(None, description="Hypothesis branch ID")
    hypothesis_id: Optional[str] = Field(None, description="Theory identifier")
    commit_id: Optional[str] = Field(None, description="Snapshot checkpoint hash (Merkle Root closure)")
    parent_commit_ids: List[str] = Field(default_factory=list, description="Preceding commit hashes")
    falsification_note: Optional[str] = Field(None, description="Falsification rationale")


class EdgeRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    writer_agent_id: str = Field(..., description="Agent that recorded this causal edge")
    child_event_id: str = Field(..., description="Child event ID observing the parent")
    parent_event_id: str = Field(..., description="Parent antecedent event ID")
    observed_parent_hash: str = Field(..., description="SHA-256 event_cid of the parent when observed")


class SpanRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    span_id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="Span unique identifier")
    parent_span_id: Optional[str] = Field(None, description="Parent span ID for nesting")
    run_id: str = Field(..., description="Run ID")
    stage_id: Union[str, int] = Field(..., description="Stage index or name")
    agent_id: str = Field(..., description="Executing agent ID")
    name: str = Field(..., description="Span name / operation name")
    start_time: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Span start timestamp"
    )
    end_time: Optional[str] = Field(None, description="Span completion timestamp")
    status: EventStatus = Field(default=EventStatus.IN_PROGRESS, description="Span lifecycle status")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Span metadata")


class TanukiChronicleEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    event_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Globally unique event identifier (UUID v4 or ULID)"
    )
    event_cid: Optional[str] = Field(
        default=None,
        description="Content-addressed SHA-256 hash of canonical JSON (excluding event_cid)"
    )
    run_id: str = Field(..., description="Top-level run/task ID")
    stage_id: Union[str, int] = Field(..., description="Stage name or index")
    span_id: Optional[str] = Field(None, description="OpenTelemetry-compatible span ID")
    parent_span_id: Optional[str] = Field(None, description="Parent span ID")
    agent_id: str = Field(..., description="Agent UUID or identifier")
    agent_name: Optional[str] = Field(None, description="Persona name of agent")
    
    # Causal DAG references
    parent_event_id: Optional[str] = Field(None, description="Backwards compatible single parent")
    parent_event_ids: List[str] = Field(default_factory=list, description="DAG antecedent event IDs")
    observed_parent_hashes: Dict[str, str] = Field(
        default_factory=dict,
        description="Map of parent_event_id to observed event_cid (happens-before proof)"
    )
    
    event_type: EventType = Field(..., description="Lifecycle event type")
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="ISO 8601 UTC timestamp"
    )
    
    # Artifact Lineage references
    input_artifact_id: Optional[str] = Field(None, description="Scalar alias for input artifact")
    input_artifact_ids: List[str] = Field(default_factory=list, description="List of input artifact IDs / CAS URIs")
    output_artifact_id: Optional[str] = Field(None, description="Scalar alias for output artifact")
    output_artifact_ids: List[str] = Field(default_factory=list, description="List of output artifact IDs / CAS URIs")
    superseded_artifact_id: Optional[str] = Field(None, description="Previous artifact URI replaced by this event")
    
    tool_call: Optional[ToolCallPayload] = Field(None, description="Tool execution payload")
    status: EventStatus = Field(default=EventStatus.IN_PROGRESS, description="Execution status")
    
    world_tree: Optional[WorldTreeContext] = Field(None, description="World Tree branch metadata")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Custom extensible metadata")

    def compute_canonical_json(self) -> str:
        """Generate deterministic canonical JSON (RFC 8785 subset) excluding event_cid."""
        d = self.model_dump(mode="json", exclude={"event_cid"}, exclude_none=False)
        return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def compute_cid(self) -> str:
        """Compute SHA-256 content address of the canonical event body."""
        canon_json = self.compute_canonical_json()
        digest = hashlib.sha256(canon_json.encode("utf-8")).hexdigest()
        return f"sha256:{digest}"

    def verify_cid(self) -> bool:
        """Verify that the recorded event_cid matches the actual content hash."""
        return self.event_cid == self.compute_cid()

    @model_validator(mode="after")
    def synchronize_compat_and_cid(self) -> TanukiChronicleEvent:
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

        # Auto-compute event_cid if not set
        if not self.event_cid:
            self.event_cid = self.compute_cid()

        return self

    def to_json_line(self) -> str:
        """Serialize event to a single-line JSON string without embedded newlines."""
        return self.model_dump_json(exclude_none=False)

    @classmethod
    def from_json_line(cls, line: str) -> TanukiChronicleEvent:
        """Parse event from a single JSON line."""
        return cls.model_validate_json(line)


class ArtifactNode(BaseModel):
    model_config = ConfigDict(extra="allow")

    artifact_id: str = Field(..., description="Unique artifact ID or CAS hash URI (tanuki://artifact/<hash>)")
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
    superseded_artifact_id: Optional[str] = Field(None, description="Antecedent artifact replaced by this node")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata tags")


def _compute_merkle_root(items: List[str]) -> str:
    """Compute binary Merkle tree root of a sorted list of string hashes."""
    if not items:
        return hashlib.sha256(b"").hexdigest()
    
    current_level = [
        item.split(":", 1)[1] if item.startswith("sha256:") else hashlib.sha256(item.encode("utf-8")).hexdigest()
        for item in sorted(items)
    ]
    
    while len(current_level) > 1:
        next_level = []
        for i in range(0, len(current_level), 2):
            left = current_level[i]
            right = current_level[i + 1] if i + 1 < len(current_level) else left
            combined = hashlib.sha256((left + right).encode("utf-8")).hexdigest()
            next_level.append(combined)
        current_level = next_level
    
    return current_level[0]


class ExecutionTrace(BaseModel):
    model_config = ConfigDict(extra="allow")

    run_id: str = Field(..., description="Task Run ID")
    root_event_id: Optional[str] = Field(None, description="Root event ID")
    events: List[TanukiChronicleEvent] = Field(default_factory=list, description="Chronological event list")
    spans: List[SpanRecord] = Field(default_factory=list, description="Execution spans")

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

    def get_events_by_span(self, span_id: str) -> List[TanukiChronicleEvent]:
        """Filter events belonging to a specific span ID."""
        return [ev for ev in self.events if ev.span_id == span_id]

    def verify_integrity(self) -> Dict[str, Any]:
        """
        Verify cryptographic integrity of the trace:
        1. Check that each event's event_cid matches its canonical JSON content.
        2. Check that observed_parent_hashes match the parents' actual event_cids.
        """
        event_map = {ev.event_id: ev for ev in self.events}
        corrupted_events: List[Dict[str, str]] = []
        mismatched_edges: List[Dict[str, str]] = []

        for ev in self.events:
            if not ev.verify_cid():
                corrupted_events.append({
                    "event_id": ev.event_id,
                    "recorded_cid": ev.event_cid or "",
                    "expected_cid": ev.compute_cid(),
                })
            for parent_id, observed_hash in ev.observed_parent_hashes.items():
                if parent_id in event_map:
                    parent_ev = event_map[parent_id]
                    if parent_ev.event_cid != observed_hash:
                        mismatched_edges.append({
                            "child_event_id": ev.event_id,
                            "parent_event_id": parent_id,
                            "observed_hash": observed_hash,
                            "actual_parent_cid": parent_ev.event_cid or "",
                        })

        is_valid = (len(corrupted_events) == 0 and len(mismatched_edges) == 0)
        return {
            "valid": is_valid,
            "total_events": len(self.events),
            "corrupted_events": corrupted_events,
            "mismatched_edges": mismatched_edges,
        }

    def compute_world_tree_commit_id(self) -> str:
        """
        Compute formal World Tree commit_id (§5 Commit Closure):
        commit_id = sha256( MerkleRoot(event_cids) || MerkleRoot(artifact_cids) )
        """
        event_cids = [ev.event_cid for ev in self.events if ev.event_cid]
        artifact_cids = list(set(
            art for ev in self.events for art in ev.output_artifact_ids if art
        ))

        merkle_events = _compute_merkle_root(event_cids)
        merkle_artifacts = _compute_merkle_root(artifact_cids)
        
        combined = f"{merkle_events}:{merkle_artifacts}"
        commit_digest = hashlib.sha256(combined.encode("utf-8")).hexdigest()
        return f"sha256:{commit_digest}"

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
            return self.events
        return sorted_events
