"""
TANUKI Chronicle - Graph Visualization Protocol Engine (v0.1)

Converts raw event logs, execution traces, and artifact lineage into
pre-computed, cycle-safe graph structures for the World Tree Web Dashboard.
"""

from __future__ import annotations
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import uuid

from .models import (
    TanukiChronicleEvent,
    ExecutionTrace,
    ArtifactNode,
    EventType,
    EventStatus,
    ToolCallPayload,
    WorldTreeContext
)
try:
    from .schemas.graph_models import (
        NodeType,
        EdgeType,
        GraphNode,
        GraphEdge,
        GraphCluster,
        ClusterSummary,
        GraphStats,
        ViewportHint,
        WorldTreeGraphResponse,
        TimelineSpan,
        TimelineStageGroup,
        TimelineResponse,
        ArtifactLineageGraphResponse
    )
except ImportError:
    from schemas.graph_models import (
        NodeType,
        EdgeType,
        GraphNode,
        GraphEdge,
        GraphCluster,
        ClusterSummary,
        GraphStats,
        ViewportHint,
        WorldTreeGraphResponse,
        TimelineSpan,
        TimelineStageGroup,
        TimelineResponse,
        ArtifactLineageGraphResponse
    )


class WorldTreeGraphBuilder:
    """
    Constructs World Tree Graph Response and Timeline DTOs from ExecutionTraces.
    Performs cycle-safe topological layering and artifact lineage resolution.
    """

    def __init__(self, trace: ExecutionTrace, artifacts: Optional[List[ArtifactNode]] = None):
        self.trace = trace
        self.events = trace.events
        self.run_id = trace.run_id
        self.artifacts = artifacts or []
        self._artifact_map: Dict[str, ArtifactNode] = {a.artifact_id: a for a in self.artifacts}

    def _determine_node_type(self, ev: TanukiChronicleEvent) -> NodeType:
        if ev.world_tree and ev.event_type in (EventType.HYPOTHESIS_BRANCHED, EventType.BRANCH_MERGED):
            return NodeType.HYPOTHESIS_BRANCH
        if ev.event_type == EventType.REVIEW_EVALUATED:
            return NodeType.DECISION
        if ev.event_type == EventType.STAGE_TRANSITION:
            return NodeType.STAGE
        return NodeType.EVENT

    def _format_node_label(self, ev: TanukiChronicleEvent) -> Tuple[str, Optional[str]]:
        """Return (label, sub_label) for human-readable display."""
        sub_label = ev.agent_name or ev.agent_id
        if ev.event_type == EventType.TOOL_CALL_STARTED or ev.event_type == EventType.TOOL_CALL_COMPLETED:
            tool_name = ev.tool_call.tool_name if ev.tool_call else "tool_call"
            return f"Tool: {tool_name}", sub_label
        elif ev.event_type == EventType.STAGE_TRANSITION:
            return f"Stage {ev.stage_id}", sub_label
        elif ev.event_type == EventType.REVIEW_EVALUATED:
            return "Review Decision", sub_label
        elif ev.event_type == EventType.HYPOTHESIS_BRANCHED:
            branch = ev.world_tree.branch_id if ev.world_tree else "branch"
            return f"Hypothesis Branch: {branch}", sub_label
        elif ev.event_type == EventType.BRANCH_MERGED:
            return "Branch Merged", sub_label
        elif ev.event_type == EventType.ARTIFACT_CREATED:
            art_ids = ev.output_artifact_ids
            art_desc = art_ids[0][:8] if art_ids else "artifact"
            return f"Artifact: {art_desc}", sub_label
        elif ev.event_type == EventType.FAILURE_CAPTURED:
            return "Failure Captured", sub_label
        elif ev.event_type == EventType.TASK_INIT:
            return f"Task Init: {ev.run_id[:8]}", sub_label
        elif ev.event_type == EventType.TASK_COMPLETED:
            return "Task Completed", sub_label
        return ev.event_type.value.replace("_", " ").title(), sub_label

    def _compute_topological_layers(
        self,
        event_ids: List[str],
        parents_map: Dict[str, List[str]]
    ) -> Tuple[Dict[str, int], Dict[str, int]]:
        """
        Compute (depth, layer) for each node.
        Uses Kahn's algorithm with cycle protection (Tarjan-inspired back-edge trimming).
        """
        in_degree: Dict[str, int] = {eid: 0 for eid in event_ids}
        children_map: Dict[str, List[str]] = defaultdict(list)
        all_ids = set(event_ids)

        for eid in event_ids:
            for pid in parents_map.get(eid, []):
                if pid in all_ids:
                    children_map[pid].append(eid)
                    in_degree[eid] += 1

        queue: deque[str] = deque([eid for eid, deg in in_degree.items() if deg == 0])
        depths: Dict[str, int] = {eid: 0 for eid in event_ids}
        layers: Dict[str, int] = {eid: 0 for eid in event_ids}

        visited_count = 0
        while queue:
            curr = queue.popleft()
            visited_count += 1
            curr_depth = depths[curr]
            curr_layer = layers[curr]

            for child in children_map[curr]:
                depths[child] = max(depths[child], curr_depth + 1)
                layers[child] = max(layers[child], curr_layer + 1)
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    queue.append(child)

        # Fallback for remaining cycles if any
        if visited_count < len(event_ids):
            for eid in event_ids:
                if in_degree[eid] > 0 and depths[eid] == 0:
                    depths[eid] = visited_count
                    layers[eid] = visited_count

        return depths, layers

    def build_graph_response(self, include_artifacts: bool = True) -> WorldTreeGraphResponse:
        """Construct the complete WorldTreeGraphResponse DTO."""
        event_ids = [ev.event_id for ev in self.events]
        parents_map = {ev.event_id: ev.parent_event_ids for ev in self.events}
        depths, layers = self._compute_topological_layers(event_ids, parents_map)

        nodes: List[GraphNode] = []
        edges: List[GraphEdge] = []
        status_distribution: Dict[str, int] = defaultdict(int)
        stage_clusters: Dict[str, List[str]] = defaultdict(list)
        stage_durations: Dict[str, float] = defaultdict(float)
        stage_status_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))

        total_duration_ms = 0.0
        seen_edge_ids: Set[str] = set()

        # 1. Build Event GraphNodes
        for ev in self.events:
            status_distribution[ev.status.value] += 1
            stage_key = str(ev.stage_id)
            stage_clusters[stage_key].append(ev.event_id)
            stage_status_counts[stage_key][ev.status.value] += 1

            latency = 0.0
            if ev.tool_call and ev.tool_call.duration_ms is not None:
                latency = ev.tool_call.duration_ms
                total_duration_ms += latency
                stage_durations[stage_key] += latency

            label, sub_label = self._format_node_label(ev)
            node_type = self._determine_node_type(ev)

            metrics: Dict[str, float] = {}
            if latency > 0:
                metrics["duration_ms"] = latency
            if "tokens" in ev.metadata:
                metrics["tokens"] = float(ev.metadata["tokens"])

            gn = GraphNode(
                id=ev.event_id,
                type=node_type,
                label=label,
                sub_label=sub_label,
                event_type=ev.event_type,
                status=ev.status,
                stage_id=ev.stage_id,
                agent_id=ev.agent_id,
                agent_name=ev.agent_name,
                timestamp=ev.timestamp,
                duration_ms=latency if latency > 0 else None,
                layer=layers.get(ev.event_id, 0),
                depth=depths.get(ev.event_id, 0),
                cluster_id=f"stage:{stage_key}",
                input_artifact_ids=ev.input_artifact_ids,
                output_artifact_ids=ev.output_artifact_ids,
                tool_call=ev.tool_call,
                world_tree=ev.world_tree,
                metrics=metrics,
                metadata=ev.metadata
            )
            nodes.append(gn)

            # 2. Build Causal Edges
            for pid in ev.parent_event_ids:
                edge_id = f"{pid}->{ev.event_id}:causal"
                if edge_id not in seen_edge_ids:
                    seen_edge_ids.add(edge_id)
                    edge_type = EdgeType.CAUSAL
                    if ev.event_type == EventType.BRANCH_MERGED:
                        edge_type = EdgeType.BRANCH_MERGE
                    elif ev.event_type == EventType.HYPOTHESIS_BRANCHED:
                        edge_type = EdgeType.BRANCH_FORK

                    edges.append(GraphEdge(
                        id=edge_id,
                        source=pid,
                        target=ev.event_id,
                        type=edge_type,
                        weight=1.0
                    ))

        # 3. Build Artifact Nodes & Edges if requested
        if include_artifacts:
            for art_id, art in self._artifact_map.items():
                art_node_id = f"artifact:{art_id}"
                # Derive layer from creating event
                parent_layer = layers.get(art.created_by_event_id, 0)
                parent_depth = depths.get(art.created_by_event_id, 0)

                art_gn = GraphNode(
                    id=art_node_id,
                    type=NodeType.ARTIFACT,
                    label=art.name or f"Artifact {art_id[:8]}",
                    sub_label=f"CAS: {art.content_hash[:12]}",
                    status=EventStatus.SUCCESS,
                    stage_id="artifacts",
                    agent_id="system",
                    agent_name="CAS Storage",
                    timestamp=art.created_at,
                    layer=parent_layer + 1,
                    depth=parent_depth + 1,
                    cluster_id="stage:artifacts",
                    cas_hash=art.content_hash,
                    metadata=art.metadata
                )
                nodes.append(art_gn)

                # Edge: Event -> Created Artifact
                edge_out_id = f"{art.created_by_event_id}->{art_node_id}:artifact_output"
                if edge_out_id not in seen_edge_ids:
                    seen_edge_ids.add(edge_out_id)
                    edges.append(GraphEdge(
                        id=edge_out_id,
                        source=art.created_by_event_id,
                        target=art_node_id,
                        type=EdgeType.ARTIFACT_OUTPUT,
                        weight=1.0
                    ))

                # Edges: Antecedent Artifact -> Derived Artifact
                for parent_art_id in art.derived_from_artifact_ids:
                    parent_art_node_id = f"artifact:{parent_art_id}"
                    edge_der_id = f"{parent_art_node_id}->{art_node_id}:derivation"
                    if edge_der_id not in seen_edge_ids:
                        seen_edge_ids.add(edge_der_id)
                        edges.append(GraphEdge(
                            id=edge_der_id,
                            source=parent_art_node_id,
                            target=art_node_id,
                            type=EdgeType.DERIVATION,
                            weight=1.0
                        ))

            # Connect Consuming Events -> Artifact Input
            for ev in self.events:
                for inp_art_id in ev.input_artifact_ids:
                    inp_art_node_id = f"artifact:{inp_art_id}"
                    if inp_art_id in self._artifact_map:
                        edge_in_id = f"{inp_art_node_id}->{ev.event_id}:artifact_input"
                        if edge_in_id not in seen_edge_ids:
                            seen_edge_ids.add(edge_in_id)
                            edges.append(GraphEdge(
                                id=edge_in_id,
                                source=inp_art_node_id,
                                target=ev.event_id,
                                type=EdgeType.ARTIFACT_INPUT,
                                weight=1.0
                            ))

        # 4. Build Clusters (Stages)
        clusters: List[GraphCluster] = []
        for stage_key, node_id_list in stage_clusters.items():
            clusters.append(GraphCluster(
                id=f"stage:{stage_key}",
                label=f"Stage {stage_key}",
                type="stage",
                node_ids=node_id_list,
                collapsed=False,
                summary=ClusterSummary(
                    total_nodes=len(node_id_list),
                    status_counts=dict(stage_status_counts[stage_key]),
                    duration_ms=stage_durations[stage_key]
                )
            ))

        # 5. Stats and Viewport
        max_depth = max(depths.values()) if depths else 0
        layer_counts = defaultdict(int)
        for lay in layers.values():
            layer_counts[lay] += 1
        max_width = max(layer_counts.values()) if layer_counts else 0

        root_ids = [ev.event_id for ev in self.events if not ev.parent_event_ids]
        target_ids_set = {e.target for e in edges if e.type == EdgeType.CAUSAL}
        terminal_ids = [ev.event_id for ev in self.events if ev.event_id not in target_ids_set]

        stats = GraphStats(
            total_events=len(self.events),
            total_artifacts=len(self.artifacts),
            total_stages=len(stage_clusters),
            total_duration_ms=total_duration_ms,
            status_distribution=dict(status_distribution),
            max_depth=max_depth,
            max_width=max_width
        )

        focus_id = root_ids[0] if root_ids else (nodes[0].id if nodes else None)
        viewport_hint = ViewportHint(
            default_focus_node_id=focus_id,
            suggested_zoom=1.0
        )

        return WorldTreeGraphResponse(
            run_id=self.run_id,
            schema_version="v0.1",
            root_node_ids=root_ids,
            terminal_node_ids=terminal_ids,
            nodes=nodes,
            edges=edges,
            clusters=clusters,
            stats=stats,
            viewport_hint=viewport_hint
        )

    def build_timeline_response(self) -> TimelineResponse:
        """Group events into hierarchical stage and span timelines."""
        if not self.events:
            return TimelineResponse(
                run_id=self.run_id,
                schema_version="v0.1",
                start_time=datetime.now(timezone.utc).isoformat(),
                stages=[]
            )

        events_by_stage: Dict[Union[str, int], List[TanukiChronicleEvent]] = defaultdict(list)
        for ev in self.events:
            events_by_stage[ev.stage_id].append(ev)

        stage_groups: List[TimelineStageGroup] = []
        for stage_id, ev_list in sorted(events_by_stage.items(), key=lambda item: str(item[0])):
            ev_list_sorted = sorted(ev_list, key=lambda x: x.timestamp)
            stage_start = ev_list_sorted[0].timestamp
            stage_end = ev_list_sorted[-1].timestamp
            stage_status = EventStatus.SUCCESS
            if any(e.status == EventStatus.FAILURE for e in ev_list):
                stage_status = EventStatus.FAILURE
            elif any(e.status == EventStatus.IN_PROGRESS for e in ev_list):
                stage_status = EventStatus.IN_PROGRESS

            spans: List[TimelineSpan] = []
            for ev in ev_list_sorted:
                span_duration = ev.tool_call.duration_ms if (ev.tool_call and ev.tool_call.duration_ms) else None
                label, _ = self._format_node_label(ev)
                spans.append(TimelineSpan(
                    span_id=f"span:{ev.event_id}",
                    label=label,
                    agent_id=ev.agent_id,
                    agent_name=ev.agent_name,
                    stage_id=stage_id,
                    start_time=ev.timestamp,
                    end_time=ev.timestamp,
                    duration_ms=span_duration,
                    status=ev.status,
                    event_ids=[ev.event_id]
                ))

            stage_groups.append(TimelineStageGroup(
                stage_id=stage_id,
                label=f"Stage {stage_id}",
                start_time=stage_start,
                end_time=stage_end,
                status=stage_status,
                spans=spans
            ))

        run_start = self.events[0].timestamp
        run_end = self.events[-1].timestamp

        return TimelineResponse(
            run_id=self.run_id,
            schema_version="v0.1",
            start_time=run_start,
            end_time=run_end,
            stages=stage_groups
        )

    def build_artifact_lineage_response(self, target_artifact_id: str) -> ArtifactLineageGraphResponse:
        """Extract the causal provenance subgraph for a single artifact."""
        ancestor_art_ids: Set[str] = set()
        descendant_art_ids: Set[str] = set()
        causal_event_ids: Set[str] = set()

        # Backward traversal (Ancestors)
        queue = deque([target_artifact_id])
        while queue:
            curr = queue.popleft()
            art = self._artifact_map.get(curr)
            if art:
                causal_event_ids.add(art.created_by_event_id)
                for parent_art in art.derived_from_artifact_ids:
                    if parent_art not in ancestor_art_ids:
                        ancestor_art_ids.add(parent_art)
                        queue.append(parent_art)

        # Forward traversal (Descendants)
        children_map: Dict[str, List[str]] = defaultdict(list)
        for art in self.artifacts:
            for parent_art in art.derived_from_artifact_ids:
                children_map[parent_art].append(art.artifact_id)

        queue = deque([target_artifact_id])
        while queue:
            curr = queue.popleft()
            for child_art in children_map.get(curr, []):
                if child_art not in descendant_art_ids:
                    descendant_art_ids.add(child_art)
                    queue.append(child_art)

        # Find events consuming or producing target and its ancestors/descendants
        all_relevant_arts = ancestor_art_ids | descendant_art_ids | {target_artifact_id}
        for ev in self.events:
            if any(a in all_relevant_arts for a in ev.input_artifact_ids) or \
               any(a in all_relevant_arts for a in ev.output_artifact_ids):
                causal_event_ids.add(ev.event_id)

        # Build sub-graph
        full_graph = self.build_graph_response(include_artifacts=True)
        relevant_node_ids = causal_event_ids | {f"artifact:{a}" for a in all_relevant_arts}

        sub_nodes = [n for n in full_graph.nodes if n.id in relevant_node_ids]
        sub_edges = [e for e in full_graph.edges if e.source in relevant_node_ids and e.target in relevant_node_ids]

        return ArtifactLineageGraphResponse(
            target_artifact_id=target_artifact_id,
            schema_version="v0.1",
            nodes=sub_nodes,
            edges=sub_edges,
            ancestor_artifact_ids=sorted(list(ancestor_art_ids)),
            descendant_artifact_ids=sorted(list(descendant_art_ids)),
            causal_event_ids=sorted(list(causal_event_ids))
        )
