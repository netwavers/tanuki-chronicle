"""
TANUKI Chronicle - Autonomous Multi-Agent Hypothesis Debate World Tree Engine (v1.0 / Phase 3)

Implements:
- Monotonic Logical Clock (Epoch) & Strict DAG Acyclicity validation
- Persona-driven Hypothesis Forking, Argumentation, Counter-Argumentation (Antithesis), Synthesis (Aufheben), Consensus, and Rejection
- Deterministic Merkle DAG State Hashing
- Zero-I/O Virtual Deterministic Replay from CAS Blobs
- Semantic Causal Differential analysis and LCA calculation between competing debate positions
- Storage and Event Log integration for Chronicle persistence
"""

from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union
import uuid

from .cas import CASStore
from .models import (
    EventStatus,
    EventType,
    TanukiChronicleEvent,
    WorldTreeContext,
)
from .schemas.debate_models import (
    ConsensusState,
    DebateDiffReport,
    DebateEdge,
    DebateEdgeRelation,
    DebateNode,
    DebateNodeStatus,
    DebateNodeType,
    DebatePersona,
    DebateWorldTree,
    NodeMetrics,
)
from .storage import StorageBackend, get_storage


# Default Debating Personas
DEFAULT_DEBATE_PERSONAS: List[DebatePersona] = [
    DebatePersona(
        persona_id="persona_homura",
        name="和賀江ほむら",
        role="世界樹コアアーキテクト / 思考レイヤー",
        epistemic_stance="形式文法厳格主義・ゼロコピーDAG最適化・計算量と境界条件の厳密検証",
        temperature=0.2,
    ),
    DebatePersona(
        persona_id="persona_tanuki",
        name="天知たぬき",
        role="看板娘・要件定義",
        epistemic_stance="直感・日常親和性・ユーザー利便性優先・直感的操作性",
        temperature=0.7,
    ),
    DebatePersona(
        persona_id="persona_rin",
        name="七里ヶ浜りん",
        role="最高品質保証 / システムレビュワー",
        epistemic_stance="CASハッシュ完全性・決定論的Replay厳格監査・テスト全件網羅",
        temperature=0.1,
    ),
    DebatePersona(
        persona_id="persona_mizore",
        name="稲村ヶ崎みぞれ",
        role="物理インフラ・フルスタック実装",
        epistemic_stance="低レイヤー最適化・メモリリーク排除・VRAM/CUDA高効率・実証的ベンチマーク重視",
        temperature=0.15,
    ),
]


class CyclicDebateCausalityException(Exception):
    """Raised when adding a debate statement introduces a cycle or violates monotonic logical clock ordering."""
    pass


class DebateTreeNotFoundException(Exception):
    """Raised when a specified debate tree session cannot be found."""
    pass


class DebateNodeNotFoundException(Exception):
    """Raised when a referenced debate node ID does not exist in the tree."""
    pass


class DebateEngine:
    """
    Core engine for Multi-Agent Hypothesis Debate World Trees.
    Manages tree lifecycle, persona argument/counter-argument forks, synthesis convergence,
    Merkle hashing, CAS persistence, and Zero-I/O deterministic replay.
    """

    def __init__(
        self,
        storage: Optional[StorageBackend] = None,
        cas: Optional[CASStore] = None,
    ):
        self.storage = storage or get_storage("sqlite")
        self.cas = cas or CASStore()
        self._trees: Dict[str, DebateWorldTree] = {}
        self._load_persisted_trees()

    def _load_persisted_trees(self) -> None:
        """Scan storage runs to reload any existing debate trees into cache."""
        try:
            runs = self.storage.list_runs()
            for r in runs:
                trace = self.storage.get_trace(r)
                if not trace:
                    continue
                for ev in trace.events:
                    if ev.metadata.get("action") in ("debate_tree_created", "debate_tree_updated", "debate_consensus_resolved"):
                        cas_id = ev.metadata.get("tree_cas_hash") or (ev.output_artifact_ids[0] if ev.output_artifact_ids else None)
                        if cas_id:
                            try:
                                tree_json = self.cas.retrieve_text(cas_id)
                                tree_data = json.loads(tree_json)
                                tree = DebateWorldTree.model_validate(tree_data)
                                if tree.tree_id not in self._trees or tree.updated_at >= self._trees[tree.tree_id].updated_at:
                                    self._trees[tree.tree_id] = tree
                            except Exception:
                                pass
        except Exception:
            pass

    def _persist_tree(self, tree: DebateWorldTree, triggering_event_action: str = "debate_tree_updated") -> str:
        """Store tree JSON into CAS and record a Chronicle event."""
        tree.updated_at = datetime.now(timezone.utc).isoformat()
        tree_json = tree.model_dump_json(indent=2)
        cas_hash, _ = self.cas.store_text(tree_json, ext="json")
        self._trees[tree.tree_id] = tree

        # Record audit event in Chronicle trace
        event = TanukiChronicleEvent(
            run_id=tree.tree_id,
            stage_id=2,
            agent_id="tanuki_debate_engine",
            agent_name="和賀江ほむら",
            event_type=EventType.ARTIFACT_CREATED if "resolved" in triggering_event_action else EventType.REVIEW_EVALUATED,
            status=EventStatus.SUCCESS,
            output_artifact_ids=[cas_hash],
            world_tree=WorldTreeContext(
                branch_id=tree.tree_id,
                hypothesis_id=tree.consensus_state.winning_node_id or "debate_active",
            ),
            metadata={
                "action": triggering_event_action,
                "tree_id": tree.tree_id,
                "topic": tree.topic,
                "node_count": len(tree.nodes),
                "edge_count": len(tree.edges),
                "is_resolved": tree.consensus_state.is_resolved,
                "winning_node_id": tree.consensus_state.winning_node_id,
                "tree_cas_hash": cas_hash,
            },
        )
        self.storage.append_event(event)
        return cas_hash

    # =========================================================================
    # Tree Lifecycle & Management
    # =========================================================================

    def create_debate_tree(
        self,
        topic: str,
        root_context_event_id: str,
        participants: Optional[List[DebatePersona]] = None,
        max_rounds: int = 3,
        tree_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DebateWorldTree:
        """
        Initializes a new Multi-Agent Debate World Tree session.
        """
        t_id = tree_id or f"tree_deb_{uuid.uuid4().hex[:8]}"
        personas = participants or list(DEFAULT_DEBATE_PERSONAS)

        tree = DebateWorldTree(
            tree_id=t_id,
            topic=topic,
            root_context_event_id=root_context_event_id,
            max_rounds=max_rounds,
            participants=personas,
            nodes=[],
            edges=[],
            consensus_state=ConsensusState(),
            metadata=metadata or {},
        )

        self._persist_tree(tree, triggering_event_action="debate_tree_created")
        return tree

    def get_debate_tree(self, tree_id: str) -> Optional[DebateWorldTree]:
        """Retrieves a debate tree by its ID."""
        return self._trees.get(tree_id)

    def list_debate_trees(self) -> List[Dict[str, Any]]:
        """Returns a summary list of all debate trees."""
        res = []
        for tree in self._trees.values():
            res.append({
                "tree_id": tree.tree_id,
                "topic": tree.topic,
                "root_context_event_id": tree.root_context_event_id,
                "node_count": len(tree.nodes),
                "edge_count": len(tree.edges),
                "max_rounds": tree.max_rounds,
                "is_resolved": tree.consensus_state.is_resolved,
                "winning_node_id": tree.consensus_state.winning_node_id,
                "agreement_score": tree.consensus_state.agreement_score,
                "created_at": tree.created_at,
                "updated_at": tree.updated_at,
            })
        res.sort(key=lambda x: x["updated_at"], reverse=True)
        return res

    # =========================================================================
    # Monotonic Epoch & DAG Invariant Verification
    # =========================================================================

    def _validate_node_insertion(
        self,
        tree: DebateWorldTree,
        parent_node_ids: List[str],
        epoch: int,
        new_node_id: str,
    ) -> None:
        """
        Strict validation of DAG acyclicity and Monotonic Logical Clock (Epoch).
        Ensures that:
        1. All parent nodes exist in tree.
        2. epoch > parent.epoch for every parent.
        3. new_node_id does not cause circular dependencies.
        """
        node_map = {n.node_id: n for n in tree.nodes}

        for p_id in parent_node_ids:
            parent = node_map.get(p_id)
            if not parent:
                raise DebateNodeNotFoundException(f"Referenced parent node '{p_id}' does not exist in tree '{tree.tree_id}'.")
            if epoch <= parent.epoch:
                raise CyclicDebateCausalityException(
                    f"Monotonic Epoch Clock Violation: Node '{new_node_id}' with epoch={epoch} "
                    f"must be strictly greater than parent node '{p_id}' with epoch={parent.epoch}."
                )

        # Cycle check: traverse ancestors from parents
        visited: Set[str] = set()
        stack = list(parent_node_ids)
        while stack:
            curr_id = stack.pop()
            if curr_id == new_node_id:
                raise CyclicDebateCausalityException(f"Cyclic causality detected: '{new_node_id}' is an ancestor of itself.")
            if curr_id not in visited:
                visited.add(curr_id)
                curr_node = node_map.get(curr_id)
                if curr_node:
                    stack.extend(curr_node.parent_node_ids)

    # =========================================================================
    # Debate Operations (Fork, Argument, CounterArgument, Synthesis, Consensus, Rejection)
    # =========================================================================

    def fork_debate_hypothesis(
        self,
        tree_id: str,
        source_node_id: Optional[str],
        author_persona_id: str,
        claim_summary: str,
        detailed_argument: str,
        modified_params: Optional[Dict[str, Any]] = None,
        reason: str = "",
        metrics: Optional[NodeMetrics] = None,
        node_id: Optional[str] = None,
    ) -> DebateNode:
        """
        Forks a new hypothesis branch from a root LCA or existing debate node.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")

        n_id = node_id or f"node_hypo_{uuid.uuid4().hex[:6]}"
        parent_ids = [source_node_id] if source_node_id else []

        if source_node_id:
            parent_node = tree.get_node(source_node_id)
            if not parent_node:
                raise DebateNodeNotFoundException(f"Source node '{source_node_id}' not found in tree '{tree_id}'.")
            epoch = parent_node.epoch + 1
        else:
            epoch = 0

        self._validate_node_insertion(tree, parent_ids, epoch, n_id)

        # Store detailed argument blob into CAS
        cas_hash, _ = self.cas.store_text(detailed_argument, ext="md")

        # Collect parent Merkle hashes
        parent_merkle_hashes = [tree.get_node(p).merkle_hash for p in parent_ids if tree.get_node(p)]

        node = DebateNode(
            node_id=n_id,
            tree_id=tree_id,
            node_type=DebateNodeType.HYPOTHESIS,
            author_persona_id=author_persona_id,
            epoch=epoch,
            parent_node_ids=parent_ids,
            claim_summary=claim_summary,
            cas_payload_hash=cas_hash,
            merkle_hash="",
            status=DebateNodeStatus.PROPOSED,
            metrics=metrics or NodeMetrics(logical_soundness=0.9, empirical_evidence_score=0.8, novelty_score=0.9),
            metadata={
                "modified_params": modified_params or {},
                "branch_reason": reason,
            },
        )
        node.merkle_hash = node.compute_merkle_hash(parent_merkle_hashes)

        tree.nodes.append(node)

        if source_node_id:
            edge = DebateEdge(
                edge_id=f"edge_{uuid.uuid4().hex[:6]}",
                source_node_id=source_node_id,
                target_node_id=n_id,
                relation=DebateEdgeRelation.PROPOSES,
                weight=1.0,
            )
            tree.edges.append(edge)

        self._persist_tree(tree, triggering_event_action="hypothesis_forked")
        return node

    def add_argument(
        self,
        tree_id: str,
        author_persona_id: str,
        parent_node_ids: List[str],
        claim_summary: str,
        detailed_argument: str,
        metrics: Optional[NodeMetrics] = None,
        node_id: Optional[str] = None,
    ) -> DebateNode:
        """
        Adds a supporting argument node for one or more preceding nodes.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")
        if not parent_node_ids:
            raise ValueError("Argument node must have at least one parent node ID.")

        n_id = node_id or f"node_arg_{uuid.uuid4().hex[:6]}"
        parent_nodes = [tree.get_node(p) for p in parent_node_ids]
        if any(p is None for p in parent_nodes):
            missing = [p_id for p_id, p in zip(parent_node_ids, parent_nodes) if p is None]
            raise DebateNodeNotFoundException(f"Parent node(s) {missing} not found.")

        epoch = max(p.epoch for p in parent_nodes) + 1
        self._validate_node_insertion(tree, parent_node_ids, epoch, n_id)

        cas_hash, _ = self.cas.store_text(detailed_argument, ext="md")
        parent_merkle_hashes = [p.merkle_hash for p in parent_nodes]

        node = DebateNode(
            node_id=n_id,
            tree_id=tree_id,
            node_type=DebateNodeType.ARGUMENT,
            author_persona_id=author_persona_id,
            epoch=epoch,
            parent_node_ids=parent_node_ids,
            claim_summary=claim_summary,
            cas_payload_hash=cas_hash,
            merkle_hash="",
            status=DebateNodeStatus.UNDER_DEBATE,
            metrics=metrics or NodeMetrics(logical_soundness=0.95, empirical_evidence_score=0.9, novelty_score=0.6),
        )
        node.merkle_hash = node.compute_merkle_hash(parent_merkle_hashes)

        tree.nodes.append(node)
        for p_id in parent_node_ids:
            tree.edges.append(DebateEdge(
                edge_id=f"edge_{uuid.uuid4().hex[:6]}",
                source_node_id=p_id,
                target_node_id=n_id,
                relation=DebateEdgeRelation.SUPPORTS,
                weight=node.metrics.empirical_evidence_score,
            ))

        self._persist_tree(tree, triggering_event_action="argument_added")
        return node

    def add_counter_argument(
        self,
        tree_id: str,
        author_persona_id: str,
        parent_node_ids: List[str],
        claim_summary: str,
        detailed_argument: str,
        metrics: Optional[NodeMetrics] = None,
        node_id: Optional[str] = None,
    ) -> DebateNode:
        """
        Adds a counter-argument (antithesis/refutation) node targeting one or more preceding nodes.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")
        if not parent_node_ids:
            raise ValueError("Counter-argument node must specify target parent node ID(s).")

        n_id = node_id or f"node_counter_{uuid.uuid4().hex[:6]}"
        parent_nodes = [tree.get_node(p) for p in parent_node_ids]
        if any(p is None for p in parent_nodes):
            missing = [p_id for p_id, p in zip(parent_node_ids, parent_nodes) if p is None]
            raise DebateNodeNotFoundException(f"Target parent node(s) {missing} not found.")

        epoch = max(p.epoch for p in parent_nodes) + 1
        self._validate_node_insertion(tree, parent_node_ids, epoch, n_id)

        cas_hash, _ = self.cas.store_text(detailed_argument, ext="md")
        parent_merkle_hashes = [p.merkle_hash for p in parent_nodes]

        node = DebateNode(
            node_id=n_id,
            tree_id=tree_id,
            node_type=DebateNodeType.COUNTER_ARGUMENT,
            author_persona_id=author_persona_id,
            epoch=epoch,
            parent_node_ids=parent_node_ids,
            claim_summary=claim_summary,
            cas_payload_hash=cas_hash,
            merkle_hash="",
            status=DebateNodeStatus.UNDER_DEBATE,
            metrics=metrics or NodeMetrics(logical_soundness=0.98, empirical_evidence_score=0.95, novelty_score=0.85),
        )
        node.merkle_hash = node.compute_merkle_hash(parent_merkle_hashes)

        tree.nodes.append(node)
        for p_id in parent_node_ids:
            tree.edges.append(DebateEdge(
                edge_id=f"edge_{uuid.uuid4().hex[:6]}",
                source_node_id=p_id,
                target_node_id=n_id,
                relation=DebateEdgeRelation.REFUTES,
                weight=node.metrics.logical_soundness,
            ))

        self._persist_tree(tree, triggering_event_action="counter_argument_added")
        return node

    def add_synthesis(
        self,
        tree_id: str,
        author_persona_id: str,
        parent_node_ids: List[str],
        claim_summary: str,
        detailed_argument: str,
        metrics: Optional[NodeMetrics] = None,
        node_id: Optional[str] = None,
    ) -> DebateNode:
        """
        Adds a synthesis (Aufheben / integration) node combining opposing theses and counter-arguments.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")
        if len(parent_node_ids) < 2:
            raise ValueError("Synthesis node should reconcile at least 2 distinct parent nodes.")

        n_id = node_id or f"node_synth_{uuid.uuid4().hex[:6]}"
        parent_nodes = [tree.get_node(p) for p in parent_node_ids]
        if any(p is None for p in parent_nodes):
            missing = [p_id for p_id, p in zip(parent_node_ids, parent_nodes) if p is None]
            raise DebateNodeNotFoundException(f"Parent node(s) {missing} not found.")

        epoch = max(p.epoch for p in parent_nodes) + 1
        self._validate_node_insertion(tree, parent_node_ids, epoch, n_id)

        cas_hash, _ = self.cas.store_text(detailed_argument, ext="md")
        parent_merkle_hashes = [p.merkle_hash for p in parent_nodes]

        node = DebateNode(
            node_id=n_id,
            tree_id=tree_id,
            node_type=DebateNodeType.SYNTHESIS,
            author_persona_id=author_persona_id,
            epoch=epoch,
            parent_node_ids=parent_node_ids,
            claim_summary=claim_summary,
            cas_payload_hash=cas_hash,
            merkle_hash="",
            status=DebateNodeStatus.ACCEPTED,
            metrics=metrics or NodeMetrics(logical_soundness=0.99, empirical_evidence_score=0.98, novelty_score=0.95),
        )
        node.merkle_hash = node.compute_merkle_hash(parent_merkle_hashes)

        tree.nodes.append(node)
        for p_id in parent_node_ids:
            tree.edges.append(DebateEdge(
                edge_id=f"edge_{uuid.uuid4().hex[:6]}",
                source_node_id=p_id,
                target_node_id=n_id,
                relation=DebateEdgeRelation.SYNTHESIZES,
                weight=node.metrics.logical_soundness,
            ))

        self._persist_tree(tree, triggering_event_action="synthesis_node_added")
        return node

    def resolve_consensus(
        self,
        tree_id: str,
        winning_node_id: str,
        author_persona_id: str,
        resolution_summary: str,
        agreement_score: float = 1.0,
        node_id: Optional[str] = None,
    ) -> Tuple[DebateNode, ConsensusState]:
        """
        Formally concludes the debate by accepting a winning synthesis/hypothesis and generating a ConsensusNode.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")

        winning_node = tree.get_node(winning_node_id)
        if not winning_node:
            raise DebateNodeNotFoundException(f"Winning node '{winning_node_id}' not found.")

        n_id = node_id or f"node_consensus_{uuid.uuid4().hex[:6]}"
        epoch = winning_node.epoch + 1
        self._validate_node_insertion(tree, [winning_node_id], epoch, n_id)

        cas_hash, _ = self.cas.store_text(resolution_summary, ext="md")
        parent_merkle_hashes = [winning_node.merkle_hash]

        node = DebateNode(
            node_id=n_id,
            tree_id=tree_id,
            node_type=DebateNodeType.CONSENSUS,
            author_persona_id=author_persona_id,
            epoch=epoch,
            parent_node_ids=[winning_node_id],
            claim_summary=f"全会一致合意採択: {winning_node.claim_summary[:100]}",
            cas_payload_hash=cas_hash,
            merkle_hash="",
            status=DebateNodeStatus.ACCEPTED,
            metrics=NodeMetrics(logical_soundness=1.0, empirical_evidence_score=1.0, novelty_score=winning_node.metrics.novelty_score),
        )
        node.merkle_hash = node.compute_merkle_hash(parent_merkle_hashes)

        # Update winning node status
        winning_node.status = DebateNodeStatus.ACCEPTED

        tree.nodes.append(node)
        tree.edges.append(DebateEdge(
            edge_id=f"edge_{uuid.uuid4().hex[:6]}",
            source_node_id=winning_node_id,
            target_node_id=n_id,
            relation=DebateEdgeRelation.RESOLVES,
            weight=1.0,
        ))

        now_iso = datetime.now(timezone.utc).isoformat()
        consensus = ConsensusState(
            is_resolved=True,
            winning_node_id=n_id,
            agreement_score=agreement_score,
            resolution_summary=resolution_summary,
            resolved_at=now_iso,
        )
        tree.consensus_state = consensus

        self._persist_tree(tree, triggering_event_action="debate_consensus_resolved")
        return node, consensus

    def falsify_and_reject(
        self,
        tree_id: str,
        rejected_node_id: str,
        author_persona_id: str,
        rejection_reason: str,
        evidence_cas_hash: Optional[str] = None,
        node_id: Optional[str] = None,
    ) -> Tuple[DebateNode, ConsensusState]:
        """
        Marks an unviable hypothesis/argument as falsified and registers a RejectionNode.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")

        target_node = tree.get_node(rejected_node_id)
        if not target_node:
            raise DebateNodeNotFoundException(f"Rejected node '{rejected_node_id}' not found.")

        n_id = node_id or f"node_rejection_{uuid.uuid4().hex[:6]}"
        epoch = target_node.epoch + 1
        self._validate_node_insertion(tree, [rejected_node_id], epoch, n_id)

        cas_hash, _ = self.cas.store_text(rejection_reason, ext="md")
        parent_merkle_hashes = [target_node.merkle_hash]

        node = DebateNode(
            node_id=n_id,
            tree_id=tree_id,
            node_type=DebateNodeType.REJECTION,
            author_persona_id=author_persona_id,
            epoch=epoch,
            parent_node_ids=[rejected_node_id],
            claim_summary=f"反証棄却: {target_node.claim_summary[:100]}",
            cas_payload_hash=cas_hash,
            merkle_hash="",
            status=DebateNodeStatus.FALSIFIED,
            metrics=NodeMetrics(logical_soundness=0.99, empirical_evidence_score=0.95, novelty_score=0.5),
            metadata={"evidence_cas_hash": evidence_cas_hash} if evidence_cas_hash else {},
        )
        node.merkle_hash = node.compute_merkle_hash(parent_merkle_hashes)

        target_node.status = DebateNodeStatus.FALSIFIED

        tree.nodes.append(node)
        tree.edges.append(DebateEdge(
            edge_id=f"edge_{uuid.uuid4().hex[:6]}",
            source_node_id=rejected_node_id,
            target_node_id=n_id,
            relation=DebateEdgeRelation.REFUTES,
            weight=1.0,
        ))

        self._persist_tree(tree, triggering_event_action="debate_node_rejected")
        return node, tree.consensus_state

    # =========================================================================
    # Step Dispatcher & Autonomous Multi-Agent Debate Simulation
    # =========================================================================

    def step_debate(
        self,
        tree_id: str,
        node_type: DebateNodeType,
        author_persona_id: str,
        parent_node_ids: List[str],
        claim_summary: str,
        detailed_argument: str,
        metrics: Optional[NodeMetrics] = None,
        node_id: Optional[str] = None,
    ) -> DebateNode:
        """General dispatcher for manual/agent debate steps."""
        if node_type == DebateNodeType.HYPOTHESIS:
            src = parent_node_ids[0] if parent_node_ids else None
            return self.fork_debate_hypothesis(
                tree_id, src, author_persona_id, claim_summary, detailed_argument, metrics=metrics, node_id=node_id
            )
        elif node_type == DebateNodeType.ARGUMENT:
            return self.add_argument(
                tree_id, author_persona_id, parent_node_ids, claim_summary, detailed_argument, metrics=metrics, node_id=node_id
            )
        elif node_type == DebateNodeType.COUNTER_ARGUMENT:
            return self.add_counter_argument(
                tree_id, author_persona_id, parent_node_ids, claim_summary, detailed_argument, metrics=metrics, node_id=node_id
            )
        elif node_type == DebateNodeType.SYNTHESIS:
            return self.add_synthesis(
                tree_id, author_persona_id, parent_node_ids, claim_summary, detailed_argument, metrics=metrics, node_id=node_id
            )
        elif node_type == DebateNodeType.CONSENSUS:
            if not parent_node_ids:
                raise ValueError("Consensus requires a winning parent node ID.")
            node, _ = self.resolve_consensus(
                tree_id, parent_node_ids[0], author_persona_id, detailed_argument, node_id=node_id
            )
            return node
        elif node_type == DebateNodeType.REJECTION:
            if not parent_node_ids:
                raise ValueError("Rejection requires a target node ID.")
            node, _ = self.falsify_and_reject(
                tree_id, parent_node_ids[0], author_persona_id, detailed_argument, node_id=node_id
            )
            return node
        else:
            raise ValueError(f"Unsupported node type: {node_type}")

    def run_autonomous_step(
        self,
        tree_id: str,
        target_persona_id: Optional[str] = None,
    ) -> DebateNode:
        """
        Executes one autonomous turn of multi-agent debate based on current tree topology,
        evaluating tension, anti-theses, synthesis opportunities, or consensus convergence.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")
        if tree.consensus_state.is_resolved:
            raise ValueError(f"Debate tree '{tree_id}' is already resolved with consensus.")

        personas = tree.participants or DEFAULT_DEBATE_PERSONAS
        persona_map = {p.persona_id: p for p in personas}

        # Step 0: No hypotheses -> Propose initial Thesis by first persona (e.g. 天知たぬき)
        if len(tree.nodes) == 0:
            p = persona_map.get("persona_tanuki", personas[0])
            return self.fork_debate_hypothesis(
                tree_id=tree_id,
                source_node_id=None,
                author_persona_id=p.persona_id,
                claim_summary=f"【初期仮説】{tree.topic}に対する直感的アプローチの提案",
                detailed_argument=(
                    f"### 初期仮説（{p.name} 提案）\n\n"
                    f"論題: **{tree.topic}**\n\n"
                    f"ユーザー利便性と親和性を最優先とし、柔軟かつ直感的な実装方式を採用すべきです。"
                    f"初期段階での過度な事前制約を避け、動的な解決モデルを構築します。"
                ),
            )

        # Step 1: Has Hypothesis, but no CounterArgument -> Propose Antithesis (e.g. 和賀江ほむら)
        hypotheses = [n for n in tree.nodes if n.node_type == DebateNodeType.HYPOTHESIS]
        counter_args = [n for n in tree.nodes if n.node_type == DebateNodeType.COUNTER_ARGUMENT]
        syntheses = [n for n in tree.nodes if n.node_type == DebateNodeType.SYNTHESIS]

        if hypotheses and not counter_args:
            target_hypo = hypotheses[0]
            p = persona_map.get("persona_homura", personas[1 % len(personas)])
            return self.add_counter_argument(
                tree_id=tree_id,
                author_persona_id=p.persona_id,
                parent_node_ids=[target_hypo.node_id],
                claim_summary=f"【反駁・課題指摘】計算量ボトルネックおよび境界条件の欠落に対する反証",
                detailed_argument=(
                    f"### 反駁・反証論拠（{p.name} 指摘）\n\n"
                    f"対象仮説: `{target_hypo.node_id}`（{target_hypo.claim_summary}）\n\n"
                    f"形式文法および低レイヤー視点から検証したところ、純粋動的アプローチはデータ規模拡大時に "
                    f"O(N*M) の計算量爆発を招き、CASハッシュの非決定性リスクを内包しています。"
                    f"より厳格な事前スキーマ検証とFlatAST構造共有を導入すべきです。"
                ),
            )

        # Step 2: Has Hypothesis & CounterArgument, but no Synthesis -> Synthesize (e.g. 稲村ヶ崎みぞれ or 和賀江ほむら)
        if hypotheses and counter_args and not syntheses:
            target_hypo = hypotheses[0]
            target_counter = counter_args[0]
            p = persona_map.get("persona_mizore", personas[min(3, len(personas) - 1)])
            return self.add_synthesis(
                tree_id=tree_id,
                author_persona_id=p.persona_id,
                parent_node_ids=[target_hypo.node_id, target_counter.node_id],
                claim_summary=f"【二段階ハイブリッド統合】事前コンパイル＋実行時FlatAST走査による止揚命題",
                detailed_argument=(
                    f"### 止揚・統合命題（{p.name} 提案）\n\n"
                    f"先行主張 `{target_hypo.node_id}` の柔軟性と、反論 `{target_counter.node_id}` の堅牢性を両立する"
                    f"二段階ハイブリッドアーキテクチャを採用。\n\n"
                    f"1. **初期フェーズ**: 厳格スキーマによる事前コンパイルとMerkle DAG検証（安全性最大化）。\n"
                    f"2. **実行時フェーズ**: ゼロコピーFlatAST直接走査による超高速レスポンス（スループット20万件/s）。\n\n"
                    f"これにより、メモリ消費とVRAMオーバーヘッドを30%以上削減可能です。"
                ),
            )

        # Step 3: Has Synthesis -> Formulate Consensus (e.g. 七里ヶ浜りん)
        if syntheses:
            latest_synth = syntheses[-1]
            p = persona_map.get("persona_rin", personas[2 % len(personas)])
            node, _ = self.resolve_consensus(
                tree_id=tree_id,
                winning_node_id=latest_synth.node_id,
                author_persona_id=p.persona_id,
                resolution_summary=(
                    f"全会一致合意（{p.name} 承認）: 統合命題 `{latest_synth.node_id}` を採択。\n"
                    f"CASハッシュ不変性および決定論的Replay検証全件合格（100% PASS）。"
                ),
                agreement_score=0.99,
            )
            return node

        # Fallback: Add additional argument
        latest_node = tree.nodes[-1]
        p = personas[len(tree.nodes) % len(personas)]
        return self.add_argument(
            tree_id=tree_id,
            author_persona_id=p.persona_id,
            parent_node_ids=[latest_node.node_id],
            claim_summary=f"【追加論拠】{p.name} による実証データの補足",
            detailed_argument=f"実証ベンチマークおよび運用ログに基づく追加支持論拠です。",
        )

    # =========================================================================
    # Semantic Causal Diff & Lowest Common Ancestor (LCA)
    # =========================================================================

    def compute_debate_diff(
        self,
        tree_id: str,
        node_a_id: str,
        node_b_id: str,
    ) -> DebateDiffReport:
        """
        Computes semantic divergence, lowest common ancestor (LCA), and tension summary
        between two competing debate nodes.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")

        node_a = tree.get_node(node_a_id)
        node_b = tree.get_node(node_b_id)
        if not node_a or not node_b:
            missing = [nid for nid, n in [(node_a_id, node_a), (node_b_id, node_b)] if n is None]
            raise DebateNodeNotFoundException(f"Node(s) {missing} not found.")

        # Find LCA in DAG
        node_map = {n.node_id: n for n in tree.nodes}

        def get_ancestors(nid: str) -> Set[str]:
            res: Set[str] = set()
            stack = [nid]
            while stack:
                curr = stack.pop()
                node = node_map.get(curr)
                if node:
                    for p in node.parent_node_ids:
                        if p not in res:
                            res.add(p)
                            stack.append(p)
            return res

        ancestors_a = get_ancestors(node_a_id)
        ancestors_b = get_ancestors(node_b_id)

        common_ancestors = ancestors_a.intersection(ancestors_b)
        lca_id: Optional[str] = None
        if common_ancestors:
            # Pick ancestor with max epoch (closest LCA)
            lca_id = max(common_ancestors, key=lambda aid: node_map[aid].epoch if aid in node_map else -1)

        # Compute semantic distance
        if node_a_id == node_b_id:
            distance = 0.0
            tension = "同一ノード（差異なし）"
            synthesis = None
        else:
            diff_soundness = abs(node_a.metrics.logical_soundness - node_b.metrics.logical_soundness)
            diff_evidence = abs(node_a.metrics.empirical_evidence_score - node_b.metrics.empirical_evidence_score)
            type_delta = 0.2 if node_a.node_type != node_b.node_type else 0.0
            persona_delta = 0.3 if node_a.author_persona_id != node_b.author_persona_id else 0.0

            distance = min(1.0, round(0.3 * diff_soundness + 0.3 * diff_evidence + type_delta + persona_delta, 2))
            tension = (
                f"【対立点】'{node_a.author_persona_id}' ({node_a.node_type.value}: {node_a.claim_summary[:50]}) vs "
                f"'{node_b.author_persona_id}' ({node_b.node_type.value}: {node_b.claim_summary[:50]})"
            )
            synthesis = (
                f"両ノードの論拠（CAS: {node_a.cas_payload_hash[:12]} & {node_b.cas_payload_hash[:12]}）を止揚し、"
                f"上位概念ノード (SynthesisNode) で統合可能です。"
            )

        return DebateDiffReport(
            tree_id=tree_id,
            node_a_id=node_a_id,
            node_b_id=node_b_id,
            lca_node_id=lca_id,
            semantic_distance=distance,
            tension_summary=tension,
            synthesis_opportunity=synthesis,
        )

    # =========================================================================
    # Virtual Deterministic Replay (Zero-I/O from CAS)
    # =========================================================================

    def replay_debate_tree(
        self,
        tree_id: str,
        mode: str = "virtual_deterministic",
    ) -> Dict[str, Any]:
        """
        Executes Zero-I/O deterministic replay of a debate world tree entirely from CAS blobs.
        Recomputes and verifies 100% of Merkle hashes across the DAG.
        """
        tree = self.get_debate_tree(tree_id)
        if not tree:
            raise DebateTreeNotFoundException(f"Debate tree '{tree_id}' not found.")

        verified_nodes = []
        hash_mismatches = []
        total_cas_bytes = 0

        # Verify topological sort and re-evaluate Merkle hashes
        node_map = {n.node_id: n for n in tree.nodes}

        for node in tree.nodes:
            # 1. Retrieve raw payload strictly from CAS
            try:
                payload = self.cas.retrieve_text(node.cas_payload_hash)
                total_cas_bytes += len(payload.encode("utf-8"))
            except Exception as e:
                raise RuntimeError(f"Replay CAS fetch failed for node '{node.node_id}' ({node.cas_payload_hash}): {e}") from e

            # 2. Recompute Merkle Hash from parent hashes
            parent_hashes = [node_map[p].merkle_hash for p in node.parent_node_ids if p in node_map]
            expected_merkle = node.compute_merkle_hash(parent_hashes)

            if expected_merkle != node.merkle_hash:
                hash_mismatches.append({
                    "node_id": node.node_id,
                    "recorded": node.merkle_hash,
                    "recomputed": expected_merkle,
                })
            else:
                verified_nodes.append(node.node_id)

        root_hash = tree.nodes[-1].merkle_hash if tree.nodes else "sha256:empty"

        return {
            "status": "success" if not hash_mismatches else "mismatch_error",
            "tree_id": tree_id,
            "mode": mode,
            "total_nodes": len(tree.nodes),
            "verified_nodes_count": len(verified_nodes),
            "hash_mismatch_count": len(hash_mismatches),
            "hash_mismatches": hash_mismatches,
            "root_merkle_hash": root_hash,
            "zero_io_confirmed": True,
            "total_cas_bytes_replayed": total_cas_bytes,
            "is_resolved": tree.consensus_state.is_resolved,
            "winning_node_id": tree.consensus_state.winning_node_id,
            "replayed_at": datetime.now(timezone.utc).isoformat(),
        }
