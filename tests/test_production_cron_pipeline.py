"""
Integration test suite for Production Cron Runner and 2PC Shadow Swap.
Tests:
- verify_cron_runner() diagnostic helper
- 2PC shadow swap atomic commit of news.json, news_beta.json, diff_report.json
- No-op early exit with 0 candidates
- CLI main() arguments (--daily, --verify-cron, --dry-run)
"""

import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.storage import DualStorageBackend
from tanuki_chronicle.tanuki_news_pipeline import (
    TanukiNewsChroniclePipeline,
    verify_cron_runner,
    main,
)


class TestProductionCronPipeline(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_prod_cron_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.sqlite_path = Path(self.temp_dir) / "chronicle.db"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.storage = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.sqlite_path,
        )
        self.cas = CASStore(base_dir=self.cas_dir)
        self.pipeline = TanukiNewsChroniclePipeline(storage=self.storage, cas=self.cas)

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_verify_cron_runner(self):
        diag = verify_cron_runner()
        self.assertTrue(diag["all_passed"])
        self.assertTrue(diag["checks"]["noop_early_exit"]["passed"])
        self.assertTrue(diag["checks"]["2pc_shadow_swap"]["passed"])
        self.assertTrue(diag["checks"]["causal_diff_integrity"]["passed"])

    def test_noop_early_exit_when_empty(self):
        result = self.pipeline.run_daily_pipeline(raw_articles=[])
        self.assertEqual(result["status"], "skipped")
        self.assertIn("No new candidates", result["reason"])

    def test_2pc_shadow_swap_commit_all_three_deliverables(self):
        out_alpha = Path(self.temp_dir) / "deliverables" / "news.json"
        out_beta = Path(self.temp_dir) / "deliverables" / "news_beta.json"
        out_diff = Path(self.temp_dir) / "deliverables" / "diff_report.json"

        articles = [
            {
                "title": "Tanuki Chronicle 2PC Shadow Swap Deployed",
                "summary": "Full multi-worldline atomic swapping enabled.",
                "url": "https://example.com/tanuki-1",
                "category": "Architecture",
                "published_at": "2026-08-18T00:00:00Z",
            }
        ]

        result = self.pipeline.run_daily_pipeline(
            raw_articles=articles,
            output_news_json=out_alpha,
            output_news_beta_json=out_beta,
            output_diff_report_json=out_diff,
        )

        self.assertEqual(result["status"], "success")
        self.assertTrue(out_alpha.exists())
        self.assertTrue(out_beta.exists())
        self.assertTrue(out_diff.exists())

        # Verify JSON syntax and content of all 3 deliverables
        with open(out_alpha, "r", encoding="utf-8") as f:
            data_alpha = json.load(f)
            self.assertIsInstance(data_alpha, list)
            self.assertEqual(len(data_alpha), 1)
            self.assertEqual(data_alpha[0]["title"], "Tanuki Chronicle 2PC Shadow Swap Deployed")

        with open(out_beta, "r", encoding="utf-8") as f:
            data_beta = json.load(f)
            self.assertIsInstance(data_beta, list)
            self.assertEqual(len(data_beta), 1)

        with open(out_diff, "r", encoding="utf-8") as f:
            data_diff = json.load(f)
            self.assertIn("selection_jaccard_similarity", data_diff)

    def test_cli_verify_cron_flag(self):
        with patch("sys.argv", ["tanuki_news_pipeline", "--verify-cron"]):
            with self.assertRaises(SystemExit) as cm:
                main()
            self.assertEqual(cm.exception.code, 0)

    def test_cli_daily_dry_run_flag(self):
        with patch("sys.argv", ["tanuki_news_pipeline", "--daily", "--dry-run", "--runs-dir", str(self.runs_dir), "--db-path", str(self.sqlite_path), "--cas-dir", str(self.cas_dir)]):
            with self.assertRaises(SystemExit) as cm:
                main()
            self.assertEqual(cm.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
