"""
Comprehensive E2E Integration & Validation Test Suite for tanuki-news Production Pipeline.
Verifies Stage 2 Acceptance Criteria AC-1 through AC-4:
- AC-1: Single execution fan-out & CAS LCA node recording.
- AC-2: Backward compatibility for news.json.
- AC-3: Multi-worldlines REST API & Diff endpoints (/api/news/worldlines/*).
- AC-4: No-op Early Exit & 2-Phase Commit (Shadow Swap) rollback.
"""

import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request

from tanuki_chronicle import (
    BranchEngine,
    CASStore,
    ChronicleServer,
    DualStorageBackend,
    EventStatus,
    EventType,
    NewsHistoryResponse,
    NewsWorldlineDigest,
    SemanticCausalDiffReport,
    TanukiNewsForkPipeline,
    WorldlinesConfig,
)


class TestTanukiNewsProductionPipeline(unittest.TestCase):
    """
    Validation test suite for production fan-out, backward compatibility,
    REST APIs, 2-phase shadow swap, and early exit guards.
    """

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_news_prod_pipeline_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.sqlite_path = Path(self.temp_dir) / "chronicle.db"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.output_dir = Path(self.temp_dir) / "news_out"
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.storage = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.sqlite_path,
        )
        self.cas = CASStore(base_dir=self.cas_dir)
        self.branch_engine = BranchEngine(self.storage, self.cas)

        self.pipeline = TanukiNewsForkPipeline(
            storage=self.storage,
            cas=self.cas,
            branch_engine=self.branch_engine,
        )

        self.sample_candidates = [
            {
                "title": "Claude 3.7 Sonnet Released with Hybrid Reasoning",
                "url": "https://example.com/ai/claude-37",
                "source": "AI Daily",
                "category": "AI",
                "score": 4.8,
            },
            {
                "title": "NVIDIA Blackwell Ultra Architecture Unveiled",
                "url": "https://example.com/hardware/blackwell-ultra",
                "source": "TechNews",
                "category": "ガジェット",
                "score": 4.6,
            },
            {
                "title": "Zero-Copy IPC Architecture in Linux 6.19",
                "url": "https://example.com/os/linux-zero-copy",
                "source": "KernelWatch",
                "category": "アーキテクチャ",
                "score": 4.9,
            },
            {
                "title": "Smart Watch Battery Tech Breakthrough",
                "url": "https://example.com/gadget/battery-tech",
                "source": "Gizmodo",
                "category": "ガジェット",
                "score": 3.7,
            },
        ]

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_ac1_single_execution_fanout_and_cas_lca(self):
        """
        AC-1: Single execution fan-out concurrency produces news.json (alpha) and news_beta.json (beta)
        with CAS LCA node and Semantic Causal Diff report.
        """
        run_id = "run_prod_test_001"
        res = self.pipeline.run_production_pipeline(
            candidates=self.sample_candidates,
            run_id=run_id,
            output_dir=self.output_dir,
        )

        self.assertEqual(res["status"], "success")
        self.assertEqual(res["run_id"], run_id)
        self.assertIn("worldlines", res)
        self.assertIn("worldline_alpha", res["worldlines"])
        self.assertIn("worldline_beta", res["worldlines"])
        self.assertIsNotNone(res["causal_diff"])

        # Check files on disk (2PC commit swap)
        alpha_file = self.output_dir / "news.json"
        beta_file = self.output_dir / "news_beta.json"
        self.assertTrue(alpha_file.exists())
        self.assertTrue(beta_file.exists())

        # Check CAS candidate pool
        lca_cas_hash = res["candidate_pool_cas_id"]
        self.assertTrue(self.cas.exists(lca_cas_hash))
        retrieved_pool = json.loads(self.cas.retrieve_text(lca_cas_hash))
        self.assertEqual(len(retrieved_pool), len(self.sample_candidates))

        # Check trace DAG
        trace = self.storage.get_trace(run_id)
        self.assertGreaterEqual(len(trace.events), 5)
        event_types = [e.event_type for e in trace.events]
        self.assertIn(EventType.TASK_INIT, event_types)
        self.assertIn(EventType.REVIEW_EVALUATED, event_types)  # LCA node
        self.assertIn(EventType.ARTIFACT_CREATED, event_types)
        self.assertIn(EventType.TASK_COMPLETED, event_types)

    def test_ac2_backward_compatibility(self):
        """
        AC-2: news.json maintains standard list-of-items format for existing reader compatibility.
        """
        run_id = "run_prod_test_compat"
        self.pipeline.run_production_pipeline(
            candidates=self.sample_candidates,
            run_id=run_id,
            output_dir=self.output_dir,
        )

        alpha_file = self.output_dir / "news.json"
        with open(alpha_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertIsInstance(data, list)
        self.assertGreaterEqual(len(data), 1)
        item = data[0]
        self.assertIn("title", item)
        self.assertIn("url", item)
        self.assertIn("comment", item)
        self.assertIn("category", item)
        self.assertIn("score", item)

    def test_ac3_rest_api_worldlines_and_diff_endpoints(self):
        """
        AC-3: REST API endpoints for multi-worldlines, diff report, history, and replay.
        """
        run_id = "run_news_api_test_001"
        self.pipeline.run_production_pipeline(
            candidates=self.sample_candidates,
            run_id=run_id,
            output_dir=self.output_dir,
        )

        # Start background server
        server = ChronicleServer(
            host="127.0.0.1",
            port=0,
            storage=self.storage,
            cas=self.cas,
        )
        server.start(background=True)
        base_url = f"http://127.0.0.1:{server.port}"

        try:
            # 1. GET /api/news/worldlines/latest
            req = urllib.request.Request(f"{base_url}/api/news/worldlines/latest")
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["run_id"], run_id)
                self.assertIn("worldline_alpha", data["worldlines"])
                self.assertIn("worldline_beta", data["worldlines"])
                self.assertIsNotNone(data["causal_diff"])

            # 2. GET /api/news/worldlines/history
            req = urllib.request.Request(f"{base_url}/api/news/worldlines/history")
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                hist_data = json.loads(resp.read().decode("utf-8"))
                self.assertIn("runs", hist_data)
                self.assertGreaterEqual(len(hist_data["runs"]), 1)
                self.assertEqual(hist_data["runs"][0]["run_id"], run_id)

            # 3. GET /api/news/worldlines/{run_id}/diff
            req = urllib.request.Request(f"{base_url}/api/news/worldlines/{run_id}/diff")
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                diff_data = json.loads(resp.read().decode("utf-8"))
                self.assertIn("selection_jaccard_similarity", diff_data)
                self.assertIn("causal_depth_score_alpha", diff_data)
                self.assertIn("causal_depth_score_beta", diff_data)

            # 4. POST /api/news/worldlines/replay
            post_body = json.dumps({"run_id": run_id}).encode("utf-8")
            post_req = urllib.request.Request(
                f"{base_url}/api/news/worldlines/replay",
                data=post_body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(post_req, timeout=5) as resp:
                self.assertEqual(resp.status, 201)
                replay_res = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(replay_res["status"], "success")
                self.assertIn("replayed_run_id", replay_res)

        finally:
            server.stop()

    def test_ac4_noop_early_exit_and_2pc_rollback(self):
        """
        AC-4: No-op early exit with 0 candidates and 2-Phase commit rollback on exception.
        """
        # 1. No-op Early Exit test
        skip_run_id = "run_news_skip_001"
        res_skip = self.pipeline.run_production_pipeline(
            candidates=[],
            run_id=skip_run_id,
            output_dir=self.output_dir,
        )
        self.assertEqual(res_skip["status"], "skipped")
        self.assertEqual(res_skip["run_id"], skip_run_id)

        trace_skip = self.storage.get_trace(skip_run_id)
        self.assertEqual(len(trace_skip.events), 1)
        self.assertEqual(trace_skip.events[0].metadata.get("status"), "skipped")

        # 2. 2-Phase Commit Rollback on File Write Error
        failing_run_id = "run_news_fail_001"
        # Simulate read-only directory to force shadow swap error
        ro_dir = Path(self.temp_dir) / "ro_dir"
        ro_dir.mkdir()
        # Set file to unwriteable directory or mock
        existing_alpha = ro_dir / "news.json"
        existing_alpha.write_text("[]", encoding="utf-8")

        # Make directory unwriteable
        os.chmod(str(ro_dir), 0o444)
        try:
            with self.assertRaises(RuntimeError):
                self.pipeline.run_production_pipeline(
                    candidates=self.sample_candidates,
                    run_id=failing_run_id,
                    output_dir=ro_dir,
                )
        finally:
            os.chmod(str(ro_dir), 0o777)

        # Confirm no dangling .tmp files in ro_dir
        tmp_files = list(ro_dir.glob(".*tmp*"))
        self.assertEqual(len(tmp_files), 0)

    def test_ac5_worldline_article_generation_auto_beta(self):
        """
        AC-5: Deep-dive article generation from automatically selected Worldline β (和賀江ほむら).
        """
        from tanuki_chronicle.tanuki_news_pipeline import default_beta_article_generator

        run_id = "run_news_article_beta_001"
        res = self.pipeline.run_production_pipeline(
            candidates=self.sample_candidates,
            run_id=run_id,
            output_dir=self.output_dir,
            generate_article=True,
            article_worldline="auto",
            article_generator_fn=lambda c, p: default_beta_article_generator(c),
        )

        self.assertEqual(res["status"], "success")
        self.assertIsNotNone(res.get("article"))
        self.assertEqual(res.get("selected_article_worldline"), "worldline_beta_deep_reasoning")

        article = res["article"]
        self.assertEqual(article["persona"], "和賀江ほむら")
        self.assertEqual(article["category"], "ほむらの深層推論")
        self.assertIn("ほむら", article["title"])

        # Check CAS storage
        art_cas = article["cas_hash"]
        self.assertTrue(self.cas.exists(art_cas))

        # Check file on disk
        art_file = self.output_dir / "articles" / article["filename"]
        self.assertTrue(art_file.exists())
        with open(art_file, "r", encoding="utf-8") as f:
            saved_data = json.load(f)
            self.assertEqual(saved_data["persona"], "和賀江ほむら")
            self.assertIn("## **🔍 ピックアップニュースの分析と深層因果解説**", saved_data["content"])
            self.assertIn("## **🏮 ほむらの思索の記録**", saved_data["content"])
            self.assertIn("## **🎨 思考のイラストプロンプト**", saved_data["content"])
            self.assertIn("Homura Wagae", saved_data["content"])
            self.assertIn("## **🛠️ TANUKIプロジェクトにおける取扱方針**", saved_data["content"])

        # Verify Chronicle DAG events
        trace = self.storage.get_trace(run_id)
        stage_4_events = [e for e in trace.events if e.stage_id == 4]
        self.assertGreaterEqual(len(stage_4_events), 2)
        event_types = [e.event_type for e in stage_4_events]
        self.assertIn(EventType.STAGE_TRANSITION, event_types)
        self.assertIn(EventType.ARTIFACT_CREATED, event_types)

    def test_ac6_worldline_article_generation_explicit_alpha(self):
        """
        AC-6: Deep-dive article generation from explicitly selected Worldline α (天知たぬき).
        """
        from tanuki_chronicle.tanuki_news_pipeline import default_alpha_article_generator

        run_id = "run_news_article_alpha_001"
        res = self.pipeline.run_production_pipeline(
            candidates=self.sample_candidates,
            run_id=run_id,
            output_dir=self.output_dir,
            generate_article=True,
            article_worldline="alpha",
            article_generator_fn=lambda c, p: default_alpha_article_generator(c),
        )

        self.assertEqual(res["status"], "success")
        self.assertIsNotNone(res.get("article"))
        self.assertEqual(res.get("selected_article_worldline"), "worldline_alpha")

        article = res["article"]
        self.assertEqual(article["persona"], "天知たぬき")
        self.assertEqual(article["category"], "たぬきちゃんのニュース日記")
        self.assertIn("たぬきちゃん", article["title"])

        # Check file on disk
        art_file = self.output_dir / "articles" / article["filename"]
        self.assertTrue(art_file.exists())
        with open(art_file, "r", encoding="utf-8") as f:
            saved_data = json.load(f)
            self.assertEqual(saved_data["persona"], "天知たぬき")
            self.assertIn("## **🏮 たぬきちゃんのニュース日記**", saved_data["content"])
            self.assertIn("tanuki-chan", saved_data["content"])


if __name__ == "__main__":
    unittest.main()
