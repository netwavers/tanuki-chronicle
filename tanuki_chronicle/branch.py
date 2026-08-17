"""
Hypothesis World Tree Branch Management Engine for TANUKI Chronicle.

Provides branching, structural sharing, LCA (Lowest Common Ancestor) search,
causal differential extraction, pre-flight cycle verification, hypothesis falsification,
and branch merging.
"""

from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import uuid

from .cas import CASStore
from .models import (
    BranchMergeRecord,
    BranchNotFoundException,
    BranchStatus,
    CausalDiffRecord,
    CausalDiffResponse,
    CyclicCausalityException,
    EventStatus,
    EventType,
    ExecutionTrace,
    HypothesisBranch,
    TanukiChronicleEvent,
    WorldTreeContext,
)
from .storage import StorageBackend


class BranchManager:
    """
    Manages hypothesis branches, worldline forks, LCA calculations,
    and DAG causal differentials.
    """

    def __init__(self, storage: StorageBackend, cas: Optional[CASStore] = None):
        self.storage = storage
        self.cas = cas or CASStore()

    def fork_branch(
        self,
        run_id: str,
        source_event_id: str,
        hypothesis_label: str,
        hypothesis_details: Optional[str] = None,
        causal_diff: Optional[Union[CausalDiffRecord, Dict[str, Any]]] = None,
        created_by_agent_id: str = "agent",
        branch_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> HypothesisBranch:
        """
        Create and persist a new hypothesis branch forking from `source_event_id`.
        """
        # Validate that source event exists
        source_event = self.storage.get_event(source_event_id)
        if not source_event:
            raise ValueError(f"Fork point event '{source_event_id}' not found in storage.")

        if source_event.run_id != run_id:
            run_id = source_event.run_id

        # Determine parent branch
        parent_branch_id = None
        if source_event.world_tree and source_event.world_tree.branch_id:
            parent_branch_id = source_event.world_tree.branch_id
        else:
            parent_branch_id = "main"

        # Generate branch ID if not supplied
        if not branch_id:
            short_id = uuid.uuid4().hex[:8]
            branch_id = f"br_hypo_{short_id}"

        # Normalize causal diff
        if causal_diff is None:
            diff_obj = CausalDiffRecord()
        elif isinstance(causal_diff, dict):
            diff_obj = CausalDiffRecord(**causal_diff)
        else:
            diff_obj = causal_diff

        now_iso = datetime.now(timezone.utc).isoformat()

        branch = HypothesisBranch(
            branch_id=branch_id,
            run_id=run_id,
            parent_branch_id=parent_branch_id,
            fork_point_event_id=source_event_id,
            fork_point_timestamp=source_event.timestamp,
            hypothesis_label=hypothesis_label,
            hypothesis_details=hypothesis_details,
            causal_diff=diff_obj,
            status=BranchStatus.ACTIVE,
            head_event_id=source_event_id,
            created_by_agent_id=created_by_agent_id,
            created_at=now_iso,
            updated_at=now_iso,
            metadata=metadata or {},
        )

        # Record a fork event
        fork_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=source_event.stage_id,
            agent_id=created_by_agent_id,
            parent_event_ids=[source_event_id],
            event_type=EventType.HYPOTHESIS_BRANCHED,
            timestamp=now_iso,
            status=EventStatus.SUCCESS,
            world_tree=WorldTreeContext(
                branch_id=branch_id,
                hypothesis_id=branch_id,
            ),
            metadata={
                "fork_from_branch": parent_branch_id,
                "fork_point_event_id": source_event_id,
                "hypothesis_label": hypothesis_label,
            },
        )

        self.storage.append_event(fork_event)
        branch.head_event_id = fork_event.event_id
        self.storage.create_branch(branch)
        return branch

    def get_branch(self, branch_id: str) -> Optional[HypothesisBranch]:
        """Lookup hypothesis branch by ID."""
        return self.storage.get_branch(branch_id)

    def list_branches(
        self,
        run_id: Optional[str] = None,
        status: Optional[Union[BranchStatus, str]] = None,
    ) -> List[HypothesisBranch]:
        """List branches with optional run_id and status filtering."""
        return self.storage.list_branches(run_id=run_id, status=status)

    def get_branch_history(
        self,
        branch_id: str,
        run_id: Optional[str] = None,
        include_ancestors: bool = True,
    ) -> List[TanukiChronicleEvent]:
        """
        Retrieve chronological/topological events belonging to a branch.
        If `include_ancestors` is True, includes ancestral events from root to fork point.
        """
        branch = self.get_branch(branch_id)
        if not branch and branch_id != "main":
            raise BranchNotFoundException(f"Branch '{branch_id}' not found.")

        target_run_id = run_id or (branch.run_id if branch else None)
        if not target_run_id:
            all_runs = self.storage.list_runs()
            if not all_runs:
                return []
            target_run_id = all_runs[0]

        trace = self.storage.get_trace(target_run_id)
        if not branch or branch_id == "main":
            # For main branch, return events on main or all root-level events
            return [
                ev for ev in trace.topological_sort()
                if (ev.world_tree and ev.world_tree.branch_id == "main") or not ev.world_tree
            ]

        # Events strictly on this branch
        branch_events = [
            ev for ev in trace.events
            if ev.world_tree and ev.world_tree.branch_id == branch_id
        ]

        if not include_ancestors:
            return sorted(branch_events, key=lambda e: e.timestamp)

        # Include ancestral path from root to fork_point_event_id
        ancestor_ids = trace.get_ancestors(branch.fork_point_event_id) | {branch.fork_point_event_id}
        all_relevant_ids = ancestor_ids | {ev.event_id for ev in branch_events}

        sorted_all = trace.topological_sort()
        return [ev for ev in sorted_all if ev.event_id in all_relevant_ids]

    def verify_acyclic(
        self,
        parent_event_ids: List[str],
        new_event_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> None:
        """
        Pre-flight cycle check before appending new event or merging branches.
        Raises CyclicCausalityException if any cycle would be created.
        """
        if not parent_event_ids:
            return

        if new_event_id:
            if new_event_id in parent_event_ids:
                raise CyclicCausalityException(
                    f"Direct self-cycle detected: event '{new_event_id}' cannot be its own parent."
                )

        target_run_id = run_id
        if not target_run_id:
            first_parent = self.storage.get_event(parent_event_ids[0])
            if first_parent:
                target_run_id = first_parent.run_id

        if not target_run_id:
            return

        trace = self.storage.get_trace(target_run_id)

        if new_event_id:
            # Check if new_event_id is already an ancestor of any proposed parent
            for pid in parent_event_ids:
                ancestors = trace.get_ancestors(pid)
                if new_event_id in ancestors:
                    raise CyclicCausalityException(
                        f"Causal loop detected: event '{new_event_id}' is already an ancestor of parent '{pid}'."
                    )

    def find_lca(
        self,
        branch_a_id: str,
        branch_b_id: str,
        run_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        Find Lowest Common Ancestor (LCA) event between two branches.
        """
        if branch_a_id == branch_b_id:
            b = self.get_branch(branch_a_id)
            if b:
                return b.head_event_id or b.fork_point_event_id
            return None

        branch_a = self.get_branch(branch_a_id)
        branch_b = self.get_branch(branch_b_id)

        target_run_id = run_id or (branch_a.run_id if branch_a else (branch_b.run_id if branch_b else None))
        if not target_run_id:
            runs = self.storage.list_runs()
            if not runs:
                return None
            target_run_id = runs[0]

        trace = self.storage.get_trace(target_run_id)

        # Get head event for branch A
        evs_a = [e for e in trace.events if (e.world_tree and e.world_tree.branch_id == branch_a_id) or (branch_a_id == "main" and not e.world_tree)]
        head_a = evs_a[-1].event_id if evs_a else (branch_a.head_event_id if branch_a else (trace.events[0].event_id if trace.events else None))

        # Get head event for branch B
        evs_b = [e for e in trace.events if (e.world_tree and e.world_tree.branch_id == branch_b_id) or (branch_b_id == "main" and not e.world_tree)]
        head_b = evs_b[-1].event_id if evs_b else (branch_b.head_event_id if branch_b else (trace.events[0].event_id if trace.events else None))

        if not head_a or not head_b:
            return None

        return trace.find_lca(head_a, head_b)

    def get_causal_diff(
        self,
        branch_a_id: str,
        branch_b_id: str,
        run_id: Optional[str] = None,
    ) -> CausalDiffResponse:
        """
        Extract causal differentials between branch A and branch B,
        including LCA event, divergent event IDs, and artifact diffs.
        """
        branch_a = self.get_branch(branch_a_id)
        branch_b = self.get_branch(branch_b_id)

        target_run_id = run_id or (branch_a.run_id if branch_a else (branch_b.run_id if branch_b else None))
        if not target_run_id:
            runs = self.storage.list_runs()
            target_run_id = runs[0] if runs else "default"

        trace = self.storage.get_trace(target_run_id)
        lca_id = self.find_lca(branch_a_id, branch_b_id, run_id=target_run_id)

        events_a = self.get_branch_history(branch_a_id, run_id=target_run_id, include_ancestors=True)
        events_b = self.get_branch_history(branch_b_id, run_id=target_run_id, include_ancestors=True)

        # Filter events after LCA
        if lca_id:
            ancestors_lca = trace.get_ancestors(lca_id) | {lca_id}
            diff_events_a = [e for e in events_a if e.event_id not in ancestors_lca]
            diff_events_b = [e for e in events_b if e.event_id not in ancestors_lca]
        else:
            diff_events_a = events_a
            diff_events_b = events_b

        # Artifacts produced in A vs B
        arts_a = {aid for e in diff_events_a for aid in e.output_artifact_ids}
        arts_b = {aid for e in diff_events_b for aid in e.output_artifact_ids}

        added = sorted(list(arts_b - arts_a))
        removed = sorted(list(arts_a - arts_b))
        common = sorted(list(arts_a & arts_b))

        head_a = events_a[-1].event_id if events_a else (branch_a.head_event_id if branch_a else None)
        head_b = events_b[-1].event_id if events_b else (branch_b.head_event_id if branch_b else None)

        return CausalDiffResponse(
            lca_event_id=lca_id,
            branch_a={
                "branch_id": branch_a_id,
                "events_count": len(events_a),
                "divergent_events_count": len(diff_events_a),
                "head_event_id": head_a,
                "label": branch_a.hypothesis_label if branch_a else "Main Branch",
            },
            branch_b={
                "branch_id": branch_b_id,
                "events_count": len(events_b),
                "divergent_events_count": len(diff_events_b),
                "head_event_id": head_b,
                "label": branch_b.hypothesis_label if branch_b else branch_b_id,
            },
            artifact_diff={
                "added": added,
                "removed": removed,
                "modified": common,
            },
            event_diff_a=[e.event_id for e in diff_events_a],
            event_diff_b=[e.event_id for e in diff_events_b],
        )

    def falsify_branch(
        self,
        branch_id: str,
        falsification_evidence: str,
        evidence_artifact_id: Optional[str] = None,
        agent_id: str = "reviewer",
    ) -> HypothesisBranch:
        """
        Mark a hypothesis branch as falsified / disproven with rationale and evidence.
        """
        branch = self.get_branch(branch_id)
        if not branch:
            raise BranchNotFoundException(f"Branch '{branch_id}' not found.")

        now_iso = datetime.now(timezone.utc).isoformat()
        branch.status = BranchStatus.FALSIFIED
        branch.falsification_evidence = falsification_evidence
        branch.updated_at = now_iso

        # Append failure/falsification event
        trace = self.storage.get_trace(branch.run_id)
        branch_evs = [e for e in trace.events if e.world_tree and e.world_tree.branch_id == branch_id]
        parent_id = branch_evs[-1].event_id if branch_evs else (branch.head_event_id or branch.fork_point_event_id)
        parent_ids = [parent_id]
        in_artifacts = [evidence_artifact_id] if evidence_artifact_id else []

        falsify_event = TanukiChronicleEvent(
            run_id=branch.run_id,
            stage_id="review",
            agent_id=agent_id,
            parent_event_ids=parent_ids,
            input_artifact_ids=in_artifacts,
            event_type=EventType.FAILURE_CAPTURED,
            timestamp=now_iso,
            status=EventStatus.FAILURE,
            world_tree=WorldTreeContext(
                branch_id=branch_id,
                falsification_note=falsification_evidence,
            ),
            metadata={
                "action": "branch_falsified",
                "evidence": falsification_evidence,
            },
        )
        self.storage.append_event(falsify_event)
        branch.head_event_id = falsify_event.event_id
        self.storage.update_branch(branch)
        return branch

    def merge_branch(
        self,
        source_branch_id: str,
        target_branch_id: str = "main",
        strategy: str = "three_way_causal_merge",
        decision_rationale: str = "",
        reviewed_by_agent_id: str = "lead_agent",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> BranchMergeRecord:
        """
        Merge hypothesis source branch into target branch (e.g. 'main').
        Appends a branch_merged DAG event and updates branch statuses.
        """
        source_branch = self.get_branch(source_branch_id)
        if not source_branch:
            raise BranchNotFoundException(f"Source branch '{source_branch_id}' not found.")

        target_branch = self.get_branch(target_branch_id)
        run_id = source_branch.run_id

        trace = self.storage.get_trace(run_id)

        # Get latest event on source branch
        source_evs = [
            e for e in trace.events
            if e.world_tree and e.world_tree.branch_id == source_branch_id
        ]
        head_source = source_evs[-1].event_id if source_evs else (source_branch.head_event_id or source_branch.fork_point_event_id)

        # Get latest event on target branch
        target_evs = [
            e for e in trace.events
            if (e.world_tree and e.world_tree.branch_id == target_branch_id)
            or (not e.world_tree and target_branch_id == "main")
        ]
        head_target = target_evs[-1].event_id if target_evs else (target_branch.head_event_id if target_branch else trace.events[-1].event_id)

        # Check DAG acyclicity before merging
        self.verify_acyclic(
            parent_event_ids=[head_target, head_source],
            run_id=run_id,
        )

        now_iso = datetime.now(timezone.utc).isoformat()

        # Create merge event joining both worldlines
        merge_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id="merge",
            agent_id=reviewed_by_agent_id,
            parent_event_ids=[head_target, head_source],
            event_type=EventType.BRANCH_MERGED,
            timestamp=now_iso,
            status=EventStatus.SUCCESS,
            world_tree=WorldTreeContext(
                branch_id=target_branch_id,
                hypothesis_id=source_branch_id,
            ),
            metadata={
                "source_branch_id": source_branch_id,
                "target_branch_id": target_branch_id,
                "merge_strategy": strategy,
                "rationale": decision_rationale,
                **(metadata or {}),
            },
        )
        self.storage.append_event(merge_event)

        # Update source branch status
        source_branch.status = BranchStatus.MERGED
        source_branch.updated_at = now_iso
        self.storage.update_branch(source_branch)

        # Update target branch head if target_branch exists in registry
        if target_branch:
            target_branch.head_event_id = merge_event.event_id
            target_branch.updated_at = now_iso
            self.storage.update_branch(target_branch)

        # Record merge record
        merge_record = BranchMergeRecord(
            source_branch_id=source_branch_id,
            target_branch_id=target_branch_id,
            merge_event_id=merge_event.event_id,
            strategy=strategy,
            rationale=decision_rationale,
            reviewed_by_agent_id=reviewed_by_agent_id,
            created_at=now_iso,
        )
        self.storage.record_branch_merge(merge_record)
        return merge_record


# Alias
BranchEngine = BranchManager
