"""
Unit tests for ChronicleLogger and ToolTraceContext.
"""

from pathlib import Path
import shutil
import tempfile
import unittest

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.logger import ChronicleLogger, get_current_logger, set_current_logger
from tanuki_chronicle.models import EventStatus, EventType
from tanuki_chronicle.storage import JsonlStorageBackend


class TestChronicleLogger(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_logger_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.storage = JsonlStorageBackend(base_dir=self.runs_dir)
        self.cas = CASStore(base_dir=self.cas_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_logger_lifecycle_workflow(self):
        logger = ChronicleLogger(
            run_id="run-wf-001",
            stage_id=1,
            agent_id="agent-tanuki",
            agent_name="天知たぬき",
            storage=self.storage,
            cas=self.cas,
        )

        # 1. Task Init
        e1 = logger.task_init(title="Implement Chronicle Core", description="Task for Stage 2 PoC")
        self.assertEqual(e1.event_type, EventType.TASK_INIT)
        self.assertEqual(e1.parent_event_ids, [])

        # 2. Tool Trace Context (Successful Execution)
        with logger.trace_tool("search_code", arguments={"query": "Chronicle"}) as tool_ctx:
            tool_ctx.set_result(summary="Found 5 matches", metadata={"matched": 5})

        # 3. Artifact Record (CAS)
        art_node, e3 = logger.record_artifact(
            name="design_doc.md",
            content="# Design Specification\nDetails here...",
            mime_type="text/markdown",
        )
        self.assertTrue(art_node.artifact_id.startswith("tanuki://artifact/sha256:"))
        self.assertTrue(self.cas.exists(art_node.content_hash))
        self.assertEqual(e3.output_artifact_ids, [art_node.artifact_id])

        # 4. Stage Transition
        e4 = logger.stage_transition(new_stage_id=2, reason="Stage 1 complete")
        self.assertEqual(logger.stage_id, 2)
        self.assertEqual(e4.event_type, EventType.STAGE_TRANSITION)

        # 5. Agent Invocation
        logger.set_agent("agent-homura", "和賀江ほむら")
        e5 = logger.agent_invoked(
            target_agent_id="agent-mizore",
            target_agent_name="稲村ヶ崎みぞれ",
            prompt_or_task="Please implement the logger PoC",
        )
        self.assertEqual(e5.event_type, EventType.AGENT_INVOKED)

        # 6. Task Completed
        e6 = logger.task_completed(summary="All stages completed successfully")
        self.assertEqual(e6.event_type, EventType.TASK_COMPLETED)

        # Check total events recorded
        trace = self.storage.get_trace("run-wf-001")
        # task_init(1) + tool_start(2) + tool_complete(3) + artifact(4) + transition(5) + agent_invoked(6) + completed(7)
        self.assertEqual(len(trace.events), 7)

        # Verify causal parent chaining
        for idx in range(1, len(trace.events)):
            self.assertIn(trace.events[idx - 1].event_id, trace.events[idx].parent_event_ids)

    def test_tool_trace_error_capture(self):
        logger = ChronicleLogger(
            run_id="run-err-001",
            stage_id=1,
            agent_id="agent-mizore",
            storage=self.storage,
            cas=self.cas,
        )

        with self.assertRaises(ValueError):
            with logger.trace_tool("faulty_tool", arguments={"input": "bad"}) as tool_ctx:
                raise ValueError("Simulated tool crash")

        events = self.storage.get_events(run_id="run-err-001")
        self.assertEqual(len(events), 2)
        start_ev, comp_ev = events[0], events[1]

        self.assertEqual(start_ev.event_type, EventType.TOOL_CALL_STARTED)
        self.assertEqual(comp_ev.event_type, EventType.TOOL_CALL_COMPLETED)
        self.assertEqual(comp_ev.status, EventStatus.FAILURE)
        self.assertIsNotNone(comp_ev.tool_call)
        self.assertIn("ValueError: Simulated tool crash", comp_ev.tool_call.error)
        self.assertGreaterEqual(comp_ev.tool_call.duration_ms, 0)

    def test_hypothesis_branching_and_falsification(self):
        logger = ChronicleLogger(
            run_id="run-world-tree",
            stage_id=1,
            agent_id="agent-homura",
            storage=self.storage,
            cas=self.cas,
        )

        # Record hypothesis branch
        e1 = logger.record_hypothesis_branch(
            branch_id="hyp-branch-01",
            hypothesis_id="hyp-memory-cas-vs-disk",
        )
        self.assertEqual(e1.event_type, EventType.HYPOTHESIS_BRANCHED)
        self.assertEqual(e1.world_tree.branch_id, "hyp-branch-01")

        # Record failure with falsification note
        e2 = logger.record_failure(
            error="Memory limit exceeded at 100k events",
            falsification_note="In-memory CAS is unsuitable for long running workflows.",
        )
        self.assertEqual(e2.event_type, EventType.FAILURE_CAPTURED)
        self.assertEqual(e2.status, EventStatus.FAILURE)
        self.assertEqual(
            e2.world_tree.falsification_note,
            "In-memory CAS is unsuitable for long running workflows.",
        )

        # Record branch merge
        e3 = logger.record_branch_merge(
            branch_id="main-branch",
            merged_parent_event_ids=[e1.event_id, e2.event_id],
            summary="Decided on streaming disk JSONL with CAS sharding.",
        )
        self.assertEqual(e3.event_type, EventType.BRANCH_MERGED)
        self.assertEqual(e3.parent_event_ids, [e1.event_id, e2.event_id])

    def test_context_var_logger(self):
        self.assertIsNone(get_current_logger())
        logger = ChronicleLogger(run_id="run-ctx", storage=self.storage)
        set_current_logger(logger)
        self.assertEqual(get_current_logger(), logger)
        set_current_logger(None)
        self.assertIsNone(get_current_logger())


if __name__ == "__main__":
    unittest.main()
