"""
Unit tests for TANUKI Chronicle World Tree Web Dashboard Server & REST API.
"""

import json
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request

from tanuki_chronicle import (
    ChronicleLogger,
    CASStore,
    JsonlStorageBackend,
    start_dashboard_server,
)


class TestChronicleDashboardServer(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_server_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.storage = JsonlStorageBackend(base_dir=self.runs_dir)
        self.cas = CASStore(base_dir=self.cas_dir)

        # Populate a sample trace
        self.run_id = "run-test-dashboard"
        logger = ChronicleLogger(
            run_id=self.run_id,
            stage_id=1,
            agent_id="agent-mizore",
            agent_name="稲村ヶ崎みぞれ",
            storage=self.storage,
            cas=self.cas,
        )
        logger.task_init(title="ダッシュボードテスト")
        with logger.trace_tool("calc", {"expr": "1+1"}) as ctx:
            ctx.set_result(summary="2")
        self.art, _ = logger.record_artifact("test_output.md", "# Test Artifact Content")
        logger.task_completed(summary="Completed successfully")

        # Start background server on ephemeral port
        self.port = 18890
        self.host = "127.0.0.1"
        self.server = start_dashboard_server(
            storage=self.storage,
            cas=self.cas,
            host=self.host,
            port=self.port,
            open_browser=False,
        )
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        time.sleep(0.05)  # brief warmup

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _get(self, path: str) -> tuple[int, bytes, dict]:
        url = f"http://{self.host}:{self.port}{path}"
        req = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(req) as resp:
                headers = dict(resp.getheaders())
                return resp.status, resp.read(), headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_serve_static_index_html(self):
        status, body, headers = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"<!DOCTYPE html>", body)
        self.assertIn(b"TANUKI Chronicle", body)
        self.assertIn("text/html", headers.get("Content-Type", ""))

    def test_serve_static_css(self):
        status, body, headers = self._get("/app.css")
        self.assertEqual(status, 200)
        self.assertIn(b"--bg-app:", body)
        self.assertIn("text/css", headers.get("Content-Type", ""))

    def test_serve_static_js(self):
        status, body, headers = self._get("/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"TANUKI Chronicle", body)
        self.assertIn("javascript", headers.get("Content-Type", ""))

    def test_api_list_runs(self):
        status, body, _ = self._get("/api/runs")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("runs", data)
        self.assertEqual(len(data["runs"]), 1)
        self.assertEqual(data["runs"][0]["run_id"], self.run_id)
        # 5 events: task_init, tool_call_started, tool_call_completed, artifact_created, task_completed
        self.assertEqual(data["runs"][0]["event_count"], 5)
        self.assertIn("稲村ヶ崎みぞれ", data["runs"][0]["agents"])

    def test_api_run_detail(self):
        status, body, _ = self._get(f"/api/runs/{self.run_id}")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["run_id"], self.run_id)
        self.assertEqual(len(data["events"]), 5)
        self.assertIn("dag_adjacency", data)
        self.assertIn("artifacts", data)
        self.assertIn(self.art.artifact_id, data["artifacts"])

    def test_api_lineage(self):
        encoded_art_id = urllib.parse.quote(self.art.artifact_id, safe="")
        status, body, _ = self._get(f"/api/runs/{self.run_id}/lineage/{encoded_art_id}")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["target_artifact_id"], self.art.artifact_id)
        self.assertTrue(len(data["lineage_events"]) >= 1)

    def test_api_artifact_cas_content(self):
        encoded_art_id = urllib.parse.quote(self.art.artifact_id, safe="")
        status, body, _ = self._get(f"/api/artifacts/{encoded_art_id}")
        self.assertEqual(status, 200)
        self.assertEqual(body.decode("utf-8"), "# Test Artifact Content")

    def test_api_upload_jsonl(self):
        sample_event = {
            "event_id": "ev-upload-001",
            "run_id": "run-uploaded-test",
            "stage_id": 1,
            "agent_id": "agent-test",
            "event_type": "task_init",
            "timestamp": "2026-08-15T12:00:00Z",
            "status": "success",
            "metadata": {"title": "Uploaded Task"}
        }
        jsonl_payload = json.dumps(sample_event) + "\n"

        url = f"http://{self.host}:{self.port}/api/upload"
        req = urllib.request.Request(
            url,
            data=jsonl_payload.encode("utf-8"),
            headers={"Content-Type": "application/x-ndjson"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            res_data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(res_data["status"], "success")
            self.assertEqual(res_data["events_imported"], 1)

        # Verify run is now listed in storage
        runs = self.storage.list_runs()
        self.assertIn("run-uploaded-test", runs)


if __name__ == "__main__":
    unittest.main()
