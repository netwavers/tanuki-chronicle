"""
API and SSE integration tests for Chronicle Debate World Tree endpoints.
Tests:
- GET /api/debate/trees
- POST /api/debate/trees/create
- GET /api/debate/trees/{tree_id}
- POST /api/debate/trees/{tree_id}/fork
- POST /api/debate/trees/{tree_id}/step
- POST /api/debate/trees/{tree_id}/replay
- GET /api/debate/trees/{tree_id}/payload/{hash}
- GET /api/debate/trees/{tree_id}/diff
"""

import json
from pathlib import Path
import shutil
import tempfile
import time
import unittest
import urllib.request
import urllib.parse
import urllib.error

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.debate import DebateEngine
from tanuki_chronicle.server import ChronicleServer
from tanuki_chronicle.storage import DualStorageBackend


class TestDebateAPI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_debate_api_")

        self.storage = DualStorageBackend(
            jsonl_dir=Path(self.temp_dir) / "runs",
            sqlite_path=Path(self.temp_dir) / "chronicle.db",
        )
        self.cas = CASStore(base_dir=Path(self.temp_dir) / "cas")
        self.debate_engine = DebateEngine(storage=self.storage, cas=self.cas)

        self.server = ChronicleServer(
            host="127.0.0.1",
            port=0,
            storage=self.storage,
            cas=self.cas,
            debate_engine=self.debate_engine,
        )
        self.server.start(background=True)
        self.base_url = f"http://127.0.0.1:{self.server.port}"
        time.sleep(0.3)

    def tearDown(self):
        self.server.stop()
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _get(self, path: str):
        req = urllib.request.Request(f"{self.base_url}{path}")
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _post(self, path: str, payload: dict):
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_debate_api_lifecycle(self):
        # 1. List trees (initially empty)
        status, data = self._get("/api/debate/trees")
        self.assertEqual(status, 200)
        self.assertEqual(data["trees"], [])

        # 2. Create debate tree
        status, tree = self._post("/api/debate/trees/create", {
            "topic": "分散キャッシュとMerkle因果グラフの最適化",
            "root_context_event_id": "ev_lca_001",
            "max_rounds": 4,
        })
        self.assertIn(status, [200, 201])
        tree_id = tree["tree_id"]
        self.assertTrue(tree_id.startswith("tree_deb_"))
        self.assertEqual(tree["topic"], "分散キャッシュとMerkle因果グラフの最適化")

        # 3. Get tree
        status, loaded = self._get(f"/api/debate/trees/{tree_id}")
        self.assertEqual(status, 200)
        self.assertEqual(loaded["tree_id"], tree_id)

        # 4. Fork hypothesis
        status, h_node = self._post(f"/api/debate/trees/{tree_id}/fork", {
            "author_persona_id": "persona_tanuki",
            "claim_summary": "完全オンデマンドCAS読み込み",
            "detailed_argument": "メモリ消費を最小化するための完全オンデマンド読み込みアーキテクチャ。",
        })
        self.assertIn(status, [200, 201])
        self.assertEqual(h_node["node_type"], "hypothesis")
        h_id = h_node["node_id"]
        payload_hash = h_node["cas_payload_hash"]

        # 5. Fetch payload CAS blob
        status, p_data = self._get(f"/api/debate/trees/{tree_id}/payload/{payload_hash}")
        self.assertEqual(status, 200)
        self.assertIn("オンデマンド", p_data["content"])

        # 6. Autonomous Step
        status, step_node = self._post(f"/api/debate/trees/{tree_id}/step", {
            "autonomous": True,
        })
        self.assertIn(status, [200, 201])
        self.assertIsNotNone(step_node["node_id"])

        # 7. Semantic Diff
        status, diff = self._get(f"/api/debate/trees/{tree_id}/diff?node_a={h_id}&node_b={step_node['node_id']}")
        self.assertEqual(status, 200)
        self.assertIn("semantic_distance", diff)

        # 8. Replay
        status, replay = self._post(f"/api/debate/trees/{tree_id}/replay", {
            "mode": "virtual_deterministic",
        })
        self.assertEqual(status, 200)
        self.assertEqual(replay["status"], "success")
        self.assertEqual(replay["hash_mismatch_count"], 0)


if __name__ == "__main__":
    unittest.main()
