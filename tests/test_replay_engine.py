"""
Unit tests for ReplayEngine in tanuki_chronicle/replay.py.
"""

from datetime import datetime, timezone
import tempfile
import unittest

from tanuki_chronicle.branch import BranchManager
from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.models import (
    EventType,
    EventStatus,
    ReplayMode,
    ReplayStatus,
    TanukiChronicleEvent,
    WorldTreeContext,
)
from tanuki_chronicle.replay import ReplayEngine
from tanuki_chronicle.storage import SqliteStorageBackend


class TestReplayEngine(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = f"{self.temp_dir.name}/test_chronicle.db"
        self.storage = SqliteStorageBackend(db_path=self.db_path)
        self.cas = CASStore(base_dir=f"{self.temp_dir.name}/cas")
        self.branch_mgr = BranchManager(self.storage, self.cas)
        self.replay_engine = ReplayEngine(self.storage, self.cas, self.branch_mgr)

        # Store test artifact in CAS
        self.art_hash, _ = self.cas.store_text("print('Hello from CAS')", ext="py")

        # Create sequential events for a run
        self.run_id = "run_replay_test"
        self.e1 = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="1",
            agent_id="planner",
            event_type=EventType.TASK_INIT,
        )
        self.e2 = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="2",
            agent_id="developer",
            parent_event_ids=[self.e1.event_id],
            output_artifact_ids=[self.art_hash],
            event_type=EventType.ARTIFACT_CREATED,
        )
        self.e3 = TanukiChronicleEvent(
            run_id=self.run_id,
            stage_id="3",
            agent_id="reviewer",
            parent_event_ids=[self.e2.event_id],
            event_type=EventType.REVIEW_EVALUATED,
        )
        self.storage.append_events([self.e1, self.e2, self.e3])

    def tearDown(self):
        self.storage.close()
        self.temp_dir.cleanup()

    def test_start_session_virtual_deterministic(self):
        session = self.replay_engine.start_session(
            source_run_id=self.run_id,
            mode=ReplayMode.VIRTUAL_DETERMINISTIC,
        )

        self.assertIsNotNone(session.replay_session_id)
        self.assertEqual(session.source_run_id, self.run_id)
        self.assertEqual(session.status, ReplayStatus.INITIALIZED)
        self.assertEqual(session.start_event_id, self.e1.event_id)
        self.assertEqual(session.target_event_id, self.e3.event_id)

    def test_step_through_timeline(self):
        session = self.replay_engine.start_session(
            source_run_id=self.run_id,
            mode=ReplayMode.VIRTUAL_DETERMINISTIC,
        )
        session_id = session.replay_session_id

        # Step 1: initial event e1
        ev1, s1 = self.replay_engine.step(session_id)
        self.assertIsNotNone(ev1)
        self.assertEqual(ev1.event_id, self.e1.event_id)
        self.assertEqual(s1.status, ReplayStatus.PLAYING)

        # Step 2: event e2
        ev2, s2 = self.replay_engine.step(session_id)
        self.assertIsNotNone(ev2)
        self.assertEqual(ev2.event_id, self.e2.event_id)
        self.assertIn(self.art_hash, ev2.output_artifact_ids)
        # Verify CAS artifact resolution
        self.assertTrue(self.cas.exists(self.art_hash))
        content = self.cas.retrieve_text(self.art_hash)
        self.assertEqual(content, "print('Hello from CAS')")

        # Step 3: event e3 (reaches end)
        ev3, s3 = self.replay_engine.step(session_id)
        self.assertIsNotNone(ev3)
        self.assertEqual(ev3.event_id, self.e3.event_id)
        self.assertEqual(s3.status, ReplayStatus.COMPLETED)

    def test_pause_resume_reset(self):
        session = self.replay_engine.start_session(
            source_run_id=self.run_id,
            mode=ReplayMode.VIRTUAL_DETERMINISTIC,
        )
        sid = session.replay_session_id

        # Step once
        self.replay_engine.step(sid)

        # Pause
        s_paused = self.replay_engine.pause(sid)
        self.assertEqual(s_paused.status, ReplayStatus.PAUSED)

        # Resume
        s_resumed = self.replay_engine.resume(sid)
        self.assertEqual(s_resumed.status, ReplayStatus.PLAYING)

        # Reset
        s_reset = self.replay_engine.reset(sid)
        self.assertEqual(s_reset.status, ReplayStatus.INITIALIZED)
        self.assertEqual(s_reset.current_event_id, self.e1.event_id)


if __name__ == "__main__":
    unittest.main()
