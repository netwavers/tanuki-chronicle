"""
Unit tests for SQLite backend branch & replay persistence (tanuki_chronicle/storage/sqlite.py).
"""

from datetime import datetime, timezone
import tempfile
import unittest

from tanuki_chronicle.models import (
    BranchMergeRecord,
    BranchStatus,
    CausalDiffRecord,
    EventType,
    HypothesisBranch,
    ReplayMode,
    ReplaySession,
    ReplayStatus,
    TanukiChronicleEvent,
)
from tanuki_chronicle.storage.sqlite import SqliteStorageBackend


class TestSqliteBranchStorage(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = f"{self.temp_dir.name}/test_sqlite_branch.db"
        self.storage = SqliteStorageBackend(db_path=self.db_path)

        # Seed root event
        self.root_event = TanukiChronicleEvent(
            run_id="run_sql_001",
            stage_id="1",
            agent_id="agent_1",
            event_type=EventType.TASK_INIT,
        )
        self.storage.append_event(self.root_event)

    def tearDown(self):
        self.storage.close()
        self.temp_dir.cleanup()

    def test_branch_crud(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        branch = HypothesisBranch(
            branch_id="br_test_01",
            run_id="run_sql_001",
            parent_branch_id="main",
            fork_point_event_id=self.root_event.event_id,
            fork_point_timestamp=self.root_event.timestamp,
            hypothesis_label="Parallel Optimization Hypothesis",
            hypothesis_details="Evaluate GPU concurrency",
            causal_diff=CausalDiffRecord(
                modified_params={"threads": 8},
                reason="Speedup search",
            ),
            status=BranchStatus.ACTIVE,
            created_by_agent_id="mizore",
            created_at=now_iso,
            updated_at=now_iso,
        )

        self.storage.create_branch(branch)

        # Query back
        retrieved = self.storage.get_branch("br_test_01")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.branch_id, "br_test_01")
        self.assertEqual(retrieved.hypothesis_label, "Parallel Optimization Hypothesis")
        self.assertEqual(retrieved.causal_diff.modified_params.get("threads"), 8)

        # Update status
        branch.status = BranchStatus.CONVERGED
        self.storage.update_branch(branch)

        updated = self.storage.get_branch("br_test_01")
        self.assertEqual(updated.status, BranchStatus.CONVERGED)

        # List branches
        all_branches = self.storage.list_branches(run_id="run_sql_001")
        self.assertEqual(len(all_branches), 1)

    def test_replay_session_crud(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        session = ReplaySession(
            replay_session_id="rep_test_01",
            source_run_id="run_sql_001",
            source_branch_id="main",
            start_event_id=self.root_event.event_id,
            current_event_id=self.root_event.event_id,
            mode=ReplayMode.VIRTUAL_DETERMINISTIC,
            status=ReplayStatus.INITIALIZED,
            created_at=now_iso,
        )

        self.storage.create_replay_session(session)

        retrieved = self.storage.get_replay_session("rep_test_01")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.replay_session_id, "rep_test_01")
        self.assertEqual(retrieved.status, ReplayStatus.INITIALIZED)

        # Update replay session
        session.status = ReplayStatus.COMPLETED
        self.storage.update_replay_session(session)

        updated = self.storage.get_replay_session("rep_test_01")
        self.assertEqual(updated.status, ReplayStatus.COMPLETED)

    def test_branch_merge_recording(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        merge_rec = BranchMergeRecord(
            merge_id="merge_01",
            source_branch_id="br_test_01",
            target_branch_id="main",
            merge_event_id=self.root_event.event_id,
            strategy="three_way_causal_merge",
            rationale="Approved after benchmark passing.",
            reviewed_by_agent_id="homura",
            created_at=now_iso,
        )

        self.storage.record_branch_merge(merge_rec)
        merges = self.storage.list_branch_merges()
        self.assertEqual(len(merges), 1)
        self.assertEqual(merges[0].merge_id, "merge_01")
        self.assertEqual(merges[0].strategy, "three_way_causal_merge")


if __name__ == "__main__":
    unittest.main()
