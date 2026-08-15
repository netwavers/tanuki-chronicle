"""
Unit tests for CLI interface.
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tanuki_chronicle import (
    ChronicleLogger,
    CASStore,
    JsonlStorageBackend,
)


class TestChronicleCLI(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_cli_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.storage = JsonlStorageBackend(base_dir=self.runs_dir)
        self.cas = CASStore(base_dir=self.cas_dir)

        self.run_id = "run-cli-test-01"
        logger = ChronicleLogger(
            run_id=self.run_id,
            stage_id=1,
            agent_id="agent-cli",
            agent_name="CLI Agent",
            storage=self.storage,
            cas=self.cas,
        )
        logger.task_init(title="CLI Test Run")
        logger.record_artifact("cli_output.md", "# CLI Output")
        logger.task_completed(summary="CLI Task Complete")

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _run_cli(self, args: list[str]) -> subprocess.CompletedProcess:
        cmd = [sys.executable, "-m", "tanuki_chronicle"] + args
        return subprocess.run(
            cmd,
            cwd=str(Path(__file__).parent.parent),
            capture_output=True,
            text=True,
        )

    def test_cli_help(self):
        res = self._run_cli(["--help"])
        self.assertEqual(res.returncode, 0)
        self.assertIn("dashboard", res.stdout)
        self.assertIn("export-html", res.stdout)
        self.assertIn("trace", res.stdout)
        self.assertIn("verify", res.stdout)

    def test_cli_runs_and_trace(self):
        res = self._run_cli(["--runs-dir", str(self.runs_dir), "runs"])
        self.assertEqual(res.returncode, 0)
        self.assertIn(self.run_id, res.stdout)

        res_trace = self._run_cli(["--runs-dir", str(self.runs_dir), "trace", self.run_id])
        self.assertEqual(res_trace.returncode, 0)
        self.assertIn("Chronicle Execution Trace Report", res_trace.stdout)

    def test_cli_export_html(self):
        out_html = Path(self.temp_dir) / "exported_cli.html"
        res = self._run_cli([
            "--runs-dir", str(self.runs_dir),
            "export-html", self.run_id,
            "--output", str(out_html),
        ])
        self.assertEqual(res.returncode, 0)
        self.assertTrue(out_html.exists())
        self.assertIn("<!DOCTYPE html>", out_html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
