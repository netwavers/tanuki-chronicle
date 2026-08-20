"""
Unit Tests for TANUKI Chronicle Hypothesis World Tree Models, Branching, Replay, and Invariants.
"""

from datetime import datetime, timezone
import unittest

from tanuki_chronicle.models import (
    BranchStatus,
    CausalDiffRecord,
    ExecutionTrace,
    ForkRequest,
    HypothesisBranch,
    MergeStrategy,
    ReplayMode,
    ReplaySession,
    ReplayStatus,
    TanukiChronicleEvent,
    WorldTreeContext,
    EventType,
    EventStatus,
)


class TestBranchReplayModels(unittest.TestCase):
    def setUp(self):
        self.run_id = "run_test_hypothesis_001"
        self.agent_id = "agent_homura_01"

    def test_hypothesis_branch_creation_and_defaults(self):
        diff = CausalDiffRecord(
            modified_params={"search": "bfs", "depth": 3},
            injected_artifact_ids=["sha256:abcd1234"],
            reason="Explore BFS hypothesis with AST pruning"
        )
        branch = HypothesisBranch(
            run_id=self.run_id,
            parent_branch_id="main",
            fork_point_event_id="ev_001",
            hypothesis_label="BFS AST Pruning Hypothesis",
            causal_diff=diff,
            created_by_agent_id=self.agent_id,
        )

        self.assertTrue(branch.branch_id.startswith("br_"))
        self.assertEqual(branch.status, BranchStatus.ACTIVE)
        self.assertEqual(branch.causal_diff.reason, "Explore BFS hypothesis with AST pruning")
        self.assertEqual(branch.causal_diff.modified_params["search"], "bfs")
        self.assertIn("sha256:abcd1234", branch.causal_diff.injected_artifact_ids)

    def test_replay_session_initialization(self):
        replay = ReplaySession(
            source_run_id=self.run_id,
            source_branch_id="main",
            start_event_id="ev_root",
            target_event_id="ev_fork_point",
            current_event_id="ev_root",
            mode=ReplayMode.VIRTUAL_DETERMINISTIC,
            step_delay_ms=250.0,
        )

        self.assertTrue(replay.replay_session_id.startswith("rep_"))
        self.assertEqual(replay.status, ReplayStatus.INITIALIZED)
        self.assertEqual(replay.mode, ReplayMode.VIRTUAL_DETERMINISTIC)
        self.assertEqual(replay.step_delay_ms, 250.0)

    def test_lca_and_dag_invariants_across_branches(self):
        # Construct a DAG with a root and two diverging branches
        # Root: E0 -> E1 (Fork Point)
        # Main branch: E1 -> E2_main -> E3_main
        # Hypo branch: E1 -> E2_hypo -> E3_hypo
        e0 = TanukiChronicleEvent(
            event_id="e0",
            run_id=self.run_id,
            stage_id=1,
            agent_id=self.agent_id,
            event_type=EventType.TASK_INIT,
            parent_event_ids=[],
            world_tree=WorldTreeContext(branch_id="main")
        )
        e1 = TanukiChronicleEvent(
            event_id="e1",
            run_id=self.run_id,
            stage_id=1,
            agent_id=self.agent_id,
            event_type=EventType.STAGE_TRANSITION,
            parent_event_ids=["e0"],
            world_tree=WorldTreeContext(branch_id="main")
        )
        e2_main = TanukiChronicleEvent(
            event_id="e2_main",
            run_id=self.run_id,
            stage_id=2,
            agent_id=self.agent_id,
            event_type=EventType.TOOL_CALL_STARTED,
            parent_event_ids=["e1"],
            world_tree=WorldTreeContext(branch_id="main")
        )
        e3_main = TanukiChronicleEvent(
            event_id="e3_main",
            run_id=self.run_id,
            stage_id=2,
            agent_id=self.agent_id,
            event_type=EventType.TOOL_CALL_COMPLETED,
            parent_event_ids=["e2_main"],
            world_tree=WorldTreeContext(branch_id="main")
        )
        e2_hypo = TanukiChronicleEvent(
            event_id="e2_hypo",
            run_id=self.run_id,
            stage_id=2,
            agent_id=self.agent_id,
            event_type=EventType.HYPOTHESIS_BRANCHED,
            parent_event_ids=["e1"],
            world_tree=WorldTreeContext(branch_id="br_hypo_01")
        )
        e3_hypo = TanukiChronicleEvent(
            event_id="e3_hypo",
            run_id=self.run_id,
            stage_id=2,
            agent_id=self.agent_id,
            event_type=EventType.TOOL_CALL_COMPLETED,
            parent_event_ids=["e2_hypo"],
            world_tree=WorldTreeContext(branch_id="br_hypo_01")
        )

        trace = ExecutionTrace(
            run_id=self.run_id,
            root_event_id="e0",
            events=[e0, e1, e2_main, e3_main, e2_hypo, e3_hypo]
        )

        # Verify LCA finding
        lca_cross = trace.find_lca("e3_main", "e3_hypo")
        self.assertEqual(lca_cross, "e1")

        lca_same = trace.find_lca("e2_main", "e3_main")
        self.assertEqual(lca_same, "e2_main")

        # Verify Branch event filtering
        main_events = trace.get_events_by_branch("main")
        self.assertEqual(len(main_events), 4)

        hypo_events = trace.get_events_by_branch("br_hypo_01")
        self.assertEqual(len(hypo_events), 2)
        self.assertEqual([ev.event_id for ev in hypo_events], ["e2_hypo", "e3_hypo"])

        # Test Acyclic Invariant Check
        valid_merge_event = TanukiChronicleEvent(
            event_id="e4_merge",
            run_id=self.run_id,
            stage_id=3,
            agent_id=self.agent_id,
            event_type=EventType.BRANCH_MERGED,
            parent_event_ids=["e3_main", "e3_hypo"]
        )
        self.assertTrue(trace.validate_acyclic_invariant(valid_merge_event))

        # Test Cyclic Violation (e0 pointing to e3_main as parent)
        cyclic_event = TanukiChronicleEvent(
            event_id="e0",
            run_id=self.run_id,
            stage_id=1,
            agent_id=self.agent_id,
            event_type=EventType.STAGE_TRANSITION,
            parent_event_ids=["e3_main"]
        )
        self.assertFalse(trace.validate_acyclic_invariant(cyclic_event))


if __name__ == "__main__":
    unittest.main()
