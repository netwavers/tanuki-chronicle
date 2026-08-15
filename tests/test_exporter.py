"""
Unit tests for Standalone HTML Exporter.
"""

from pathlib import Path
import shutil
import tempfile
import unittest

from tanuki_chronicle import (
    ChronicleLogger,
    CASStore,
    JsonlStorageBackend,
    export_standalone_html,
)


class TestStandaloneHTMLExporter(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_exporter_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.storage = JsonlStorageBackend(base_dir=self.runs_dir)
        self.cas = CASStore(base_dir=self.cas_dir)

        self.run_id = "run-export-test"
        logger = ChronicleLogger(
            run_id=self.run_id,
            stage_id=1,
            agent_id="agent-mizore",
            agent_name="稲村ヶ崎みぞれ",
            storage=self.storage,
            cas=self.cas,
        )
        logger.task_init(title="エクスポートテスト")
        logger.record_artifact("doc.md", "# Exported Doc")
        logger.task_completed(summary="Completed")

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_export_standalone_html_generation(self):
        out_file = Path(self.temp_dir) / "dashboard.html"
        html_str = export_standalone_html(
            trace_or_storage=self.storage,
            run_id=self.run_id,
            output_path=out_file,
        )

        self.assertTrue(out_file.exists())
        self.assertIn("<!DOCTYPE html>", html_str)
        self.assertIn("TANUKI Chronicle", html_str)
        # CSS should be inlined
        self.assertIn("<style>", html_str)
        self.assertIn("--bg-app:", html_str)
        # Trace JSON should be embedded
        self.assertIn("window.__EMBEDDED_CHRONICLE_TRACE__", html_str)
        self.assertIn(self.run_id, html_str)
        # JS engine inlined
        self.assertIn("buildDagLayout", html_str)


if __name__ == "__main__":
    unittest.main()
