"""
E2E Integration & Validation Test Suite for tanuki-news Fork/Replay and LCA Causal Diff.
Validates Acceptance Criteria AC-1 through AC-5 from tanuki_news_fork_replay_spec.md.
"""

from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import urllib.error
import json

from tanuki_chronicle import (
    BranchEngine,
    CASStore,
    CausalDiffEngine,
    DiffEngine,
    DualStorageBackend,
    EventStatus,
    EventType,
    ExecutionTrace,
    NewsPersona,
    NewsTopicWeights,
    NewsWorldlineDigest,
    ReplayEngine,
    ReplayMode,
    SemanticCausalDiffReport,
    TanukiChronicleEvent,
    TanukiNewsCausalDiff,
    TanukiNewsForkPipeline,
    TraceAnalyzer,
)


class TestTanukiNewsForkReplayE2E(unittest.TestCase):
    """
    E2E verification of worldline branching, zero-I/O replay, and semantic causal differentials.
    """

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_news_fork_replay_e2e_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.sqlite_path = Path(self.temp_dir) / "chronicle.db"
        self.cas_dir = Path(self.temp_dir) / "cas"

        self.storage = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.sqlite_path,
        )
        self.cas = CASStore(base_dir=self.cas_dir)
        self.branch_engine = BranchEngine(self.storage, self.cas)
        self.replay_engine = ReplayEngine(self.storage, self.cas, self.branch_engine)
        self.diff_engine = DiffEngine(self.storage, self.cas)

        self.pipeline = TanukiNewsForkPipeline(
            storage=self.storage,
            cas=self.cas,
            branch_engine=self.branch_engine,
            replay_engine=self.replay_engine,
            diff_engine=self.diff_engine,
        )

        self.run_id = "run_news_fork_e2e_001"

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_e2e_full_fork_replay_and_causal_diff(self):
        """
        Comprehensive E2E execution testing all acceptance criteria AC-1 to AC-5.
        """
        # Execute pipeline
        digest_alpha, digest_beta, report, trace = self.pipeline.run_fork_replay_experiment(
            run_id=self.run_id
        )

        # ----------------------------------------------------------------------
        # AC-1: Deterministic LCA & Zero Network I/O Replay Verification
        # ----------------------------------------------------------------------
        # Simulate complete network blackout
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Network unreachable")):
            # Replay from LCA node using ReplayEngine
            lca_replay_data = self.replay_engine.replay_from_node(report.lca_event_id)
            self.assertIsNotNone(lca_replay_data)
            self.assertIn("raw_payload", lca_replay_data)
            replayed_pool = lca_replay_data["raw_payload"]
            self.assertIsInstance(replayed_pool, list)
            self.assertEqual(len(replayed_pool), 8)

        # ----------------------------------------------------------------------
        # AC-2: Causal DAG Acyclicity & Topological Sort Verification
        # ----------------------------------------------------------------------
        dag = trace.get_dag()
        self.assertIsInstance(dag, dict)
        self.assertTrue(len(dag) >= 6)

        # Verify topological sort
        sorted_events = trace.topological_sort()
        self.assertEqual(len(sorted_events), len(trace.events))
        sorted_ids = [e.event_id for e in sorted_events]

        # Verify LCA calculation between alpha branch tip and beta branch tip
        alpha_events = [e for e in trace.events if e.world_tree and e.world_tree.branch_id == "worldline_alpha" and e.event_type == EventType.ARTIFACT_CREATED]
        beta_events = [e for e in trace.events if e.world_tree and e.world_tree.branch_id == "worldline_beta_deep_reasoning" and e.event_type == EventType.ARTIFACT_CREATED]
        
        self.assertTrue(len(alpha_events) >= 1)
        self.assertTrue(len(beta_events) >= 1)

        head_alpha = alpha_events[-1].event_id
        head_beta = beta_events[-1].event_id
        calculated_lca = trace.find_lca(head_alpha, head_beta)
        self.assertEqual(calculated_lca, report.lca_event_id)

        # ----------------------------------------------------------------------
        # AC-3: CAS Hash Separation and Immutability Verification
        # ----------------------------------------------------------------------
        self.assertNotEqual(digest_alpha.cas_artifact_id, digest_beta.cas_artifact_id)
        self.assertTrue(digest_alpha.cas_artifact_id.startswith("sha256:"))
        self.assertTrue(digest_beta.cas_artifact_id.startswith("sha256:"))

        # Check that both CAS entries exist and contain valid JSON
        self.assertTrue(self.cas.exists(digest_alpha.cas_artifact_id))
        self.assertTrue(self.cas.exists(digest_beta.cas_artifact_id))

        retrieved_alpha_json = self.cas.retrieve_text(digest_alpha.cas_artifact_id)
        retrieved_beta_json = self.cas.retrieve_text(digest_beta.cas_artifact_id)

        items_alpha_parsed = json.loads(retrieved_alpha_json)
        items_beta_parsed = json.loads(retrieved_beta_json)

        self.assertEqual(len(items_alpha_parsed), 5)  # Alpha: top 5
        self.assertEqual(len(items_beta_parsed), 3)   # Beta: top 3

        # ----------------------------------------------------------------------
        # AC-4: Semantic Causal Diff Report Verification
        # ----------------------------------------------------------------------
        self.assertIsInstance(report, SemanticCausalDiffReport)
        self.assertEqual(report.lca_event_id, calculated_lca)
        self.assertEqual(report.branch_alpha_id, "worldline_alpha")
        self.assertEqual(report.branch_beta_id, "worldline_beta_deep_reasoning")

        # Jaccard selection metrics
        self.assertGreaterEqual(report.selection_jaccard_similarity, 0.0)
        self.assertLessEqual(report.selection_jaccard_similarity, 1.0)
        self.assertEqual(report.overlap_count + report.unique_to_alpha_count, 5)
        self.assertEqual(report.overlap_count + report.unique_to_beta_count, 3)

        # Causal depth score and comment length delta
        self.assertGreater(report.average_comment_length_beta, report.average_comment_length_alpha)
        depth_delta = report.causal_depth_score_beta - report.causal_depth_score_alpha
        self.assertGreaterEqual(depth_delta, 1.0, f"Expected causal depth delta >= 1.0, got {depth_delta}")
        self.assertFalse(report.is_falsified)
        self.assertIsNotNone(report.raw_text_diff)
        self.assertIn("worldline_alpha", report.raw_text_diff)
        self.assertIn("worldline_beta", report.raw_text_diff)

        # ----------------------------------------------------------------------
        # Trace and Storage Dual Consistency
        # ----------------------------------------------------------------------
        sqlite_events = self.storage.sqlite.get_events(run_id=self.run_id)
        jsonl_events = self.storage.jsonl.get_events(run_id=self.run_id)
        self.assertEqual(len(sqlite_events), len(jsonl_events))

        analyzer = TraceAnalyzer.from_storage(self.storage, self.run_id)
        mermaid = analyzer.to_mermaid_dag()
        self.assertIn("graph TD", mermaid)

    def test_causal_diff_model_validation_and_bounds(self):
        """Test parameter validation of TanukiNewsCausalDiff schema."""
        # Valid temperature
        valid_diff = TanukiNewsCausalDiff(
            modified_params={"temperature": 0.2, "persona": "和賀江ほむら"},
            reason="Deep analysis hypothesis",
        )
        self.assertEqual(valid_diff.modified_params["temperature"], 0.2)

        # Invalid temperature > 2.0
        with self.assertRaises(ValueError):
            TanukiNewsCausalDiff(
                modified_params={"temperature": 2.5},
                reason="Invalid temperature",
            )

        # Invalid temperature < 0.0
        with self.assertRaises(ValueError):
            TanukiNewsCausalDiff(
                modified_params={"temperature": -0.1},
                reason="Negative temperature",
            )

    def test_jaccard_similarity_calculation_edge_cases(self):
        """Test Jaccard calculation on identical, partial, and disjoint sets."""
        urls_a = ["https://ex.com/1", "https://ex.com/2", "https://ex.com/3"]
        urls_b = ["https://ex.com/1", "https://ex.com/2", "https://ex.com/3"]
        sim, u_a, u_b, ov = CausalDiffEngine.calculate_jaccard_similarity(urls_a, urls_b)
        self.assertEqual(sim, 1.0)
        self.assertEqual(u_a, 0)
        self.assertEqual(u_b, 0)
        self.assertEqual(ov, 3)

        urls_c = ["https://ex.com/4", "https://ex.com/5"]
        sim, u_a, u_c, ov = CausalDiffEngine.calculate_jaccard_similarity(urls_a, urls_c)
        self.assertEqual(sim, 0.0)
        self.assertEqual(u_a, 3)
        self.assertEqual(u_c, 2)
        self.assertEqual(ov, 0)


if __name__ == "__main__":
    unittest.main()
