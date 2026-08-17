"""
Unit tests for Pydantic models in tanuki_chronicle/models.py (HypothesisBranch, ReplaySession, CausalDiffRecord).
"""

from datetime import datetime, timezone
import unittest

from tanuki_chronicle.models import (
    BranchMergeRecord,
    BranchStatus,
    CausalDiffRecord,
    CausalDiffResponse,
    EventStatus,
    EventType,
    ExecutionTrace,
    HypothesisBranch,
    ReplayMode,
    ReplaySession,
    ReplayStatus,
    TanukiChronicleEvent,
    WorldTreeContext,
)


class TestBranchReplayModels(unittest.TestCase):

    def test_hypothesis_branch_serialization(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        diff = CausalDiffRecord(
            modified_params={"temperature": 0.1, "model": "gemini-flash"},
            injected_artifact_ids=["sha256:abcd1234efgh5678"],
            reason="Evaluate temperature reduction on deterministic output",
        )
        branch = HypothesisBranch(
            branch_id="br_test_model",
            run_id="run_20260817_01",
            parent_branch_id="main",
            fork_point_event_id="ev_001_fork",
            fork_point_timestamp=now_iso,
            hypothesis_label="Low Temperature Hypothesis",
            hypothesis_details="Evaluate token drift under low temperature",
            causal_diff=diff,
            status=BranchStatus.ACTIVE,
            created_by_agent_id="cfde7f8a-9899-4257-98ba-b9cb46d80fe7",
            created_at=now_iso,
            updated_at=now_iso,
        )

        json_str = branch.model_dump_json()
        restored = HypothesisBranch.model_validate_json(json_str)
        self.assertEqual(restored.branch_id, "br_test_model")
        self.assertEqual(restored.causal_diff.modified_params["model"], "gemini-flash")
        self.assertEqual(restored.status, BranchStatus.ACTIVE)

    def test_replay_session_serialization(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        session = ReplaySession(
            replay_session_id="rep_sess_001",
            source_run_id="run_20260817_01",
            source_branch_id="main",
            start_event_id="ev_root",
            target_event_id="ev_003",
            current_event_id="ev_root",
            mode=ReplayMode.VIRTUAL_DETERMINISTIC,
            step_delay_ms=300.0,
            status=ReplayStatus.INITIALIZED,
            created_at=now_iso,
        )

        json_str = session.model_dump_json()
        restored = ReplaySession.model_validate_json(json_str)
        self.assertEqual(restored.replay_session_id, "rep_sess_001")
        self.assertEqual(restored.mode, ReplayMode.VIRTUAL_DETERMINISTIC)
        self.assertEqual(restored.step_delay_ms, 300.0)

    def test_branch_merge_record_serialization(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        rec = BranchMergeRecord(
            merge_id="merge_001",
            source_branch_id="br_hypo_01",
            target_branch_id="main",
            merge_event_id="ev_merge_001",
            strategy="three_way_causal_merge",
            rationale="Passes 100% tests with 3.2x latency gain.",
            reviewed_by_agent_id="agent_reviewer",
            created_at=now_iso,
        )

        json_str = rec.model_dump_json()
        restored = BranchMergeRecord.model_validate_json(json_str)
        self.assertEqual(restored.merge_id, "merge_001")
        self.assertEqual(restored.strategy, "three_way_causal_merge")


if __name__ == "__main__":
    unittest.main()
