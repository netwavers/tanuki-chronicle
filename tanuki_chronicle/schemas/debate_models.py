"""
TANUKI Chronicle - Multi-Agent Debate World Tree Data Models (v1.0 / Phase 3)

Provides Pydantic schemas, validation rules, Merkle DAG invariants,
and serialization for autonomous hypothesis debate trees, persona arguments,
and consensus/rejection resolution states.
"""

from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Dict, List, Optional, Set, Union
import uuid
from pydantic import BaseModel, Field, field_validator, model_validator


class DebateNodeType(str, Enum):
    HYPOTHESIS = "hypothesis"
    ARGUMENT = "argument"
    COUNTER_ARGUMENT = "counter_argument"
    SYNTHESIS = "synthesis"
    CONSENSUS = "consensus"
    REJECTION = "rejection"


class DebateNodeStatus(str, Enum):
    PROPOSED = "proposed"
    UNDER_DEBATE = "under_debate"
    FALSIFIED = "falsified"
    ACCEPTED = "accepted"
    SUPERSEDED = "superseded"


class DebateEdgeRelation(str, Enum):
    PROPOSES = "proposes"
    SUPPORTS = "supports"
    REFUTES = "refutes"
    SYNTHESIZES = "synthesizes"
    RESOLVES = "resolves"


class NodeMetrics(BaseModel):
    logical_soundness: float = Field(1.0, ge=0.0, le=1.0, description="Logical consistency score (0.0 - 1.0)")
    empirical_evidence_score: float = Field(1.0, ge=0.0, le=1.0, description="Benchmark/evidence strength score (0.0 - 1.0)")
    novelty_score: float = Field(0.5, ge=0.0, le=1.0, description="Epistemic novelty score (0.0 - 1.0)")

    class Config:
        extra = "allow"


class DebatePersona(BaseModel):
    persona_id: str = Field(..., description="Unique persona identifier (e.g. persona_homura)")
    name: str = Field(..., description="Display name of the persona (e.g. 和賀江ほむら)")
    role: str = Field(..., description="Role in debate (e.g. 世界樹コアアーキテクト / 思考レイヤー)")
    epistemic_stance: str = Field(..., description="Philosophical/epistemic bias or evaluation criteria")
    temperature: float = Field(0.5, ge=0.0, le=2.0, description="LLM sampling temperature for this persona")

    class Config:
        extra = "allow"


class DebateNode(BaseModel):
    node_id: str = Field(..., description="Unique node identifier in tree (e.g. node_hypo_01)")
    tree_id: str = Field(..., description="Associated debate tree session identifier")
    node_type: DebateNodeType = Field(..., description="Functional taxonomy of debate node")
    author_persona_id: str = Field(..., description="Persona who authored this statement")
    epoch: int = Field(0, ge=0, description="Monotonic logical clock / debate round index")
    parent_node_ids: List[str] = Field(default_factory=list, description="Causal parent node IDs (ancestors)")
    claim_summary: str = Field(..., max_length=500, description="Concise statement or thesis (max 500 chars)")
    cas_payload_hash: str = Field(..., description="SHA-256 hash of detailed argumentation blob in CAS")
    merkle_hash: str = Field(..., description="Cumulative Merkle DAG state hash at this node")
    status: DebateNodeStatus = Field(DebateNodeStatus.PROPOSED, description="Lifecycle status of node")
    metrics: NodeMetrics = Field(default_factory=NodeMetrics, description="Evaluated reasoning metrics")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary extensible metadata")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="RFC 3339 creation timestamp"
    )

    @field_validator("created_at")
    @classmethod
    def validate_timestamp(cls, v: str) -> str:
        try:
            datetime.fromisoformat(v.replace("Z", "+00:00"))
            return v
        except Exception as e:
            raise ValueError(f"Invalid RFC 3339 timestamp: {v}") from e

    def compute_merkle_hash(self, parent_merkle_hashes: List[str]) -> str:
        """
        Computes deterministic Merkle hash combining node properties and sorted parent hashes.
        """
        sorted_parents = sorted(parent_merkle_hashes)
        canonical_content = f"{self.node_type.value}:{self.author_persona_id}:{self.epoch}:{self.cas_payload_hash}:" + ":".join(sorted_parents)
        return "sha256:" + hashlib.sha256(canonical_content.encode("utf-8")).hexdigest()

    class Config:
        extra = "allow"


class DebateEdge(BaseModel):
    edge_id: str = Field(..., description="Unique edge identifier")
    source_node_id: str = Field(..., description="Preceding node ID (Cause / Target of argument)")
    target_node_id: str = Field(..., description="Succeeding node ID (Effect / Reaction)")
    relation: DebateEdgeRelation = Field(..., description="Semantic relation type")
    weight: float = Field(1.0, ge=0.0, le=1.0, description="Confidence or tension weight")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Extensible edge metadata")

    class Config:
        extra = "allow"


class ConsensusState(BaseModel):
    is_resolved: bool = Field(False, description="Whether the debate has reached a terminal consensus/rejection")
    winning_node_id: Optional[str] = Field(None, description="Adopted consensus or prevailing synthesis node ID")
    agreement_score: float = Field(0.0, ge=0.0, le=1.0, description="Aggregate participant agreement score")
    resolution_summary: Optional[str] = Field(None, description="Human-readable synthesis or outcome summary")
    resolved_at: Optional[str] = Field(None, description="RFC 3339 resolution timestamp")

    class Config:
        extra = "allow"


class DebateWorldTree(BaseModel):
    tree_id: str = Field(..., description="Unique debate session tree ID")
    topic: str = Field(..., description="Debate central question or proposition")
    root_context_event_id: str = Field(..., description="Chronicle LCA event ID anchoring this debate")
    max_rounds: int = Field(3, ge=1, le=10, description="Maximum debate rounds / epochs permitted")
    participants: List[DebatePersona] = Field(default_factory=list, description="Debating agent personas")
    nodes: List[DebateNode] = Field(default_factory=list, description="All debate nodes in DAG")
    edges: List[DebateEdge] = Field(default_factory=list, description="All causal relational edges in DAG")
    consensus_state: ConsensusState = Field(default_factory=ConsensusState, description="Current consensus status")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Extensible tree metadata")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="RFC 3339 tree creation timestamp"
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="RFC 3339 tree last update timestamp"
    )

    def get_node(self, node_id: str) -> Optional[DebateNode]:
        for n in self.nodes:
            if n.node_id == node_id:
                return n
        return None

    def validate_acyclicity_and_epochs(self) -> None:
        """
        Validates that:
        1. Every node's epoch is strictly greater than all its parents' epochs.
        2. No causal cycles exist in the DAG.
        """
        node_map = {n.node_id: n for n in self.nodes}
        for node in self.nodes:
            for p_id in node.parent_node_ids:
                parent = node_map.get(p_id)
                if not parent:
                    raise ValueError(f"Parent node '{p_id}' of node '{node.node_id}' not found in tree.")
                if node.epoch <= parent.epoch:
                    raise ValueError(
                        f"Epoch violation: node '{node.node_id}' (epoch={node.epoch}) must be strictly greater "
                        f"than parent '{parent.node_id}' (epoch={parent.epoch})."
                    )

    class Config:
        extra = "allow"


class DebateForkRequest(BaseModel):
    tree_id: str = Field(..., description="Target debate tree ID")
    source_node_id: str = Field(..., description="Node ID from which the new hypothesis branches")
    author_persona_id: str = Field(..., description="Persona proposing the new hypothesis")
    claim_summary: str = Field(..., description="Core proposition of new branch")
    detailed_argument: str = Field(..., description="Full text argument / evidence payload")
    modified_params: Dict[str, Any] = Field(default_factory=dict, description="Parameter overrides from fork point")
    reason: str = Field(..., description="Motivation for branching")


class DebateStepRequest(BaseModel):
    tree_id: str = Field(..., description="Target debate tree ID")
    node_type: DebateNodeType = Field(..., description="Type of step (argument, counter_argument, synthesis, etc.)")
    author_persona_id: str = Field(..., description="Persona taking this debate turn")
    parent_node_ids: List[str] = Field(..., description="Preceding nodes addressed by this step")
    claim_summary: str = Field(..., description="Concise statement (max 500 chars)")
    detailed_argument: str = Field(..., description="Full text body and logical justification")


class DebateDiffReport(BaseModel):
    tree_id: str = Field(..., description="Debate tree ID")
    node_a_id: str = Field(..., description="First hypothesis/argument node ID")
    node_b_id: str = Field(..., description="Second hypothesis/argument node ID")
    lca_node_id: Optional[str] = Field(None, description="Lowest Common Ancestor node ID")
    semantic_distance: float = Field(..., ge=0.0, le=1.0, description="Semantic divergence score (0.0 = identical)")
    tension_summary: str = Field(..., description="Key points of contention between Node A and Node B")
    synthesis_opportunity: Optional[str] = Field(None, description="Potential compromise or synthesis direction")
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="RFC 3339 report timestamp"
    )
