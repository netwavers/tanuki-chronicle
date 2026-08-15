"""
Performance benchmark test for TANUKI Chronicle REST API.
Validates that 10,000 events graph tree data can be retrieved in <100ms.
"""

import json
from pathlib import Path
import shutil
import tempfile
import time
import unittest
import urllib.request

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.models import EventType, EventStatus, TanukiChronicleEvent
from tanuki_chronicle.server import ChronicleServer
from tanuki_chronicle.storage import SqliteStorageBackend


class TestAPIBenchmark(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_api_bench_")
        self.db_path = Path(self.temp_dir) / "bench.db"
        self.cas_dir = Path(self.temp_dir) / "artifacts"

        self.cas = CASStore(base_dir=self.cas_dir)
        self.storage = SqliteStorageBackend(db_path=self.db_path)

        self.run_id = "bench-api-10k"
        self.event_count = 10000

        # Generate 10,000 events with causal DAG linkages and artifacts
        events = []
        for i in range(self.event_count):
            stage = (i // 2000) + 1
            if i == 0:
                ev_type = EventType.TASK_INIT
                parents = []
                out_arts = []
                in_arts = []
            elif i % 500 == 0:
                ev_type = EventType.ARTIFACT_CREATED
                parents = [f"ev-bench-{i-1}"]
                out_arts = [f"tanuki://artifact/sha256:art-{i}"]
                in_arts = [f"tanuki://artifact/sha256:art-{i-500}"] if i > 500 else []
            else:
                ev_type = EventType.TOOL_CALL_COMPLETED
                parents = [f"ev-bench-{i-1}"]
                out_arts = []
                in_arts = []

            events.append(
                TanukiChronicleEvent(
                    event_id=f"ev-bench-{i}",
                    run_id=self.run_id,
                    stage_id=stage,
                    agent_id=f"agent-{i % 4}",
                    agent_name=f"Agent-{i % 4}",
                    event_type=ev_type,
                    status=EventStatus.SUCCESS,
                    parent_event_ids=parents,
                    input_artifact_ids=in_arts,
                    output_artifact_ids=out_arts,
                    metadata={"index": i, "title": "10k Events Benchmark" if i == 0 else None},
                )
            )

        self.storage.append_events(events)

        # Start server
        self.server = ChronicleServer(
            host="127.0.0.1",
            port=0,
            storage=self.storage,
            cas=self.cas,
        )
        self.server.start(block=False)
        time.sleep(0.05)
        self.base_url = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self):
        self.server.stop()
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_10k_events_tree_api_latency_under_100ms(self):
        import gzip
        url = f"{self.base_url}/api/runs/{self.run_id}/tree"
        headers = {"Accept-Encoding": "gzip"}
        
        # Warmup query
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req) as resp:
            content = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                content = gzip.decompress(content)
            data = json.loads(content.decode("utf-8"))
        self.assertEqual(data["event_count"], self.event_count)

        # Benchmark 5 consecutive HTTP requests
        latencies = []
        for _ in range(5):
            t0 = time.perf_counter()
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req) as resp:
                raw_body = resp.read()
            latency_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(latency_ms)

        if resp.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(raw_body)
        else:
            body = raw_body
        data = json.loads(body.decode("utf-8"))

        avg_latency = sum(latencies) / len(latencies)
        min_latency = min(latencies)

        print(f"\n[API Benchmark: 10,000 Events GET /api/runs/{self.run_id}/tree]")
        print(f"  - Total nodes:    {len(data['nodes']):,}")
        print(f"  - Total edges:    {len(data['edges']):,}")
        print(f"  - Transfer size:  {len(raw_body) / 1024:.1f} KB (Compressed Gzip)")
        print(f"  - Payload size:   {len(body) / 1024:.1f} KB (Raw JSON)")
        print(f"  - Latencies (5x): {', '.join(f'{lat:.2f}ms' for lat in latencies)}")
        print(f"  - Average HTTP:   {avg_latency:.2f}ms")
        print(f"  - Min HTTP:       {min_latency:.2f}ms")

        # Verify acceptance criteria: Response under 100ms
        self.assertLess(avg_latency, 100.0, f"Average latency {avg_latency:.2f}ms exceeds 100ms threshold")




if __name__ == "__main__":
    unittest.main()
