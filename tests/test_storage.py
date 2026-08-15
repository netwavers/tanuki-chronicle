"""
Unit tests for TANUKI Chronicle Storage Backends (JSONL, SQLite, Dual).
"""

from pathlib import Path
import shutil
import tempfile
import threading
import unittest

from tanuki_chronicle.models import TanukiChronicleEvent, EventType, EventStatus
from tanuki_chronicle.storage import (
    JsonlStorageBackend,
    SqliteStorageBackend,
    DualStorageBackend,
    get_storage,
)


class TestStorageBackends(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_storage_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.db_path = Path(self.temp_dir) / "test.db"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_sample_events(self, run_id: str = "run-test-01") -> list[TanukiChronicleEvent]:
        e1 = TanukiChronicleEvent(
            event_id="ev-1",
            run_id=run_id,
            stage_id=1,
            agent_id="agent-01",
            agent_name="天知たぬき",
            event_type=EventType.TASK_INIT,
            status=EventStatus.SUCCESS,
        )
        e2 = TanukiChronicleEvent(
            event_id="ev-2",
            run_id=run_id,
            stage_id=1,
            agent_id="agent-01",
            agent_name="天知たぬき",
            event_type=EventType.STAGE_TRANSITION,
            status=EventStatus.SUCCESS,
            parent_event_ids=["ev-1"],
        )
        e3 = TanukiChronicleEvent(
            event_id="ev-3",
            run_id=run_id,
            stage_id=2,
            agent_id="agent-02",
            agent_name="和賀江ほむら",
            event_type=EventType.ARTIFACT_CREATED,
            status=EventStatus.SUCCESS,
            parent_event_ids=["ev-2"],
            output_artifact_ids=["art-100"],
        )
        return [e1, e2, e3]

    def test_jsonl_storage_backend(self):
        backend = JsonlStorageBackend(base_dir=self.runs_dir)
        events = self._create_sample_events("run-jsonl-01")

        # Test append
        backend.append_event(events[0])
        backend.append_events(events[1:])

        # Verify file exists
        events_file = self.runs_dir / "run-jsonl-01" / "events.jsonl"
        self.assertTrue(events_file.exists())

        # Test get_event
        found_ev = backend.get_event("ev-2")
        self.assertIsNotNone(found_ev)
        self.assertEqual(found_ev.event_id, "ev-2")
        self.assertEqual(found_ev.parent_event_ids, ["ev-1"])

        # Test filtering
        stage1_events = backend.get_events(run_id="run-jsonl-01", stage_id=1)
        self.assertEqual(len(stage1_events), 2)

        stage2_events = backend.get_events(run_id="run-jsonl-01", stage_id=2)
        self.assertEqual(len(stage2_events), 1)

        # Test trace
        trace = backend.get_trace("run-jsonl-01")
        self.assertEqual(len(trace.events), 3)
        self.assertEqual(trace.root_event_id, "ev-1")

        # Test list_runs
        runs = backend.list_runs()
        self.assertEqual(runs, ["run-jsonl-01"])

    def test_sqlite_storage_backend(self):
        backend = SqliteStorageBackend(db_path=self.db_path)
        events = self._create_sample_events("run-sqlite-01")

        backend.append_events(events)

        # Test get_event
        found_ev = backend.get_event("ev-3")
        self.assertIsNotNone(found_ev)
        self.assertEqual(found_ev.agent_name, "和賀江ほむら")
        self.assertEqual(found_ev.output_artifact_ids, ["art-100"])

        # Test filtering by agent
        homura_events = backend.get_events(agent_id="agent-02")
        self.assertEqual(len(homura_events), 1)
        self.assertEqual(homura_events[0].event_id, "ev-3")

        # Test trace
        trace = backend.get_trace("run-sqlite-01")
        self.assertEqual(len(trace.events), 3)
        self.assertEqual(trace.root_event_id, "ev-1")

        # Test list runs
        self.assertEqual(backend.list_runs(), ["run-sqlite-01"])
        backend.close()

    def test_dual_storage_backend(self):
        backend = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.db_path,
        )
        events = self._create_sample_events("run-dual-01")
        backend.append_events(events)

        # Verify JSONL exists
        self.assertTrue((self.runs_dir / "run-dual-01" / "events.jsonl").exists())

        # Verify fast retrieval through SQLite
        ev = backend.get_event("ev-1")
        self.assertIsNotNone(ev)
        self.assertEqual(ev.event_id, "ev-1")

        runs = backend.list_runs()
        self.assertEqual(runs, ["run-dual-01"])
        backend.close()

    def test_concurrent_writes_jsonl(self):
        backend = JsonlStorageBackend(base_dir=self.runs_dir)
        run_id = "run-concurrent"

        def _worker(thread_idx: int):
            for i in range(50):
                ev = TanukiChronicleEvent(
                    event_id=f"t{thread_idx}-ev-{i}",
                    run_id=run_id,
                    stage_id=1,
                    agent_id=f"agent-{thread_idx}",
                    event_type=EventType.TOOL_CALL_COMPLETED,
                    metadata={"thread": thread_idx, "idx": i},
                )
                backend.append_event(ev)

        threads = [threading.Thread(target=_worker, args=(t,)) for t in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        events = backend.get_events(run_id=run_id)
        self.assertEqual(len(events), 250)


if __name__ == "__main__":
    unittest.main()
