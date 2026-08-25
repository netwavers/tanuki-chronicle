"""
Unit and Integration tests for TANUKI Chronicle REST API & Web Server.
"""

import json
from pathlib import Path
import shutil
import tempfile
import time
import unittest
import urllib.request
import urllib.parse

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.logger import ChronicleLogger
from tanuki_chronicle.models import EventType, EventStatus
from tanuki_chronicle.server import ChronicleServer
from tanuki_chronicle.storage import SqliteStorageBackend, DualStorageBackend


class TestChronicleServer(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_server_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.db_path = Path(self.temp_dir) / "test.db"
        self.cas_dir = Path(self.temp_dir) / "artifacts"

        self.cas = CASStore(base_dir=self.cas_dir)
        self.storage = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.db_path,
        )

        # Seed sample run data
        self.run_id = "run-api-test-01"
        self.logger = ChronicleLogger(
            run_id=self.run_id,
            stage_id=1,
            agent_id="agent-planner",
            agent_name="天知たぬき",
            storage=self.storage,
            cas=self.cas,
        )

        # 1. Task init
        self.ev1 = self.logger.task_init(title="世界樹APIサーバーの実装", description="REST APIとDashboardの実装")

        # 2. Artifact created in Stage 1
        self.art_spec, self.ev2 = self.logger.record_artifact(
            name="spec.md",
            content="# World Tree API Specification\n\nREST endpoints for graph traversal.",
            mime_type="text/markdown",
        )

        # 3. Transition to Stage 2
        self.ev3 = self.logger.stage_transition(2, reason="Moving to Implementation")
        self.logger.set_agent("agent-dev", "稲村ヶ崎みぞれ")

        # 4. Tool call span
        with self.logger.trace_tool("git.commit", arguments={"message": "feat: API server"}) as ctx:
            ctx.set_result(summary="Committed 4 files")
        self.ev4 = ctx.completion_event

        # 5. Derived Artifact created in Stage 2
        self.art_code, self.ev5 = self.logger.record_artifact(
            name="server.py",
            content="class ChronicleServer:\n    pass\n",
            mime_type="text/x-python",
            input_artifact_ids=[self.art_spec.artifact_id],
        )

        # 6. Task completed
        self.ev6 = self.logger.task_completed(summary="API Server implemented successfully", output_artifact_ids=[self.art_code.artifact_id])

        # Start background server on random available port (port=0)
        self.server = ChronicleServer(
            host="127.0.0.1",
            port=0,
            storage=self.storage,
            cas=self.cas,
        )
        self.server.start(block=False)
        time.sleep(0.05)  # Allow socket to bind

        self.base_url = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self):
        self.server.stop()
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _get(self, path: str, headers: dict = None) -> tuple[int, dict, bytes]:
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(url, headers=headers or {})
        try:
            with urllib.request.urlopen(req) as resp:
                status = resp.status
                resp_headers = dict(resp.headers)
                body = resp.read()
                return status, resp_headers, body
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers), err.read()

    def _get_json(self, path: str) -> tuple[int, dict]:
        status, headers, body = self._get(path)
        data = json.loads(body.decode("utf-8"))
        return status, data

    def test_health_endpoint(self):
        status, data = self._get_json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["total_runs"], 1)

    def test_dashboard_ui(self):
        status, headers, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"TANUKI Chronicle", body)
        self.assertIn(b"World Tree", body)

        status, headers, body = self._get("/dashboard")
        self.assertEqual(status, 200)

    def test_list_runs(self):
        status, data = self._get_json("/api/runs")
        self.assertEqual(status, 200)
        self.assertIn("runs", data)
        self.assertEqual(len(data["runs"]), 1)

        run = data["runs"][0]
        self.assertEqual(run["run_id"], self.run_id)
        self.assertEqual(run["title"], "世界樹APIサーバーの実装")
        self.assertGreaterEqual(run["event_count"], 6)
        self.assertEqual(run["status"], "success")

    def test_run_detail(self):
        status, data = self._get_json(f"/api/runs/{self.run_id}")
        self.assertEqual(status, 200)
        self.assertEqual(data["run_id"], self.run_id)
        self.assertIn("stages", data)
        self.assertGreaterEqual(data["total_events"], 6)

    def test_run_tree_graph_data(self):
        status, data = self._get_json(f"/api/runs/{self.run_id}/tree")
        self.assertEqual(status, 200)
        self.assertEqual(data["run_id"], self.run_id)
        self.assertIn("nodes", data)
        self.assertIn("edges", data)
        self.assertIn("artifacts", data)
        self.assertIn("stages", data)

        # Check nodes
        node_ids = {n["id"] for n in data["nodes"]}
        self.assertIn(self.ev1.event_id, node_ids)
        self.assertIn(self.art_spec.artifact_id, node_ids)
        self.assertIn(self.art_code.artifact_id, node_ids)

        # Check edges
        edge_types = {e["type"] for e in data["edges"]}
        self.assertIn("causal", edge_types)
        self.assertIn("artifact_output", edge_types)
        self.assertIn("artifact_input", edge_types)

    def test_run_timeline(self):
        status, data = self._get_json(f"/api/runs/{self.run_id}/timeline")
        self.assertEqual(status, 200)
        self.assertEqual(data["run_id"], self.run_id)
        self.assertEqual(data["schema_version"], "v0.1")
        self.assertIn("stages", data)
        self.assertGreaterEqual(len(data["stages"]), 2)
        stage1 = data["stages"][0]
        self.assertIn("spans", stage1)
        self.assertGreaterEqual(len(stage1["spans"]), 1)

    def test_run_events_filtering(self):
        # All events
        status, data = self._get_json(f"/api/runs/{self.run_id}/events")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(data["total"], 6)

        # Filter by stage
        status, data = self._get_json(f"/api/runs/{self.run_id}/events?stage_id=1")
        self.assertEqual(status, 200)
        for ev in data["events"]:
            self.assertEqual(str(ev["stage_id"]), "1")

        # Filter by limit
        status, data = self._get_json(f"/api/runs/{self.run_id}/events?limit=2")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["events"]), 2)

    def test_artifact_content_preview(self):
        # Test preview with URL-encoded artifact URI
        encoded_id = urllib.parse.quote(self.art_spec.artifact_id, safe="")
        status, data = self._get_json(f"/api/artifacts/{encoded_id}/content")
        self.assertEqual(status, 200)
        self.assertEqual(data["artifact_id"], self.art_spec.artifact_id)
        self.assertIn("World Tree API Specification", data["content"])
        self.assertEqual(data["is_binary"], False)
        self.assertTrue(data["exists"])

        # Test preview with content_hash directly
        status, data = self._get_json(f"/api/artifacts/{self.art_spec.content_hash}/content")
        self.assertEqual(status, 200)
        self.assertIn("World Tree API Specification", data["content"])

    def test_artifact_content_raw_stream(self):
        encoded_id = urllib.parse.quote(self.art_spec.artifact_id, safe="")
        status, headers, body = self._get(f"/api/artifacts/{encoded_id}/content?raw=true")
        self.assertEqual(status, 200)
        self.assertIn(b"World Tree API Specification", body)
        self.assertIn("text/markdown", headers.get("Content-Type", ""))

    def test_artifact_lineage_graph(self):
        encoded_id = urllib.parse.quote(self.art_code.artifact_id, safe="")
        status, data = self._get_json(f"/api/artifacts/{encoded_id}/lineage")
        self.assertEqual(status, 200)
        self.assertEqual(data["artifact_id"], self.art_code.artifact_id)
        self.assertIn(self.art_spec.artifact_id, data["antecedent_artifacts"])
        self.assertIsNotNone(data["producing_event"])
        self.assertGreaterEqual(len(data["nodes"]), 2)

    def test_single_event_endpoint(self):
        status, data = self._get_json(f"/api/events/{self.ev1.event_id}")
        self.assertEqual(status, 200)
        self.assertEqual(data["event_id"], self.ev1.event_id)
        self.assertEqual(data["event_type"], EventType.TASK_INIT.value)

    def test_cors_headers(self):
        status, headers, _ = self._get("/api/runs")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")

    def test_404_not_found(self):
        status, data = self._get_json("/api/runs/non-existent-run/tree")
        self.assertEqual(status, 404)
        self.assertIn("error", data)

        status, data = self._get_json("/api/artifacts/non-existent-art/content")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
