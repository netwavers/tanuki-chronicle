"""
Base storage interfaces for TANUKI Chronicle.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Union
from ..models import TanukiChronicleEvent, ExecutionTrace, EventType


class StorageBackend(ABC):
    """Abstract interface for Chronicle event storage backends."""

    @abstractmethod
    def append_event(self, event: TanukiChronicleEvent) -> None:
        """Persist a single event record."""
        pass

    @abstractmethod
    def append_events(self, events: List[TanukiChronicleEvent]) -> None:
        """Persist multiple event records in order."""
        pass

    @abstractmethod
    def get_event(self, event_id: str) -> Optional[TanukiChronicleEvent]:
        """Retrieve a single event by its unique ID."""
        pass

    @abstractmethod
    def get_events(
        self,
        run_id: Optional[str] = None,
        stage_id: Optional[Union[str, int]] = None,
        agent_id: Optional[str] = None,
        event_type: Optional[Union[EventType, str]] = None,
        limit: Optional[int] = None,
    ) -> List[TanukiChronicleEvent]:
        """Retrieve filtered events matching given criteria."""
        pass

    @abstractmethod
    def get_trace(self, run_id: str) -> ExecutionTrace:
        """Construct full ExecutionTrace for a given run ID."""
        pass

    @abstractmethod
    def list_runs(self) -> List[str]:
        """List all known run IDs."""
        pass

    def get_run_summaries(self) -> List[Dict[str, Any]]:
        """Retrieve metadata summaries for all recorded runs."""
        from ..trace import TraceAnalyzer
        runs = self.list_runs()
        summaries = []
        for r_id in runs:
            events = self.get_events(run_id=r_id)
            if not events:
                continue
            title = None
            for ev in events:
                if ev.event_type == EventType.TASK_INIT and ev.metadata.get("title"):
                    title = ev.metadata["title"]
                    break
            stages = sorted(list(set(str(ev.stage_id) for ev in events)))
            agents_map = {}
            for ev in events:
                agents_map[ev.agent_id] = ev.agent_name or ev.agent_id
            agents_list = [{"agent_id": aid, "agent_name": aname} for aid, aname in agents_map.items()]
            summaries.append({
                "run_id": r_id,
                "title": title or f"Run {r_id}",
                "event_count": len(events),
                "start_time": events[0].timestamp,
                "end_time": events[-1].timestamp,
                "status": events[-1].status.value,
                "stages": stages,
                "agents": agents_list,
            })
        return summaries

    def get_tree(self, run_id: str) -> Dict[str, Any]:
        """Construct graph nodes and edges for World Tree DAG visualization."""
        from ..trace import TraceAnalyzer
        analyzer = TraceAnalyzer.from_storage(self, run_id)
        return analyzer.to_graph_data()

    def get_artifact_lineage(self, artifact_id: str, run_id: Optional[str] = None) -> Dict[str, Any]:
        """Construct causal lineage graph for a specific artifact."""
        from ..trace import TraceAnalyzer
        if run_id:
            analyzer = TraceAnalyzer.from_storage(self, run_id)
            return analyzer.get_artifact_lineage_graph(artifact_id)
        
        # Search across all runs if run_id not specified
        for r_id in self.list_runs():
            analyzer = TraceAnalyzer.from_storage(self, r_id)
            for ev in analyzer.trace.events:
                if any(artifact_id in out_a or out_a in artifact_id for out_a in ev.output_artifact_ids):
                    return analyzer.get_artifact_lineage_graph(artifact_id)

        # If not found, return empty lineage structure
        return {
            "artifact_id": artifact_id,
            "producing_event": None,
            "antecedent_artifacts": [],
            "downstream_artifacts": [],
            "contributing_events": [],
            "nodes": [{"id": artifact_id, "node_type": "artifact", "is_target": True, "label": artifact_id.split("/")[-1]}],
            "edges": [],
            "merkle_depth": 0,
        }

    def close(self) -> None:
        """Clean up resources or file handles if necessary."""
        pass

