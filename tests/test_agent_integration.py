"""
Integration and workflow tests for ChronicleLogger in real-world agent pipelines.
"""

from pathlib import Path
import shutil
import tempfile
import unittest

from tanuki_chronicle import (
    CASStore,
    ChronicleLogger,
    DualStorageBackend,
    EventStatus,
    EventType,
    TraceAnalyzer,
    agent_invoked,
    chronicle_run,
    get_current_logger,
    record_artifact,
    record_decision,
    record_failure,
    stage_transition,
    trace_tool,
)


class TestAgentWorkflowIntegration(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_agent_chronicle_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.sqlite_path = Path(self.temp_dir) / "chronicle.db"
        self.cas_dir = Path(self.temp_dir) / "cas"

        self.storage = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.sqlite_path,
        )
        self.cas = CASStore(base_dir=self.cas_dir)

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_chronicle_run_context_manager_lifecycle(self):
        """Test complete agent run lifecycle wrapped in chronicle_run context."""
        run_id = "agent-run-news-001"

        with chronicle_run(
            title="tanuki-news: 日次ニュース更新",
            run_id=run_id,
            stage_id=1,
            agent_id="agent-tanuki-news",
            agent_name="tanuki-news",
            storage=self.storage,
            cas=self.cas,
        ) as logger:
            self.assertEqual(get_current_logger(), logger)
            self.assertEqual(logger.run_id, run_id)

            # Tool call 1: Fetch RSS
            with trace_tool("fetch_rss", arguments={"url": "https://example.com/rss", "source": "Zenn"}) as span:
                raw_articles = [{"title": "AI Agent Architecture", "url": "https://example.com/1"}]
                span.set_result(summary=f"Fetched {len(raw_articles)} items")

            # Decision: Filter duplicates
            record_decision(
                summary="Filtered duplicate and low-quality items",
                rationale="Candidate matches AI keywords and is within 48h window",
                choices=["AI Agent Architecture", "Old Article"],
                selected="AI Agent Architecture",
            )

            # Tool call 2: LLM Commentary
            with trace_tool("llm_generate_comment", arguments={"model": "gemini-2.5-flash"}) as span:
                comment_text = "ご主人様、AIエージェントの最新動向ですわ！"
                span.set_result(summary=comment_text)

            # Artifact Generation: news.json
            art_node, art_ev = record_artifact(
                name="news.json",
                content='[{"title": "AI Agent Architecture", "comment": "ご主人様！"}]',
                mime_type="application/json",
                ext="json",
            )
            self.assertIsNotNone(art_node)
            self.assertTrue(art_node.artifact_id.startswith("tanuki://artifact/sha256:"))

            # Stage transition to build/deploy
            stage_transition(new_stage_id=2, reason="Articles generated, moving to static site build")

            # Agent handoff
            agent_invoked(
                target_agent_id="agent-builder",
                target_agent_name="SiteBuilder",
                prompt_or_task="Build HTML and deploy RSS feeds",
            )

        # Context exited cleanly - logger should be restored and task completed
        self.assertIsNone(get_current_logger())

        # Verify dual storage consistency: both SQLite and JSONL have the events
        events_sqlite = self.storage.sqlite.get_events(run_id=run_id)
        events_jsonl = self.storage.jsonl.get_events(run_id=run_id)

        self.assertEqual(len(events_sqlite), len(events_jsonl))
        # Expected sequence:
        # 1. TASK_INIT
        # 2. TOOL_CALL_STARTED (fetch_rss)
        # 3. TOOL_CALL_COMPLETED (fetch_rss)
        # 4. REVIEW_EVALUATED (decision)
        # 5. TOOL_CALL_STARTED (llm)
        # 6. TOOL_CALL_COMPLETED (llm)
        # 7. ARTIFACT_CREATED (news.json)
        # 8. STAGE_TRANSITION (to stage 2)
        # 9. AGENT_INVOKED (agent-builder)
        # 10. TASK_COMPLETED
        self.assertEqual(len(events_sqlite), 10)

        # Validate DAG causal links
        for i in range(1, len(events_sqlite)):
            self.assertIn(events_sqlite[i - 1].event_id, events_sqlite[i].parent_event_ids)

        # Verify TraceAnalyzer works with DualStorage output
        analyzer = TraceAnalyzer.from_storage(self.storage, run_id)
        self.assertEqual(analyzer.event_count, 10)
        self.assertEqual(len(analyzer.get_roots()), 1)
        self.assertEqual(len(analyzer.get_leaves()), 1)

        lineage = analyzer.get_lineage_for_artifact(art_node.artifact_id)
        self.assertEqual(len(lineage), 1)
        self.assertEqual(lineage[0].event_type, EventType.ARTIFACT_CREATED)

    def test_trace_tool_decorator_sync(self):
        """Test @trace_tool decorator on functions."""
        run_id = "agent-run-decorator-001"

        with chronicle_run(
            title="Decorator Test",
            run_id=run_id,
            storage=self.storage,
            cas=self.cas,
        ):
            @trace_tool(tool_name="rss_parser")
            def parse_feed(feed_url: str, limit: int = 5):
                return [f"Item {i} from {feed_url}" for i in range(limit)]

            @trace_tool
            def transform_items(items):
                return [item.upper() for item in items]

            res = parse_feed("https://example.com/atom.xml", limit=3)
            self.assertEqual(len(res), 3)

            upper_res = transform_items(res)
            self.assertEqual(upper_res[0], "ITEM 0 FROM HTTPS://EXAMPLE.COM/ATOM.XML")

        trace = self.storage.get_trace(run_id)
        # task_init + (start+comp parse_feed) + (start+comp transform_items) + task_completed = 6
        self.assertEqual(len(trace.events), 6)

        event_types = [ev.event_type for ev in trace.events]
        self.assertEqual(
            event_types,
            [
                EventType.TASK_INIT,
                EventType.TOOL_CALL_STARTED,
                EventType.TOOL_CALL_COMPLETED,
                EventType.TOOL_CALL_STARTED,
                EventType.TOOL_CALL_COMPLETED,
                EventType.TASK_COMPLETED,
            ],
        )

    def test_safe_noop_when_no_active_logger(self):
        """Test that trace_tool and record_artifact work without errors when no logger is active."""
        self.assertIsNone(get_current_logger())

        # Standalone context manager should not raise
        with trace_tool("isolated_tool", arguments={"key": "val"}) as span:
            span.set_result("Done", metadata={"a": 1})

        # Standalone decorator should execute cleanly
        @trace_tool(tool_name="standalone_fn")
        def add(a, b):
            return a + b

        self.assertEqual(add(2, 3), 5)

        # Standalone record_artifact should write to fallback CAS
        art_node, ev = record_artifact("test.txt", "Standalone content")
        self.assertIsNotNone(art_node)
        self.assertIsNone(ev)
        self.assertTrue(art_node.artifact_id.startswith("tanuki://artifact/sha256:"))

    def test_chronicle_run_error_capture(self):
        """Test that unhandled exception in chronicle_run logs FAILURE_CAPTURED."""
        run_id = "agent-run-err-001"

        with self.assertRaises(RuntimeError):
            with chronicle_run(
                title="Failing Task",
                run_id=run_id,
                storage=self.storage,
                cas=self.cas,
            ):
                with trace_tool("step_1"):
                    pass
                raise RuntimeError("Unexpected pipeline crash")

        events = self.storage.get_events(run_id=run_id)
        # task_init + start(step_1) + comp(step_1) + failure_captured = 4
        self.assertEqual(len(events), 4)
        last_event = events[-1]
        self.assertEqual(last_event.event_type, EventType.FAILURE_CAPTURED)
        self.assertEqual(last_event.status, EventStatus.FAILURE)
        self.assertIn("RuntimeError: Unexpected pipeline crash", last_event.metadata["error"])


if __name__ == "__main__":
    unittest.main()
