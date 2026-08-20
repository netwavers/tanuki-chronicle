"""
Unit Tests for TANUKI Chronicle Graph Visualization Protocol (v0.1)
"""

import json
from pathlib import Path
import unittest
import uuid

from tanuki_chronicle.models import (
    TanukiChronicleEvent,
    ExecutionTrace,
    ArtifactNode,
    EventType,
    EventStatus,
    ToolCallPayload,
    WorldTreeContext
)
from tanuki_chronicle.graph_protocol import WorldTreeGraphBuilder
from tanuki_chronicle.schemas.graph_models import (
    WorldTreeGraphResponse,
    TimelineResponse,
    ArtifactLineageGraphResponse,
    NodeType,
    EdgeType
)


class TestGraphProtocol(unittest.TestCase):
    def setUp(self):
        self.run_id = "test-run-123"
        self.agent_id = "agent-wakae"
        self.agent_name = "和賀江ほむら"

        # Create a sample multi-stage DAG with events & artifacts
        self.ev1 = TanukiChronicleEvent(
            event_id="ev-1",
            run_id=self.run_id,
            stage_id=1,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            event_type=EventType.TASK_INIT,
            timestamp="2026-08-15T10:00:00Z",
            status=EventStatus.SUCCESS
        )

        self.ev2 = TanukiChronicleEvent(
            event_id="ev-2",
            run_id=self.run_id,
            stage_id=1,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            parent_event_ids=["ev-1"],
            event_type=EventType.TOOL_CALL_COMPLETED,
            timestamp="2026-08-15T10:01:00Z",
            status=EventStatus.SUCCESS,
            tool_call=ToolCallPayload(
                tool_name="web_search",
                duration_ms=150.0,
                result_summary="Found 10 relevant documents"
            )
        )

        self.ev3 = TanukiChronicleEvent(
            event_id="ev-3",
            run_id=self.run_id,
            stage_id=2,
            agent_id="agent-dev",
            agent_name="開発エージェント",
            parent_event_ids=["ev-2"],
            event_type=EventType.ARTIFACT_CREATED,
            timestamp="2026-08-15T10:02:00Z",
            status=EventStatus.SUCCESS,
            output_artifact_ids=["art-spec-1"]
        )

        self.ev4 = TanukiChronicleEvent(
            event_id="ev-4",
            run_id=self.run_id,
            stage_id=2,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            parent_event_ids=["ev-3"],
            event_type=EventType.HYPOTHESIS_BRANCHED,
            timestamp="2026-08-15T10:03:00Z",
            status=EventStatus.SUCCESS,
            world_tree=WorldTreeContext(
                branch_id="branch-dagre-opt",
                hypothesis_id="hypo-101",
                commit_id="c001"
            )
        )

        self.ev5 = TanukiChronicleEvent(
            event_id="ev-5",
            run_id=self.run_id,
            stage_id=3,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            parent_event_ids=["ev-4"],
            event_type=EventType.REVIEW_EVALUATED,
            timestamp="2026-08-15T10:04:00Z",
            status=EventStatus.SUCCESS
        )

        self.ev6 = TanukiChronicleEvent(
            event_id="ev-6",
            run_id=self.run_id,
            stage_id=3,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            parent_event_ids=["ev-5"],
            event_type=EventType.TASK_COMPLETED,
            timestamp="2026-08-15T10:05:00Z",
            status=EventStatus.SUCCESS
        )

        self.trace = ExecutionTrace(
            run_id=self.run_id,
            root_event_id="ev-1",
            events=[self.ev1, self.ev2, self.ev3, self.ev4, self.ev5, self.ev6]
        )

        self.art1 = ArtifactNode(
            artifact_id="art-spec-1",
            content_hash="sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            uri=".chronicle/artifacts/e3/b0c442.md",
            name="WorldTree_Spec.md",
            size_bytes=14580,
            created_by_event_id="ev-3",
            derived_from_artifact_ids=[]
        )

        self.art2 = ArtifactNode(
            artifact_id="art-code-2",
            content_hash="sha256:7f83b1657ff1fc53b92dc18148a1d65dfc2d4b1fa3d677284addd200126d9069",
            uri=".chronicle/artifacts/7f/83b165.py",
            name="graph_protocol.py",
            size_bytes=8400,
            created_by_event_id="ev-5",
            derived_from_artifact_ids=["art-spec-1"]
        )

        self.artifacts = [self.art1, self.art2]

    def test_build_graph_response(self):
        builder = WorldTreeGraphBuilder(self.trace, self.artifacts)
        graph = builder.build_graph_response(include_artifacts=True)

        self.assertIsInstance(graph, WorldTreeGraphResponse)
        self.assertEqual(graph.run_id, self.run_id)
        self.assertEqual(graph.schema_version, "v0.1")
        self.assertEqual(len(graph.root_node_ids), 1)
        self.assertEqual(graph.root_node_ids[0], "ev-1")

        # 6 events + 2 artifacts = 8 nodes
        self.assertEqual(len(graph.nodes), 8)

        # Check node types
        node_map = {n.id: n for n in graph.nodes}
        self.assertEqual(node_map["ev-1"].type, NodeType.EVENT)
        self.assertEqual(node_map["ev-4"].type, NodeType.HYPOTHESIS_BRANCH)
        self.assertEqual(node_map["ev-5"].type, NodeType.DECISION)
        self.assertEqual(node_map["artifact:art-spec-1"].type, NodeType.ARTIFACT)

        # Check topological layering (layer should increase along causal path)
        self.assertLess(node_map["ev-1"].layer, node_map["ev-2"].layer)
        self.assertLess(node_map["ev-2"].layer, node_map["ev-3"].layer)
        self.assertLess(node_map["ev-3"].layer, node_map["ev-4"].layer)

        # Check clusters (Stage 1, Stage 2, Stage 3)
        self.assertTrue(any(c.id == "stage:1" for c in graph.clusters))
        self.assertTrue(any(c.id == "stage:2" for c in graph.clusters))
        self.assertTrue(any(c.id == "stage:3" for c in graph.clusters))

        # Check stats
        self.assertEqual(graph.stats.total_events, 6)
        self.assertEqual(graph.stats.total_artifacts, 2)
        self.assertEqual(graph.stats.status_distribution["success"], 6)

        # Check JSON serialization
        json_str = graph.model_dump_json()
        self.assertIn('"schema_version":"v0.1"', json_str)
        deserialized = WorldTreeGraphResponse.model_validate_json(json_str)
        self.assertEqual(len(deserialized.nodes), len(graph.nodes))

    def test_cycle_resilience(self):
        # Create intentional cycle evA -> evB -> evA
        evA = TanukiChronicleEvent(
            event_id="ev-A",
            run_id="cycle-run",
            stage_id=1,
            agent_id="agent-1",
            parent_event_ids=["ev-B"],
            event_type=EventType.TOOL_CALL_STARTED,
            timestamp="2026-08-15T10:00:00Z",
            status=EventStatus.IN_PROGRESS
        )
        evB = TanukiChronicleEvent(
            event_id="ev-B",
            run_id="cycle-run",
            stage_id=1,
            agent_id="agent-1",
            parent_event_ids=["ev-A"],
            event_type=EventType.TOOL_CALL_COMPLETED,
            timestamp="2026-08-15T10:01:00Z",
            status=EventStatus.SUCCESS
        )
        cycle_trace = ExecutionTrace(run_id="cycle-run", events=[evA, evB])
        builder = WorldTreeGraphBuilder(cycle_trace)
        # Should not hang or crash
        graph = builder.build_graph_response(include_artifacts=False)
        self.assertEqual(len(graph.nodes), 2)
        self.assertEqual(len(graph.edges), 2)

    def test_timeline_response(self):
        builder = WorldTreeGraphBuilder(self.trace, self.artifacts)
        timeline = builder.build_timeline_response()

        self.assertIsInstance(timeline, TimelineResponse)
        self.assertEqual(timeline.run_id, self.run_id)
        self.assertEqual(len(timeline.stages), 3)
        self.assertEqual(timeline.stages[0].stage_id, 1)
        self.assertEqual(len(timeline.stages[0].spans), 2)
        self.assertEqual(timeline.stages[0].spans[1].duration_ms, 150.0)

    def test_artifact_lineage_response(self):
        builder = WorldTreeGraphBuilder(self.trace, self.artifacts)
        lineage = builder.build_artifact_lineage_response("art-code-2")

        self.assertIsInstance(lineage, ArtifactLineageGraphResponse)
        self.assertEqual(lineage.target_artifact_id, "art-code-2")
        self.assertIn("art-spec-1", lineage.ancestor_artifact_ids)
        self.assertIn("ev-5", lineage.causal_event_ids)


if __name__ == "__main__":
    unittest.main()
