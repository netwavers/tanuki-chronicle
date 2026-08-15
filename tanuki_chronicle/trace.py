"""
Execution Trace Analysis & Causal Graph Engine for TANUKI Chronicle.

Reconstructs DAG execution history, analyzes stage lifecycles, and backtracks
Merkle artifact lineage from immutable event logs.
"""

from __future__ import annotations
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from .models import ExecutionTrace, TanukiChronicleEvent, EventType, EventStatus, ArtifactLineageNode
from .storage import StorageBackend
from .tree import ChronicleTree


class TraceAnalyzer:
    """
    Analyzes execution traces, inspects DAG structures, and visualizes
    workflow lineages.
    """

    def __init__(self, trace: ExecutionTrace):
        self.trace = trace
        self.events_by_id: Dict[str, TanukiChronicleEvent] = {
            ev.event_id: ev for ev in trace.events
        }

    @classmethod
    def from_storage(cls, storage: StorageBackend, run_id: str) -> TraceAnalyzer:
        """Instantiate analyzer directly by loading run from storage."""
        trace = storage.get_trace(run_id)
        return cls(trace)

    @property
    def event_count(self) -> int:
        return len(self.trace.events)

    def get_roots(self) -> List[TanukiChronicleEvent]:
        """Find events with no parent antecedents."""
        return [ev for ev in self.trace.events if not ev.parent_event_ids]

    def get_leaves(self) -> List[TanukiChronicleEvent]:
        """Find leaf events (events that are not parents of any other event)."""
        parent_ids_set = {
            pid for ev in self.trace.events for pid in ev.parent_event_ids
        }
        return [ev for ev in self.trace.events if ev.event_id not in parent_ids_set]

    def get_lineage_for_artifact(self, artifact_id: str) -> List[TanukiChronicleEvent]:
        """
        Backtrack causal chain of events and ancestral artifacts that contributed
        to the creation of a given artifact ID (Merkle DFS).
        """
        visited_artifacts: Set[str] = set()
        visited_events: Set[str] = set()
        contributing_events: List[TanukiChronicleEvent] = []

        def _backtrack_art(art_id: str) -> None:
            if art_id in visited_artifacts:
                return
            visited_artifacts.add(art_id)

            # Find event that produced art_id
            for ev in self.trace.events:
                if art_id in ev.output_artifact_ids:
                    if ev.event_id not in visited_events:
                        visited_events.add(ev.event_id)
                        contributing_events.append(ev)
                        # Recursively trace all input artifacts of this event
                        for parent_art in ev.input_artifact_ids:
                            _backtrack_art(parent_art)

        _backtrack_art(artifact_id)
        # Return in topological / chronological order
        return sorted(contributing_events, key=lambda e: e.timestamp)

    def get_lineage_tree(self, artifact_id: str) -> ArtifactLineageNode:
        """
        Build a hierarchical lineage tree node for an artifact including
        antecedent input artifacts, tool calls, and decisions.
        """
        tree = ChronicleTree(self.trace)
        return tree.build_lineage_tree(artifact_id)

    def dump_lineage_tree(
        self,
        artifact_id: Optional[str] = None,
        format: str = "text",
        **kwargs,
    ) -> str:
        """Dump formatted lineage tree (text, markdown, mermaid, json)."""
        tree = ChronicleTree(self.trace)
        return tree.dump(artifact_id=artifact_id, format=format, **kwargs)

    def to_lineage_markdown(self, artifact_id: Optional[str] = None, **kwargs) -> str:
        """Generate structured markdown report for artifact lineage tree."""
        tree = ChronicleTree(self.trace)
        return tree.render_markdown(artifact_id=artifact_id, **kwargs)

    def to_lineage_mermaid(self, artifact_id: Optional[str] = None) -> str:
        """Generate Mermaid flowchart for artifact lineage."""
        tree = ChronicleTree(self.trace)
        return tree.render_mermaid(artifact_id=artifact_id)

    def get_stage_summaries(self) -> List[Dict[str, Any]]:
        """Compute aggregate metrics grouped by stage ID."""
        stages: Dict[str, Dict[str, Any]] = {}
        for ev in self.trace.events:
            s_key = str(ev.stage_id)
            if s_key not in stages:
                stages[s_key] = {
                    "stage_id": ev.stage_id,
                    "event_count": 0,
                    "agents": set(),
                    "tool_calls": 0,
                    "artifacts_created": 0,
                    "failures": 0,
                    "start_time": ev.timestamp,
                    "end_time": ev.timestamp,
                }
            st = stages[s_key]
            st["event_count"] += 1
            if ev.agent_name:
                st["agents"].add(f"{ev.agent_name} ({ev.agent_id[:8]})")
            else:
                st["agents"].add(ev.agent_id[:8])
            if ev.event_type == EventType.TOOL_CALL_COMPLETED:
                st["tool_calls"] += 1
            elif ev.event_type == EventType.ARTIFACT_CREATED:
                st["artifacts_created"] += 1
            if ev.status == EventStatus.FAILURE or ev.event_type == EventType.FAILURE_CAPTURED:
                st["failures"] += 1
            st["end_time"] = ev.timestamp

        result = []
        for s_data in stages.values():
            s_data["agents"] = sorted(list(s_data["agents"]))
            result.append(s_data)
        return result

    def to_mermaid_dag(self) -> str:
        """Generate a Mermaid flowchart visualizing the execution DAG."""
        lines = ["```mermaid", "graph TD"]
        for ev in self.trace.events:
            label = f"E_{ev.event_id[:6]}[\"{ev.event_type.value}<br/>stage:{ev.stage_id}\"]"
            lines.append(f"    {label}")
            for pid in ev.parent_event_ids:
                if pid in self.events_by_id:
                    lines.append(f"    E_{pid[:6]} --> E_{ev.event_id[:6]}")
        lines.append("```")
        return "\n".join(lines)

    def to_summary_markdown(self) -> str:
        """Generate a rich markdown report summarizing the trace."""
        lines = [
            f"# Chronicle Execution Trace Report: `{self.trace.run_id}`",
            "",
            f"- **Total Events:** {self.event_count}",
            f"- **Root Events:** {len(self.get_roots())}",
            f"- **Leaf Events:** {len(self.get_leaves())}",
            "",
            "## Stage Summaries",
            "",
            "| Stage | Events | Agents | Tool Calls | Artifacts | Failures |",
            "| :--- | :---: | :--- | :---: | :---: | :---: |",
        ]
        for s in self.get_stage_summaries():
            agents_str = ", ".join(s["agents"])
            lines.append(
                f"| Stage {s['stage_id']} | {s['event_count']} | {agents_str} | {s['tool_calls']} | {s['artifacts_created']} | {s['failures']} |"
            )

        lines.extend([
            "",
            "## Event Sequence",
            "",
            "| # | Event ID | Stage | Event Type | Status | Agent | Details |",
            "| :---: | :--- | :---: | :--- | :---: | :--- | :--- |",
        ])

        for idx, ev in enumerate(self.trace.events, 1):
            detail = ""
            if ev.tool_call:
                detail = f"tool: `{ev.tool_call.tool_name}` ({ev.tool_call.duration_ms or 0}ms)"
            elif ev.output_artifact_ids:
                detail = f"art: `{', '.join([a.split('/')[-1][:12] for a in ev.output_artifact_ids])}`"
            elif "reason" in ev.metadata:
                detail = f"reason: {ev.metadata['reason']}"
            elif "title" in ev.metadata:
                detail = f"title: {ev.metadata['title']}"

            agent_disp = ev.agent_name or ev.agent_id[:8]
            lines.append(
                f"| {idx} | `{ev.event_id[:8]}` | {ev.stage_id} | `{ev.event_type.value}` | `{ev.status.value}` | {agent_disp} | {detail} |"
            )

        return "\n".join(lines)

    def to_graph_data(self) -> Dict[str, Any]:
        """
        Construct complete World Tree DAG visualization graph data.
        Returns dictionary containing nodes, edges, artifacts, stages, and metrics.
        """
        nodes: List[Dict[str, Any]] = []
        edges: List[Dict[str, Any]] = []
        artifacts_map: Dict[str, Dict[str, Any]] = {}
        edge_ids: Set[str] = set()

        for ev in self.trace.events:
            # Build event node
            label = ev.event_type.value
            if ev.tool_call and ev.tool_call.tool_name:
                label = f"{ev.tool_call.tool_name}"
            elif ev.event_type == EventType.TASK_INIT and ev.metadata.get("title"):
                label = f"Task: {ev.metadata.get('title')}"
            elif ev.event_type == EventType.STAGE_TRANSITION:
                label = f"Stage -> {ev.stage_id}"
            
            node_data = {
                "id": ev.event_id,
                "node_type": "event",
                "event_type": ev.event_type.value,
                "label": label,
                "stage_id": ev.stage_id,
                "agent_id": ev.agent_id,
                "agent_name": ev.agent_name or ev.agent_id,
                "status": ev.status.value,
                "timestamp": ev.timestamp,
                "parent_event_ids": list(ev.parent_event_ids),
                "input_artifact_ids": list(ev.input_artifact_ids),
                "output_artifact_ids": list(ev.output_artifact_ids),
                "tool_call": ev.tool_call.model_dump() if ev.tool_call else None,
                "world_tree": ev.world_tree.model_dump() if ev.world_tree else None,
                "metadata": ev.metadata,
            }
            nodes.append(node_data)

            # Causal DAG edges (parent -> child)
            for pid in ev.parent_event_ids:
                edge_id = f"{pid}->{ev.event_id}"
                if edge_id not in edge_ids:
                    edge_ids.add(edge_id)
                    edges.append({
                        "id": edge_id,
                        "source": pid,
                        "target": ev.event_id,
                        "type": "causal",
                    })

            # Record artifacts and create artifact edges
            for aid in ev.output_artifact_ids:
                art_name = ev.metadata.get("artifact_name", aid.split("/")[-1])
                content_hash = ev.metadata.get("content_hash", aid.split("/")[-1])
                mime_type = ev.metadata.get("mime_type", "text/markdown")
                if aid not in artifacts_map:
                    artifacts_map[aid] = {
                        "artifact_id": aid,
                        "name": art_name,
                        "content_hash": content_hash,
                        "mime_type": mime_type,
                        "created_by_event_id": ev.event_id,
                        "stage_id": ev.stage_id,
                        "created_at": ev.timestamp,
                    }
                edge_id = f"{ev.event_id}->{aid}"
                if edge_id not in edge_ids:
                    edge_ids.add(edge_id)
                    edges.append({
                        "id": edge_id,
                        "source": ev.event_id,
                        "target": aid,
                        "type": "artifact_output",
                    })

            for aid in ev.input_artifact_ids:
                edge_id = f"{aid}->{ev.event_id}"
                if edge_id not in edge_ids:
                    edge_ids.add(edge_id)
                    edges.append({
                        "id": edge_id,
                        "source": aid,
                        "target": ev.event_id,
                        "type": "artifact_input",
                    })

        # Append artifact nodes
        for aid, ainfo in artifacts_map.items():
            nodes.append({
                "id": aid,
                "node_type": "artifact",
                "event_type": "artifact",
                "label": ainfo.get("name", aid.split("/")[-1]),
                "stage_id": ainfo.get("stage_id", 1),
                "agent_id": "cas",
                "agent_name": "CAS Store",
                "status": "success",
                "timestamp": ainfo.get("created_at", ""),
                "artifact_info": ainfo,
            })

        roots = [ev.event_id for ev in self.get_roots()]
        leaves = [ev.event_id for ev in self.get_leaves()]

        return {
            "run_id": self.trace.run_id,
            "event_count": len(self.trace.events),
            "root_event_id": self.trace.root_event_id or (roots[0] if roots else None),
            "nodes": nodes,
            "edges": edges,
            "artifacts": list(artifacts_map.values()),
            "stages": self.get_stage_summaries(),
            "summary": {
                "total_events": len(self.trace.events),
                "total_nodes": len(nodes),
                "total_edges": len(edges),
                "total_artifacts": len(artifacts_map),
                "roots": roots,
                "leaves": leaves,
                "start_time": self.trace.events[0].timestamp if self.trace.events else None,
                "end_time": self.trace.events[-1].timestamp if self.trace.events else None,
            },
        }

    def get_artifact_lineage_graph(self, artifact_id: str) -> Dict[str, Any]:
        """
        Build Merkle lineage DAG for a specific artifact ID.
        Backtracks causal ancestral events and inputs, and identifies downstream derivatives.
        """
        target_id = artifact_id
        clean_target = artifact_id.split("/")[-1]

        def matches_art(aid: str) -> bool:
            return aid == target_id or aid.endswith(clean_target) or clean_target in aid

        # Find producing event
        producing_ev: Optional[TanukiChronicleEvent] = None
        for ev in self.trace.events:
            for aid in ev.output_artifact_ids:
                if matches_art(aid):
                    producing_ev = ev
                    target_id = aid
                    break
            if producing_ev:
                break

        # Merkle DFS upstream
        visited_artifacts: Set[str] = set()
        visited_events: Set[str] = set()
        contributing_events: List[TanukiChronicleEvent] = []
        antecedent_artifacts: Set[str] = set()

        def _trace_upstream(aid: str) -> None:
            if aid in visited_artifacts:
                return
            visited_artifacts.add(aid)
            for ev in self.trace.events:
                if any(matches_art_exact(aid, out_a) for out_a in ev.output_artifact_ids):
                    if ev.event_id not in visited_events:
                        visited_events.add(ev.event_id)
                        contributing_events.append(ev)
                        for in_a in ev.input_artifact_ids:
                            antecedent_artifacts.add(in_a)
                            _trace_upstream(in_a)

        def matches_art_exact(a1: str, a2: str) -> bool:
            return a1 == a2 or a1.split("/")[-1] == a2.split("/")[-1]

        if producing_ev:
            _trace_upstream(target_id)

        # Downstream derivative DFS
        downstream_artifacts: Set[str] = set()
        downstream_events: List[TanukiChronicleEvent] = []
        down_visited_arts: Set[str] = set([target_id])

        def _trace_downstream(aid: str) -> None:
            for ev in self.trace.events:
                if any(matches_art_exact(aid, in_a) for in_a in ev.input_artifact_ids):
                    if ev.event_id not in visited_events:
                        visited_events.add(ev.event_id)
                        downstream_events.append(ev)
                    for out_a in ev.output_artifact_ids:
                        if out_a not in down_visited_arts:
                            down_visited_arts.add(out_a)
                            downstream_artifacts.add(out_a)
                            _trace_downstream(out_a)

        if producing_ev:
            _trace_downstream(target_id)

        event_dict = {ev.event_id: ev for ev in (contributing_events + downstream_events)}
        all_events = sorted(list(event_dict.values()), key=lambda e: e.timestamp)
        
        # Build subgraph nodes & edges
        nodes = []
        edges = []
        edge_ids = set()

        # Add target artifact node
        nodes.append({
            "id": target_id,
            "node_type": "artifact",
            "is_target": True,
            "label": target_id.split("/")[-1],
            "artifact_id": target_id,
        })

        for art in sorted(list(antecedent_artifacts)):
            nodes.append({
                "id": art,
                "node_type": "artifact",
                "is_target": False,
                "label": art.split("/")[-1],
                "artifact_id": art,
                "role": "antecedent",
            })

        for art in sorted(list(downstream_artifacts)):
            nodes.append({
                "id": art,
                "node_type": "artifact",
                "is_target": False,
                "label": art.split("/")[-1],
                "artifact_id": art,
                "role": "downstream",
            })

        for ev in all_events:
            nodes.append({
                "id": ev.event_id,
                "node_type": "event",
                "event_type": ev.event_type.value,
                "label": ev.tool_call.tool_name if ev.tool_call else ev.event_type.value,
                "stage_id": ev.stage_id,
                "agent_id": ev.agent_id,
                "agent_name": ev.agent_name,
                "status": ev.status.value,
                "timestamp": ev.timestamp,
            })
            for in_a in ev.input_artifact_ids:
                eid = f"{in_a}->{ev.event_id}"
                if eid not in edge_ids:
                    edge_ids.add(eid)
                    edges.append({"id": eid, "source": in_a, "target": ev.event_id, "type": "artifact_input"})
            for out_a in ev.output_artifact_ids:
                eid = f"{ev.event_id}->{out_a}"
                if eid not in edge_ids:
                    edge_ids.add(eid)
                    edges.append({"id": eid, "source": ev.event_id, "target": out_a, "type": "artifact_output"})

        return {
            "artifact_id": target_id,
            "producing_event": producing_ev.model_dump() if producing_ev else None,
            "antecedent_artifacts": sorted(list(antecedent_artifacts)),
            "downstream_artifacts": sorted(list(downstream_artifacts)),
            "contributing_events": [ev.model_dump() for ev in contributing_events],
            "nodes": nodes,
            "edges": edges,
            "merkle_depth": len(antecedent_artifacts) + (1 if producing_ev else 0),
        }

