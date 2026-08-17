"""
Unit tests for Hypothesis World Tree Branch Management Engine (tanuki_chronicle/branch.py).
"""

from datetime import datetime, timezone
import tempfile
import unittest

from tanuki_chronicle.branch import BranchManager
from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.models import (
    BranchNotFoundException,
    BranchStatus,
    CausalDiffRecord,
    CyclicCausalityException,
    EventStatus,
    EventType,
    TanukiChronicleEvent,
    WorldTreeContext,
)
from tanuki_chronicle.storage import SqliteStorageBackend, JsonlStorageBackend


class TestBranchManager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = f"{self.temp_dir.name}/test_chronicle.db"
        self.storage = SqliteStorageBackend(db_path=self.db_path)
        self.cas = CASStore(base_dir=f"{self.temp_dir.name}/cas")
        self.branch_mgr = BranchManager(self.storage, self.cas)

        # Seed linear trace on 'main' branch
        self.run_id = "run_test_001"
        self.e1 = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="1",
            agent_id="planner",
            event_type=EventType.TASK_INIT,
            world_tree=WorldTreeContext(branch_id="main"),
        )
        self.e2 = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="2",
            agent_id="researcher",
            parent_event_ids=[self.e1.event_id],
            output_artifact_ids=["sha256:art_res_1"],
            event_type=EventType.TOOL_CALL_COMPLETED,
            world_tree=WorldTreeContext(branch_id="main"),
        )
        self.e3 = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="3",
            agent_id="developer",
            parent_event_ids=[self.e2.event_id],
            output_artifact_ids=["sha256:art_code_main"],
            event_type=EventType.ARTIFACT_CREATED,
            world_tree=WorldTreeContext(branch_id="main"),
        )
        self.storage.append_events([self.e1, self.e2, self.e3])

    def tearDown(self):
        self.storage.close()
        self.temp_dir.cleanup()

    def test_fork_branch_success(self):
        branch = self.branch_mgr.fork_branch(
            run_id=self.run_id,
            source_event_id=self.e2.event_id,
            hypothesis_label="BFS Explorer with Spec Locking",
            hypothesis_details="Evaluate BFS tree search over DFS",
            causal_diff=CausalDiffRecord(
                modified_params={"search": "bfs"},
                reason="Prevent infinite recursion",
            ),
            created_by_agent_id="homura",
        )

        self.assertIsNotNone(branch.branch_id)
        self.assertEqual(branch.fork_point_event_id, self.e2.event_id)
        self.assertEqual(branch.parent_branch_id, "main")
        self.assertEqual(branch.status, BranchStatus.ACTIVE)
        self.assertEqual(branch.causal_diff.modified_params.get("search"), "bfs")

        # Verify branch is queryable
        retrieved = self.branch_mgr.get_branch(branch.branch_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.hypothesis_label, "BFS Explorer with Spec Locking")

    def test_fork_from_nonexistent_event_raises(self):
        with self.assertRaises(ValueError):
            self.branch_mgr.fork_branch(
                run_id=self.run_id,
                source_event_id="non_existent_event_id",
                hypothesis_label="Invalid Fork",
            )

    def test_branch_history_with_ancestors(self):
        branch = self.branch_mgr.fork_branch(
            run_id=self.run_id,
            source_event_id=self.e2.event_id,
            hypothesis_label="Alternative Implementation",
        )

        # Append new event on the forked branch
        e_hypo = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="3",
            agent_id="mizore",
            parent_event_ids=[branch.head_event_id],
            output_artifact_ids=["sha256:art_code_hypo"],
            event_type=EventType.ARTIFACT_CREATED,
            world_tree=WorldTreeContext(branch_id=branch.branch_id),
        )
        self.storage.append_event(e_hypo)

        history = self.branch_mgr.get_branch_history(branch.branch_id, include_ancestors=True)
        history_ids = [e.event_id for e in history]

        # Should contain e1, e2, the fork event, and e_hypo
        self.assertIn(self.e1.event_id, history_ids)
        self.assertIn(self.e2.event_id, history_ids)
        self.assertIn(branch.head_event_id, history_ids)
        self.assertIn(e_hypo.event_id, history_ids)
        # Should not contain e3 (main branch divergent event)
        self.assertNotIn(self.e3.event_id, history_ids)

    def test_lowest_common_ancestor_and_causal_diff(self):
        branch = self.branch_mgr.fork_branch(
            run_id=self.run_id,
            source_event_id=self.e2.event_id,
            hypothesis_label="Hypo Branch",
            branch_id="br_hypo_01",
        )

        e_hypo = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="3",
            agent_id="mizore",
            parent_event_ids=[branch.head_event_id],
            output_artifact_ids=["sha256:art_code_hypo"],
            event_type=EventType.ARTIFACT_CREATED,
            world_tree=WorldTreeContext(branch_id="br_hypo_01"),
        )
        self.storage.append_event(e_hypo)

        lca = self.branch_mgr.find_lca("main", "br_hypo_01", run_id=self.run_id)
        self.assertEqual(lca, self.e2.event_id)

        diff = self.branch_mgr.get_causal_diff("main", "br_hypo_01", run_id=self.run_id)
        self.assertEqual(diff.lca_event_id, self.e2.event_id)
        self.assertIn("sha256:art_code_hypo", diff.artifact_diff.get("added", []))
        self.assertIn("sha256:art_code_main", diff.artifact_diff.get("removed", []))

    def test_cycle_prevention(self):
        # Trying to set a child as its own parent or causing cycle
        with self.assertRaises(CyclicCausalityException):
            self.branch_mgr.verify_acyclic(
                parent_event_ids=[self.e1.event_id],
                new_event_id=self.e1.event_id,
                run_id=self.run_id,
            )

        with self.assertRaises(CyclicCausalityException):
            self.branch_mgr.verify_acyclic(
                parent_event_ids=[self.e3.event_id],
                new_event_id=self.e1.event_id,
                run_id=self.run_id,
            )

    def test_falsify_branch(self):
        branch = self.branch_mgr.fork_branch(
            run_id=self.run_id,
            source_event_id=self.e2.event_id,
            hypothesis_label="Failed Hypothesis",
            branch_id="br_fail",
        )

        falsified = self.branch_mgr.falsify_branch(
            branch_id="br_fail",
            falsification_evidence="Benchmark showed 50% regression in latency.",
            evidence_artifact_id="sha256:benchmark_err_log",
        )

        self.assertEqual(falsified.status, BranchStatus.FALSIFIED)
        self.assertEqual(falsified.falsification_evidence, "Benchmark showed 50% regression in latency.")

        # Check in storage
        stored = self.branch_mgr.get_branch("br_fail")
        self.assertEqual(stored.status, BranchStatus.FALSIFIED)

    def test_merge_branch(self):
        branch = self.branch_mgr.fork_branch(
            run_id=self.run_id,
            source_event_id=self.e2.event_id,
            hypothesis_label="Optimized Lineage",
            branch_id="br_opt",
        )

        e_opt = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="3",
            agent_id="mizore",
            parent_event_ids=[branch.head_event_id],
            output_artifact_ids=["sha256:art_opt"],
            event_type=EventType.ARTIFACT_CREATED,
            world_tree=WorldTreeContext(branch_id="br_opt"),
        )
        self.storage.append_event(e_opt)

        merge_record = self.branch_mgr.merge_branch(
            source_branch_id="br_opt",
            target_branch_id="main",
            decision_rationale="Performance improved by 3.2x with zero regressions.",
            reviewed_by_agent_id="homura",
        )

        self.assertIsNotNone(merge_record.merge_id)
        self.assertEqual(merge_record.source_branch_id, "br_opt")
        self.assertEqual(merge_record.target_branch_id, "main")

        # Source branch status is updated to MERGED
        updated_source = self.branch_mgr.get_branch("br_opt")
        self.assertEqual(updated_source.status, BranchStatus.MERGED)

        # Merge event exists in trace
        merge_ev = self.storage.get_event(merge_record.merge_event_id)
        self.assertIsNotNone(merge_ev)
        self.assertEqual(merge_ev.event_type, EventType.BRANCH_MERGED)
        self.assertIn(self.e3.event_id, merge_ev.parent_event_ids)
        self.assertIn(e_opt.event_id, merge_ev.parent_event_ids)


if __name__ == "__main__":
    unittest.main()
