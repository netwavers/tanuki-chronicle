"""
Unit tests for TANUKI Chronicle Pydantic Models.
"""

import json
from pathlib import Path
import unittest
import uuid

from tanuki_chronicle.models import (
    EventStatus,
    EventType,
    TanukiChronicleEvent,
    ToolCallPayload,
    WorldTreeContext,
    ArtifactNode,
    ExecutionTrace,
)


class TestTanukiChronicleModels(unittest.TestCase):

    def test_event_defaults_and_validation(self):
        ev = TanukiChronicleEvent(
            run_id="run-101",
            stage_id=1,
            agent_id="agent-tanuki-01",
            event_type=EventType.TASK_INIT,
        )
        self.assertTrue(ev.event_id)
        self.assertEqual(ev.run_id, "run-101")
        self.assertEqual(ev.stage_id, 1)
        self.assertEqual(ev.agent_id, "agent-tanuki-01")
        self.assertEqual(ev.status, EventStatus.IN_PROGRESS)
        self.assertTrue(ev.timestamp)
        self.assertEqual(ev.parent_event_ids, [])
        self.assertIsNone(ev.parent_event_id)

    def test_compat_field_sync_parents(self):
        # Setting parent_event_id should populate parent_event_ids
        ev1 = TanukiChronicleEvent(
            run_id="run-101",
            stage_id=1,
            agent_id="agent-01",
            event_type=EventType.STAGE_TRANSITION,
            parent_event_id="parent-001",
        )
        self.assertEqual(ev1.parent_event_ids, ["parent-001"])
        self.assertEqual(ev1.parent_event_id, "parent-001")

        # Setting parent_event_ids should populate parent_event_id with the first element
        ev2 = TanukiChronicleEvent(
            run_id="run-101",
            stage_id=1,
            agent_id="agent-01",
            event_type=EventType.BRANCH_MERGED,
            parent_event_ids=["p-1", "p-2"],
        )
        self.assertEqual(ev2.parent_event_ids, ["p-1", "p-2"])
        self.assertEqual(ev2.parent_event_id, "p-1")

    def test_compat_field_sync_artifacts(self):
        # Test input_artifact_id <-> input_artifact_ids
        ev = TanukiChronicleEvent(
            run_id="run-101",
            stage_id=2,
            agent_id="agent-01",
            event_type=EventType.ARTIFACT_CONSUMED,
            input_artifact_id="art-in-1",
            output_artifact_ids=["art-out-1", "art-out-2"],
        )
        self.assertEqual(ev.input_artifact_ids, ["art-in-1"])
        self.assertEqual(ev.input_artifact_id, "art-in-1")
        self.assertEqual(ev.output_artifact_ids, ["art-out-1", "art-out-2"])
        self.assertEqual(ev.output_artifact_id, "art-out-1")

    def test_json_line_serialization(self):
        ev = TanukiChronicleEvent(
            run_id="run-200",
            stage_id="research",
            agent_id="agent-homura",
            agent_name="和賀江ほむら",
            event_type=EventType.TOOL_CALL_COMPLETED,
            status=EventStatus.SUCCESS,
            tool_call=ToolCallPayload(
                tool_name="web.search",
                arguments={"query": "Merkle DAG"},
                result_summary="Found 10 papers",
                duration_ms=42.5,
            ),
            world_tree=WorldTreeContext(
                branch_id="branch-alpha",
                hypothesis_id="hyp-001",
            ),
            metadata={"priority": "high", "tokens": 120},
        )
        json_line = ev.to_json_line()
        self.assertNotIn("\n", json_line)

        # Deserialize back
        restored = TanukiChronicleEvent.from_json_line(json_line)
        self.assertEqual(restored.event_id, ev.event_id)
        self.assertEqual(restored.run_id, "run-200")
        self.assertEqual(restored.agent_name, "和賀江ほむら")
        self.assertIsNotNone(restored.tool_call)
        self.assertEqual(restored.tool_call.tool_name, "web.search")
        self.assertEqual(restored.tool_call.duration_ms, 42.5)
        self.assertEqual(restored.world_tree.branch_id, "branch-alpha")
        self.assertEqual(restored.metadata["tokens"], 120)

    def test_artifact_node_model(self):
        node = ArtifactNode(
            artifact_id="tanuki://artifact/sha256:abc123",
            content_hash="sha256:abc123",
            uri=".chronicle/artifacts/ab/c123.md",
            name="Architecture.md",
            size_bytes=1024,
            created_by_event_id="ev-001",
            derived_from_artifact_ids=["tanuki://artifact/sha256:parent1"],
        )
        self.assertEqual(node.name, "Architecture.md")
        self.assertEqual(node.mime_type, "text/markdown")
        self.assertEqual(node.derived_from_artifact_ids, ["tanuki://artifact/sha256:parent1"])

    def test_execution_trace_helpers(self):
        ev1 = TanukiChronicleEvent(
            event_id="e1", run_id="r1", stage_id=1, agent_id="a1",
            event_type=EventType.TASK_INIT,
        )
        ev2 = TanukiChronicleEvent(
            event_id="e2", run_id="r1", stage_id=1, agent_id="a1",
            event_type=EventType.ARTIFACT_CREATED,
            parent_event_ids=["e1"],
            output_artifact_ids=["art1"],
        )
        ev3 = TanukiChronicleEvent(
            event_id="e3", run_id="r1", stage_id=2, agent_id="a2",
            event_type=EventType.ARTIFACT_CREATED,
            parent_event_ids=["e2"],
            input_artifact_ids=["art1"],
            output_artifact_ids=["art2"],
        )

        trace = ExecutionTrace(run_id="r1", events=[ev1, ev2, ev3])
        dag = trace.get_dag()
        self.assertEqual(dag, {"e1": [], "e2": ["e1"], "e3": ["e2"]})

        lineage = trace.get_artifact_lineage()
        self.assertEqual(lineage["art1"], [])
        self.assertEqual(lineage["art2"], ["art1"])

        self.assertEqual(len(trace.get_events_by_stage(1)), 2)
        self.assertEqual(len(trace.get_events_by_stage(2)), 1)
        self.assertEqual(len(trace.get_events_by_agent("a2")), 1)


if __name__ == "__main__":
    unittest.main()
