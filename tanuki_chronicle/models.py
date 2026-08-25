"""
TANUKI Chronicle - Python Pydantic Models (v0.2 / Stage 8-9)

Provides runtime validation, serialization, and DAG traversal structures
for TANUKI Chronicle event logs, execution traces, artifact lineage,
hypothesis world tree branches, and replay sessions.
"""

from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
import json
from typing import Any, Dict, List, Optional, Set, Union
import uuid
from pydantic import BaseModel, Field, field_validator, model_validator


class CyclicCausalityException(Exception):
    """Raised when a causal loop/cycle is detected in the DAG."""
    pass


class BranchNotFoundException(Exception):
    """Raised when a specified branch ID does not exist."""
    pass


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


class MergeStrategy(str, Enum):
    FAST_FORWARD = "fast_forward"
    THREE_WAY_CAUSAL_MERGE = "three_way_causal_merge"
    SQUASH = "squash"


class ReplayMode(str, Enum):
    VIRTUAL_DETERMINISTIC = "virtual_deterministic"
    LIVE_DIVERGENCE = "live_divergence"


class ReplayStatus(str, Enum):
    INITIALIZED = "initialized"
    PLAYING = "playing"
    PAUSED = "paused"
    COMPLETED = "completed"
    ABORTED = "aborted"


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
    branch_id: Optional[str] = Field("main", description="Hypothesis branch ID (default: 'main')")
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
    
    world_tree: Optional[WorldTreeContext] = Field(
        default_factory=lambda: WorldTreeContext(branch_id="main"),
        description="World Tree branch metadata"
    )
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

        # Default world_tree branch_id to 'main' if None
        if self.world_tree is None:
            self.world_tree = WorldTreeContext(branch_id="main")
        elif not self.world_tree.branch_id:
            self.world_tree.branch_id = "main"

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
    artifact_id: str
    name: Optional[str] = None
    content_hash: Optional[str] = None
    mime_type: str = "text/markdown"
    producing_event_id: Optional[str] = None
    producing_event_type: Optional[EventType] = None
    stage_id: Optional[Union[str, int]] = None
    agent_id: Optional[str] = None
    agent_name: Optional[str] = None
    timestamp: Optional[str] = None
    status: Optional[EventStatus] = None
    decision_or_notes: Optional[str] = None
    tool_calls: List[ToolCallPayload] = Field(default_factory=list)
    intermediate_event_ids: List[str] = Field(default_factory=list)
    parents: List[ArtifactLineageNode] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        extra = "allow"


class CausalDiffRecord(BaseModel):
    modified_params: Dict[str, Any] = Field(default_factory=dict, description="Modified parameter keys and values")
    injected_artifact_ids: List[str] = Field(default_factory=list, description="Injected input artifact hashes")
    overridden_tool_call: Optional[Dict[str, Any]] = Field(None, description="Tool invocation override details")
    reason: Optional[str] = Field(None, description="Rationale for hypothesis fork/divergence")

    class Config:
        extra = "allow"


class HypothesisBranch(BaseModel):
    branch_id: str = Field(
        default_factory=lambda: f"br_{uuid.uuid4().hex[:12]}",
        description="Unique branch identifier"
    )
    run_id: str = Field(..., description="Associated run ID")
    parent_branch_id: Optional[str] = Field(None, description="Parent branch ID (None if root/main)")
    fork_point_event_id: str = Field(..., description="Ancestor event ID where branch forked")
    fork_point_timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Timestamp of fork point"
    )
    hypothesis_label: str = Field(..., description="Brief summary title of hypothesis")
    hypothesis_details: Optional[str] = Field(None, description="Detailed hypothesis rationale & criteria")
    causal_diff: CausalDiffRecord = Field(default_factory=CausalDiffRecord, description="Causal differential")
    status: BranchStatus = Field(default=BranchStatus.ACTIVE, description="Branch lifecycle status")
    falsification_evidence: Optional[str] = Field(None, description="Evidence note or artifact hash if falsified")
    head_event_id: Optional[str] = Field(None, description="Latest event ID on this branch")
    merkle_root_hash: Optional[str] = Field(None, description="Merkle state hash at head")
    created_by_agent_id: str = Field(..., description="Agent or user who spawned this branch")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Creation timestamp"
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Last update timestamp"
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Branch metadata")

    class Config:
        extra = "allow"


class ForkRequest(BaseModel):
    run_id: Optional[str] = None
    source_event_id: str
    hypothesis_label: str
    hypothesis_details: Optional[str] = None
    causal_diff: Optional[Union[CausalDiffRecord, Dict[str, Any]]] = None
    created_by_agent_id: Optional[str] = "agent"
    branch_id: Optional[str] = None

    class Config:
        extra = "allow"


class ReplaySession(BaseModel):
    replay_session_id: str = Field(
        default_factory=lambda: f"rep_{uuid.uuid4().hex[:12]}",
        description="Unique replay session ID"
    )
    source_run_id: str = Field(..., description="Source run ID being replayed")
    source_branch_id: str = Field(default="main", description="Source branch ID being replayed")
    start_event_id: str = Field(..., description="Replay start event ID")
    target_event_id: Optional[str] = Field(None, description="Target event ID to stop replay at")
    current_event_id: str = Field(..., description="Current cursor event ID")
    mode: ReplayMode = Field(default=ReplayMode.VIRTUAL_DETERMINISTIC, description="Virtual CAS or Live Divergence")
    step_delay_ms: float = Field(default=500.0, description="Step delay in ms for UI animation")
    status: ReplayStatus = Field(default=ReplayStatus.INITIALIZED, description="Replay session status")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Session creation timestamp"
    )

    class Config:
        extra = "allow"


class BranchMergeRecord(BaseModel):
    merge_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique merge operation ID"
    )
    source_branch_id: str = Field(..., description="Branch being merged into target")
    target_branch_id: str = Field(..., description="Receiving branch (e.g. main)")
    merge_event_id: str = Field(..., description="Event ID of merge node in DAG")
    strategy: str = Field(default="three_way_causal_merge", description="Merge strategy")
    rationale: str = Field(..., description="Review rationale for merge")
    reviewed_by_agent_id: str = Field(..., description="Reviewing agent ID")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="Timestamp of merge"
    )

    class Config:
        extra = "allow"


class CausalDiffResponse(BaseModel):
    lca_event_id: Optional[str] = Field(None, description="Lowest Common Ancestor event ID")
    branch_a: Dict[str, Any] = Field(..., description="Summary of Branch A")
    branch_b: Dict[str, Any] = Field(..., description="Summary of Branch B")
    artifact_diff: Dict[str, List[str]] = Field(default_factory=dict, description="Artifact diffs (added/removed/modified)")
    event_diff_a: List[str] = Field(default_factory=list, description="Event IDs in A after LCA")
    event_diff_b: List[str] = Field(default_factory=list, description="Event IDs in B after LCA")

    class Config:
        extra = "allow"


class ExecutionTrace(BaseModel):
    run_id: str = Field(..., description="Task Run ID")
    root_event_id: Optional[str] = Field(None, description="Root event ID")
    events: List[TanukiChronicleEvent] = Field(default_factory=list, description="Chronological event list")

    def get_event(self, event_id: str) -> Optional[TanukiChronicleEvent]:
        """Lookup an event by ID."""
        for ev in self.events:
            if ev.event_id == event_id:
                return ev
        return None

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
        """Filter events belonging to a specific branch."""
        return [
            ev for ev in self.events
            if (ev.world_tree and ev.world_tree.branch_id == branch_id)
            or (not ev.world_tree and branch_id == "main")
        ]

    def get_branches(self) -> List[str]:
        """List distinct branch IDs present in events."""
        branches: Set[str] = set()
        for ev in self.events:
            if ev.world_tree and ev.world_tree.branch_id:
                branches.add(ev.world_tree.branch_id)
            else:
                branches.add("main")
        return sorted(list(branches))

    def get_ancestors(self, event_id: str) -> Set[str]:
        """Compute all ancestral event IDs reaching event_id."""
        ancestors: Set[str] = set()
        event_map = {ev.event_id: ev for ev in self.events}
        queue = [event_id]

        while queue:
            curr = queue.pop(0)
            ev = event_map.get(curr)
            if ev:
                for pid in ev.parent_event_ids:
                    if pid not in ancestors:
                        ancestors.add(pid)
                        queue.append(pid)
        return ancestors

    def get_descendants(self, event_id: str) -> Set[str]:
        """Compute all descendant event IDs stemming from event_id."""
        children_map: Dict[str, List[str]] = {}
        for ev in self.events:
            for pid in ev.parent_event_ids:
                children_map.setdefault(pid, []).append(ev.event_id)

        descendants: Set[str] = set()
        queue = [event_id]
        while queue:
            curr = queue.pop(0)
            for child in children_map.get(curr, []):
                if child not in descendants:
                    descendants.add(child)
                    queue.append(child)
        return descendants

    def find_lca(self, event_a_id: str, event_b_id: str) -> Optional[str]:
        """
        Find Lowest Common Ancestor (LCA) event between two event IDs.
        Returns the ancestor with the highest topological depth.
        """
        if event_a_id == event_b_id:
            return event_a_id

        ancestors_a = self.get_ancestors(event_a_id) | {event_a_id}
        ancestors_b = self.get_ancestors(event_b_id) | {event_b_id}
        common = ancestors_a & ancestors_b

        if not common:
            return None

        # Return common ancestor with latest chronological timestamp / highest topological order
        sorted_events = self.topological_sort()
        lca = None
        for ev in sorted_events:
            if ev.event_id in common:
                lca = ev.event_id
        return lca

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

    def validate_acyclic_invariant(self, new_event: TanukiChronicleEvent) -> bool:
        """
        Check if adding new_event to the trace maintains the DAG acyclic invariant.
        Returns False if a cycle is introduced.
        """
        if not new_event.parent_event_ids:
            return True

        # Check if new_event.event_id is reachable from any of its declared parents
        visited = set()
        queue = list(new_event.parent_event_ids)
        parent_map: Dict[str, List[str]] = {ev.event_id: list(ev.parent_event_ids) for ev in self.events}
        parent_map[new_event.event_id] = list(new_event.parent_event_ids)

        while queue:
            curr = queue.pop(0)
            if curr == new_event.event_id:
                return False
            if curr in visited:
                continue
            visited.add(curr)
            for p in parent_map.get(curr, []):
                if p == new_event.event_id:
                    return False
                if p not in visited:
                    queue.append(p)
        return True

    class Config:
        extra = "allow"


# ==============================================================================
# tanuki-news Fork/Replay & Semantic Causal Diff Models (v0.1 / Stage 1-2)
# ==============================================================================

class NewsPersona(str, Enum):
    AMACHI_TANUKI = "天知たぬき"
    WAGAE_HOMURA = "和賀江ほむら"


class NewsTopicWeights(BaseModel):
    ai: float = Field(default=1.0, ge=0.0, le=5.0, description="AI/機械学習関連の重み")
    gadget: float = Field(default=1.0, ge=0.0, le=5.0, description="ハードウェア・ガジェットの重み")
    architecture: float = Field(default=1.0, ge=0.0, le=5.0, description="システム設計・アーキテクチャの重み")
    general: float = Field(default=1.0, ge=0.0, le=5.0, description="一般IT・ビジネスの重み")

    class Config:
        extra = "allow"


class TanukiNewsCausalDiff(BaseModel):
    modified_params: Dict[str, Any] = Field(
        default_factory=dict,
        description="世界線αから変更されたパラメータ（temperature, persona, topic_weights 等）"
    )
    injected_artifact_ids: List[str] = Field(
        default_factory=list,
        description="分岐時に注入された外部知識・CASアーティファクトハッシュ"
    )
    overridden_tool_call: Optional[Dict[str, Any]] = Field(
        default=None,
        description="分岐時に上書きされたツール設定（プロンプトテンプレート等）"
    )
    reason: str = Field(
        ...,
        description="なぜこの世界線を分岐させたのかの論理的動機・仮説"
    )

    @field_validator("modified_params")
    @classmethod
    def validate_params(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        if "temperature" in v:
            t = float(v["temperature"])
            if not (0.0 <= t <= 2.0):
                raise ValueError(f"temperature must be between 0.0 and 2.0, got {t}")
        return v

    class Config:
        extra = "allow"


class NewsItem(BaseModel):
    title: str
    url: str
    source: str
    category: str
    published_at: str
    comment: str = ""
    score: float = 4.0
    insight_metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)

    class Config:
        extra = "allow"


class NewsWorldlineDigest(BaseModel):
    branch_id: str
    persona_name: str
    run_timestamp: str
    items: List[NewsItem]
    cas_artifact_id: str = Field(..., description="CASに格納された news.json の sha256 ハッシュ")
    execution_stats: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        extra = "allow"


class SemanticCausalDiffReport(BaseModel):
    lca_event_id: str
    branch_alpha_id: str
    branch_beta_id: str
    
    # 1. 記事選定の差分指標
    selection_jaccard_similarity: float = Field(..., ge=0.0, le=1.0, description="選定記事URLのJaccard類似度")
    unique_to_alpha_count: int
    unique_to_beta_count: int
    overlap_count: int
    
    # 2. 生成コメント・思考の差分
    average_comment_length_alpha: float
    average_comment_length_beta: float
    causal_depth_score_alpha: float = Field(..., description="世界線αの構造的推論スコア (1-5)")
    causal_depth_score_beta: float = Field(..., description="世界線βの構造的推論スコア (1-5)")
    
    # 3. CAS 成果物差分
    alpha_cas_hash: str
    beta_cas_hash: str
    raw_text_diff: Optional[str] = None
    
    # 4. 判定・結論
    evaluation_summary: str
    is_falsified: bool = False

    class Config:
        extra = "allow"


# ==============================================================================
# Production Multi-Worldline Configuration & API Response Models (Stage 1-2)
# ==============================================================================

class TopicWeightsConfig(BaseModel):
    ai: float = Field(default=1.0, ge=0.0, le=5.0)
    gadget: float = Field(default=1.0, ge=0.0, le=5.0)
    architecture: float = Field(default=1.0, ge=0.0, le=5.0)
    general: float = Field(default=1.0, ge=0.0, le=5.0)

    class Config:
        extra = "allow"


class WorldlineProfile(BaseModel):
    worldline_id: str = Field(..., description="一意な世界線識別子 (e.g. worldline_alpha)")
    persona_name: str = Field(..., description="ペルソナ名 (e.g. 天知たぬき, 和賀江ほむら)")
    is_primary: bool = Field(default=False, description="本線静的サイト (news.json) と互換出力するか")
    output_filename: str = Field(default="news.json", description="出力ファイル名")
    model: str = Field(default="default", description="LLMモデル識別名")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=250, ge=50, le=2000)
    selection_limit: int = Field(default=5, ge=1, le=50)
    topic_weights: TopicWeightsConfig = Field(default_factory=TopicWeightsConfig)
    prompt_template: str = Field(default="", description="ペルソナコメント生成用プロンプト")

    class Config:
        extra = "allow"


class LCAConfig(BaseModel):
    candidate_pool_size: int = Field(default=16, ge=4, le=100)
    dedup_history_size: int = Field(default=100, ge=10, le=1000)
    fetch_timeout_sec: int = Field(default=15, ge=5, le=60)

    class Config:
        extra = "allow"


class WorldlinesConfig(BaseModel):
    version: str = Field(default="1.0")
    enabled: bool = Field(default=True)
    lca: LCAConfig = Field(default_factory=LCAConfig)
    profiles: List[WorldlineProfile] = Field(default_factory=list)
    storage: Dict[str, str] = Field(
        default_factory=lambda: {
            "sqlite_path": ".chronicle/chronicle.db",
            "cas_dir": ".chronicle/cas",
            "runs_dir": ".chronicle/runs",
        }
    )

    @property
    def alpha(self) -> WorldlineProfile:
        for p in self.profiles:
            if "alpha" in p.worldline_id.lower() or p.is_primary:
                return p
        return WorldlineProfile(
            worldline_id="worldline_alpha",
            persona_name="天知たぬき",
            is_primary=True,
            output_filename="news.json",
            temperature=0.8,
            max_output_tokens=200,
            selection_limit=5,
            topic_weights=TopicWeightsConfig(gadget=1.2, ai=1.0, architecture=1.0, general=1.0),
        )

    @property
    def beta(self) -> WorldlineProfile:
        for p in self.profiles:
            if "beta" in p.worldline_id.lower():
                return p
        return WorldlineProfile(
            worldline_id="worldline_beta",
            persona_name="和賀江ほむら",
            is_primary=False,
            output_filename="news_beta.json",
            temperature=0.2,
            max_output_tokens=500,
            selection_limit=3,
            topic_weights=TopicWeightsConfig(ai=2.0, architecture=1.8, gadget=0.8, general=1.0),
        )

    class Config:
        extra = "allow"


class LatestNewsDigestResponse(BaseModel):
    run_id: str
    timestamp: str
    lca_event_id: str
    candidate_pool_cas_id: str
    worldlines: Dict[str, NewsWorldlineDigest] = Field(default_factory=dict)
    causal_diff: Optional[SemanticCausalDiffReport] = None

    class Config:
        extra = "allow"


class NewsHistoryItem(BaseModel):
    run_id: str
    timestamp: str
    lca_event_id: Optional[str] = None
    candidate_pool_cas_id: Optional[str] = None
    alpha_item_count: int = 0
    beta_item_count: int = 0
    jaccard_similarity: Optional[float] = None
    depth_delta: Optional[float] = None
    status: str = "success"

    class Config:
        extra = "allow"


class NewsHistoryResponse(BaseModel):
    total: int
    offset: int = 0
    limit: int = 10
    runs: List[NewsHistoryItem] = Field(default_factory=list)

    class Config:
        extra = "allow"
