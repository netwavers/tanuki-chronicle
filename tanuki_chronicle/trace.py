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
