"""
Tests for TANUKI Chronicle Architecture v0.2 Enhancements:
- Event CID Canonicalization & Cryptographic Integrity Verification
- Causal Edge Records & observed_parent_hashes
- Artifact Superseded Immutability
- OpenTelemetry-compatible Span Hierarchies
- Tool Call Idempotency & Skipped Status
- Multi-Agent Sharded JSONL Storage
- World Tree Commit ID (Merkle Root Closure)
"""

import tempfile
import pytest
from pathlib import Path

from tanuki_chronicle.models import (
    TanukiChronicleEvent,
    EventType,
    EventStatus,
    ToolCallPayload,
    ExecutionTrace,
)
from tanuki_chronicle.logger import ChronicleLogger
from tanuki_chronicle.storage import JsonlStorageBackend
from tanuki_chronicle.trace import TraceAnalyzer
from tanuki_chronicle.cas import CASStore


def test_event_cid_generation_and_verification():
    ev = TanukiChronicleEvent(
        event_id="ev_test_123",
        run_id="run_test",
        stage_id=1,
        agent_id="agent_homura",
        event_type=EventType.TASK_INIT,
        timestamp="2026-08-25T10:00:00Z",
    )
    assert ev.event_cid is not None
    assert ev.event_cid.startswith("sha256:")
    assert ev.verify_cid() is True

    # Tampering test
    tampered = ev.model_copy()
    tampered.agent_id = "agent_impostor"
    assert tampered.verify_cid() is False


def test_causal_observed_parent_hashes_and_integrity():
    ev1 = TanukiChronicleEvent(
        event_id="ev_1",
        run_id="run_dag",
        stage_id=1,
        agent_id="agent_1",
        event_type=EventType.TASK_INIT,
        timestamp="2026-08-25T10:00:00Z",
    )
    ev2 = TanukiChronicleEvent(
        event_id="ev_2",
        run_id="run_dag",
        stage_id=1,
        agent_id="agent_2",
        event_type=EventType.TOOL_CALL_STARTED,
        timestamp="2026-08-25T10:01:00Z",
        parent_event_ids=[ev1.event_id],
        observed_parent_hashes={ev1.event_id: ev1.event_cid},
    )

    trace = ExecutionTrace(run_id="run_dag", events=[ev1, ev2])
    integrity = trace.verify_integrity()
    assert integrity["valid"] is True
    assert len(integrity["corrupted_events"]) == 0
    assert len(integrity["mismatched_edges"]) == 0

    # Test edge hash mismatch
    ev2_bad = ev2.model_copy(update={"observed_parent_hashes": {ev1.event_id: "sha256:badhash0000000000000000000000000000000000000000000000000000000000"}})
    trace_bad = ExecutionTrace(run_id="run_dag", events=[ev1, ev2_bad])
    integrity_bad = trace_bad.verify_integrity()
    assert integrity_bad["valid"] is False
    assert len(integrity_bad["mismatched_edges"]) == 1


def test_artifact_superseded_and_lineage():
    with tempfile.TemporaryDirectory() as tmpdir:
        cas = CASStore(base_dir=Path(tmpdir) / "artifacts")
        storage = JsonlStorageBackend(base_dir=Path(tmpdir) / "runs")
        logger = ChronicleLogger(run_id="run_lineage", storage=storage, cas=cas)

        node_v1, ev_v1 = logger.record_artifact(
            name="spec.md",
            content="# Spec v1\nInitial draft",
        )
        assert ev_v1.event_type == EventType.ARTIFACT_CREATED

        node_v2, ev_v2 = logger.supersede_artifact(
            old_artifact_id=node_v1.artifact_id,
            new_name="spec.md",
            new_content="# Spec v2\nRefined with review",
        )
        assert ev_v2.event_type == EventType.ARTIFACT_SUPERSEDED
        assert ev_v2.superseded_artifact_id == node_v1.artifact_id
        assert node_v1.artifact_id in ev_v2.input_artifact_ids
        assert node_v2.artifact_id in ev_v2.output_artifact_ids

        analyzer = TraceAnalyzer.from_storage(storage, "run_lineage")
        lineage = analyzer.get_lineage_for_artifact(node_v2.artifact_id)
        assert len(lineage) == 2
        assert lineage[0].event_id == ev_v1.event_id
        assert lineage[1].event_id == ev_v2.event_id


def test_span_hierarchy_and_tool_idempotency():
    with tempfile.TemporaryDirectory() as tmpdir:
        storage = JsonlStorageBackend(base_dir=Path(tmpdir) / "runs")
        logger = ChronicleLogger(run_id="run_span", storage=storage)

        with logger.span("Pipeline Span") as root_span:
            assert logger.current_span_id == root_span.span_id

            with logger.span("Research Phase", parent_span_id=root_span.span_id) as child_span:
                assert child_span.parent_span_id == root_span.span_id

                # Tool invocation with idempotency key
                inv_id = "inv_dedup_001"
                with logger.trace_tool("search_web", arguments={"q": "TANUKI"}, invocation_id=inv_id) as ctx:
                    ctx.set_result(summary="Found 3 results")

                # Second tool invocation with duplicate key (simulating retry / skip)
                with logger.trace_tool("search_web", arguments={"q": "TANUKI"}, invocation_id=inv_id) as ctx2:
                    ctx2.skip(reason="Cached result reused")

        trace = storage.get_trace("run_span")
        events = trace.events
        assert len(events) >= 6
        
        # Check tool execution statuses
        tool_completions = [e for e in events if e.event_type == EventType.TOOL_CALL_COMPLETED]
        assert len(tool_completions) == 2
        assert tool_completions[0].status == EventStatus.SUCCESS
        assert tool_completions[1].status == EventStatus.SKIPPED


def test_multi_agent_sharded_storage():
    with tempfile.TemporaryDirectory() as tmpdir:
        storage = JsonlStorageBackend(base_dir=Path(tmpdir) / "runs", default_sharded=True)

        logger_a = ChronicleLogger(run_id="run_parallel", agent_id="agent_a", agent_name="Homura", storage=storage)
        logger_b = ChronicleLogger(run_id="run_parallel", agent_id="agent_b", agent_name="Mizore", storage=storage)

        # Agent A writes
        ev_a1 = logger_a.record_event(EventType.TASK_INIT, status=EventStatus.SUCCESS)
        ev_a2 = logger_a.record_event(EventType.TOOL_CALL_STARTED, status=EventStatus.IN_PROGRESS)

        # Agent B writes concurrently
        ev_b1 = logger_b.record_event(EventType.TASK_INIT, status=EventStatus.SUCCESS)

        # Verify shards exist on disk
        run_shards = Path(tmpdir) / "runs" / "run_parallel" / "shards"
        assert (run_shards / "agent_a.jsonl").exists()
        assert (run_shards / "agent_b.jsonl").exists()

        # Reading trace aggregates across all shards
        trace = storage.get_trace("run_parallel")
        assert len(trace.events) == 3
        event_ids = {e.event_id for e in trace.events}
        assert ev_a1.event_id in event_ids
        assert ev_a2.event_id in event_ids
        assert ev_b1.event_id in event_ids


def test_world_tree_commit_id_merkle_closure():
    with tempfile.TemporaryDirectory() as tmpdir:
        cas = CASStore(base_dir=Path(tmpdir) / "artifacts")
        storage = JsonlStorageBackend(base_dir=Path(tmpdir) / "runs")
        logger = ChronicleLogger(run_id="run_merkle", storage=storage, cas=cas)

        logger.task_init(title="World Tree Initialization")
        node1, _ = logger.record_artifact("node1.txt", "Content 1")
        node2, _ = logger.record_artifact("node2.txt", "Content 2")
        logger.task_completed(summary="Run finished")

        analyzer = TraceAnalyzer.from_storage(storage, "run_merkle")
        commit_id = analyzer.get_world_tree_commit_id()
        assert commit_id.startswith("sha256:")
        
        # Computing commit_id twice produces identical deterministic result
        commit_id_2 = analyzer.get_world_tree_commit_id()
        assert commit_id == commit_id_2
