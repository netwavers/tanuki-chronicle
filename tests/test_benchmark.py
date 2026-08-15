"""
Benchmark and stress tests for TANUKI Chronicle.
"""

from pathlib import Path
import shutil
import tempfile
import time
import unittest

from tanuki_chronicle.models import TanukiChronicleEvent, EventType, EventStatus
from tanuki_chronicle.storage import JsonlStorageBackend, SqliteStorageBackend


class TestChronicleBenchmark(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_bench_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.db_path = Path(self.temp_dir) / "bench.db"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_jsonl_high_throughput_streaming(self):
        backend = JsonlStorageBackend(base_dir=self.runs_dir)
        run_id = "bench-run-10k"
        count = 10000

        events = [
            TanukiChronicleEvent(
                event_id=f"ev-bench-{i}",
                run_id=run_id,
                stage_id=1,
                agent_id="agent-bench",
                event_type=EventType.TOOL_CALL_COMPLETED,
                status=EventStatus.SUCCESS,
                metadata={"iteration": i},
            )
            for i in range(count)
        ]

        # Benchmark Batch Append
        t0 = time.perf_counter()
        backend.append_events(events)
        t_append = time.perf_counter() - t0
        events_per_sec_append = count / t_append

        # Benchmark Full Stream Read
        t0 = time.perf_counter()
        loaded = backend.get_events(run_id=run_id)
        t_read = time.perf_counter() - t0
        events_per_sec_read = count / t_read

        self.assertEqual(len(loaded), count)
        print(f"\n[Benchmark JSONL 10,000 Events]")
        print(f"  - Append Time: {t_append:.4f}s ({events_per_sec_append:,.0f} events/sec)")
        print(f"  - Read Time:   {t_read:.4f}s ({events_per_sec_read:,.0f} events/sec)")

        # Verify target throughput exceeds minimum threshold (e.g. > 10,000 events/sec)
        self.assertGreater(events_per_sec_append, 10000)
        self.assertGreater(events_per_sec_read, 10000)

    def test_sqlite_batch_throughput(self):
        backend = SqliteStorageBackend(db_path=self.db_path)
        run_id = "bench-sqlite-5k"
        count = 5000

        events = [
            TanukiChronicleEvent(
                event_id=f"ev-sql-{i}",
                run_id=run_id,
                stage_id=1,
                agent_id="agent-bench",
                event_type=EventType.TOOL_CALL_COMPLETED,
                status=EventStatus.SUCCESS,
                metadata={"iteration": i},
            )
            for i in range(count)
        ]

        # Benchmark SQLite Transactional Batch Insert
        t0 = time.perf_counter()
        backend.append_events(events)
        t_insert = time.perf_counter() - t0
        events_per_sec_insert = count / t_insert

        # Benchmark Query
        t0 = time.perf_counter()
        loaded = backend.get_events(run_id=run_id)
        t_query = time.perf_counter() - t0
        events_per_sec_query = count / t_query

        self.assertEqual(len(loaded), count)
        print(f"\n[Benchmark SQLite 5,000 Events]")
        print(f"  - Insert Time: {t_insert:.4f}s ({events_per_sec_insert:,.0f} events/sec)")
        print(f"  - Query Time:  {t_query:.4f}s ({events_per_sec_query:,.0f} events/sec)")

        backend.close()


if __name__ == "__main__":
    unittest.main()
