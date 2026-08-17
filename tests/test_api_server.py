"""
Integration tests for ChronicleServer and REST/SSE API endpoints (tanuki_chronicle/server.py).
"""

import json
import tempfile
import threading
import time
import unittest
import urllib.request
import urllib.error

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.models import EventType, TanukiChronicleEvent, WorldTreeContext
from tanuki_chronicle.server import ChronicleServer
from tanuki_chronicle.storage import SqliteStorageBackend


class TestChronicleAPIServer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.db_path = f"{cls.temp_dir.name}/server_test.db"
        cls.cas_dir = f"{cls.temp_dir.name}/cas"
        cls.storage = SqliteStorageBackend(db_path=cls.db_path)
        cls.cas = CASStore(base_dir=cls.cas_dir)

        # Store a sample artifact
        cls.art_hash, _ = cls.cas.store_text("# Architectural Evidence\nValid.", ext="md")

        # Seed test events
        cls.run_id = "run_api_001"
        cls.e1 = TanukiChronicleEvent(
            run_id=cls.run_id,
            stage_id="1",
            agent_id="planner",
            event_type=EventType.TASK_INIT,
        )
        cls.e2 = TanukiChronicleEvent(
            run_id=cls.run_id,
            stage_id="2",
            agent_id="researcher",
            parent_event_ids=[cls.e1.event_id],
            output_artifact_ids=[cls.art_hash],
            event_type=EventType.ARTIFACT_CREATED,
        )
        cls.storage.append_events([cls.e1, cls.e2])

        # Start server on ephemeral port
        cls.port = 18096
        cls.server = ChronicleServer(
            host="127.0.0.1",
            port=cls.port,
            storage=cls.storage,
            cas=cls.cas,
        )
        cls.server_thread = threading.Thread(target=cls.server.httpd.serve_forever, daemon=True)
        cls.server_thread.start()
        time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.server.httpd.shutdown()
        cls.server.httpd.server_close()
        cls.storage.close()
        cls.temp_dir.cleanup()

    def _get(self, path: str):
        url = f"http://127.0.0.1:{self.port}{path}"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req) as resp:
            data = resp.read()
            content_type = resp.headers.get("Content-Type", "")
            if "application/json" in content_type:
                return json.loads(data.decode("utf-8")), resp.status
            return data.decode("utf-8"), resp.status

    def _post(self, path: str, payload: dict):
        url = f"http://127.0.0.1:{self.port}{path}"
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as resp:
            data = resp.read()
            return json.loads(data.decode("utf-8")), resp.status

    def test_health_check(self):
        data, status = self._get("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["service"], "tanuki-chronicle")

    def test_get_runs(self):
        data, status = self._get("/api/runs")
        self.assertEqual(status, 200)
        self.assertIn(self.run_id, data["runs"])

    def test_get_trace(self):
        # Create a dedicated isolated run for trace test
        trace_run_id = "run_trace_isolated"
        ev_a = TanukiChronicleEvent(run_id=trace_run_id, stage_id="1", agent_id="a1", event_type=EventType.TASK_INIT)
        ev_b = TanukiChronicleEvent(run_id=trace_run_id, stage_id="2", agent_id="a2", parent_event_ids=[ev_a.event_id], event_type=EventType.TASK_COMPLETED)
        self.storage.append_events([ev_a, ev_b])

        data, status = self._get(f"/api/tree/trace?run_id={trace_run_id}")
        self.assertEqual(status, 200)
        self.assertEqual(data["event_count"], 2)
        self.assertEqual(len(data["events"]), 2)

    def test_fork_branch_and_query(self):
        fork_payload = {
            "run_id": self.run_id,
            "source_event_id": self.e2.event_id,
            "hypothesis_label": "REST API Fork Test",
            "hypothesis_details": "Testing branch creation via HTTP POST",
            "causal_diff": {"modified_params": {"temperature": 0.0}},
            "created_by_agent_id": "test_agent",
        }
        res, status = self._post("/api/tree/fork", fork_payload)
        self.assertEqual(status, 201)
        branch_id = res["branch_id"]
        self.assertIsNotNone(branch_id)
        self.assertEqual(res["hypothesis_label"], "REST API Fork Test")

        # Query branches
        branches_data, b_status = self._get(f"/api/tree/branches?run_id={self.run_id}")
        self.assertEqual(b_status, 200)
        b_ids = [b["branch_id"] for b in branches_data["branches"]]
        self.assertIn(branch_id, b_ids)

        # Query single branch
        b_single, s_status = self._get(f"/api/tree/branches/{branch_id}")
        self.assertEqual(s_status, 200)
        self.assertEqual(b_single["branch_id"], branch_id)

    def test_causal_diff_endpoint(self):
        # Create a branch first
        fork_payload = {
            "run_id": self.run_id,
            "source_event_id": self.e2.event_id,
            "hypothesis_label": "Diff Test Branch",
        }
        branch_res, _ = self._post("/api/tree/fork", fork_payload)
        branch_id = branch_res["branch_id"]

        diff_res, status = self._get(f"/api/tree/branches/main/diff/{branch_id}?run_id={self.run_id}")
        self.assertEqual(status, 200)
        self.assertEqual(diff_res["lca_event_id"], self.e2.event_id)

    def test_replay_api_lifecycle(self):
        # Start replay
        replay_payload = {
            "source_run_id": self.run_id,
            "source_branch_id": "main",
            "mode": "virtual_deterministic",
        }
        rep_res, status = self._post("/api/tree/replay", replay_payload)
        self.assertEqual(status, 201)
        session_id = rep_res["replay_session_id"]

        # Step replay
        step_res, s_status = self._post(f"/api/tree/replay/{session_id}/step", {})
        self.assertEqual(s_status, 200)
        self.assertIsNotNone(step_res["event"])
        self.assertEqual(step_res["session"]["status"], "playing")

    def test_falsify_and_merge_endpoints(self):
        # Create a branch to falsify
        fork_res, _ = self._post("/api/tree/fork", {
            "run_id": self.run_id,
            "source_event_id": self.e2.event_id,
            "hypothesis_label": "Falsify Me",
        })
        b_falsify = fork_res["branch_id"]

        f_res, f_status = self._post(f"/api/tree/branches/{b_falsify}/falsify", {
            "falsification_evidence": "Disproven via test runner.",
        })
        self.assertEqual(f_status, 200)
        self.assertEqual(f_res["status"], "falsified")

        # Create a branch to merge
        merge_fork, _ = self._post("/api/tree/fork", {
            "run_id": self.run_id,
            "source_event_id": self.e2.event_id,
            "hypothesis_label": "Merge Me",
        })
        b_merge = merge_fork["branch_id"]

        m_res, m_status = self._post(f"/api/tree/branches/{b_merge}/merge", {
            "target_branch_id": "main",
            "decision_rationale": "High quality PR verified.",
        })
        self.assertEqual(m_status, 200)
        self.assertEqual(m_res["source_branch_id"], b_merge)

    def test_cas_artifact_endpoint(self):
        text, status = self._get(f"/api/artifacts/{self.art_hash}")
        self.assertEqual(status, 200)
        self.assertIn("Architectural Evidence", text)

    def test_dashboard_ui_endpoint(self):
        html, status = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("TANUKI Chronicle", html)
        self.assertIn("Hypothesis World Tree", html)


if __name__ == "__main__":
    unittest.main()
