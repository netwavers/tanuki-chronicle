"""
JSON Lines (.jsonl) Append-Only Storage Backend for TANUKI Chronicle.

Stores events in immutable, streamable `.jsonl` files per run:
`<base_dir>/<run_id>/events.jsonl`
"""

from __future__ import annotations
import os
from pathlib import Path
import threading
from typing import Any, Dict, Iterator, List, Optional, Union

from ..models import TanukiChronicleEvent, ExecutionTrace, EventType
from .base import StorageBackend


class JsonlStorageBackend(StorageBackend):
    """
    Append-Only JSON Lines storage backend.
    
    Provides high-throughput, low-latency zero-copy streaming event logging
    with thread-safe file writes.
    """

    def __init__(self, base_dir: Union[str, Path] = ".chronicle/runs"):
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _get_run_dir(self, run_id: str) -> Path:
        """Get or create run directory."""
        run_dir = self.base_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    def _get_events_file(self, run_id: str) -> Path:
        """Get path to events.jsonl for given run."""
        return self._get_run_dir(run_id) / "events.jsonl"

    def append_event(self, event: TanukiChronicleEvent) -> None:
        """Append a single event to run's events.jsonl."""
        file_path = self._get_events_file(event.run_id)
        line = event.to_json_line() + "\n"
        with self._lock:
            with open(file_path, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()

    def append_events(self, events: List[TanukiChronicleEvent]) -> None:
        """Append multiple events efficiently."""
        if not events:
            return
        
        # Group by run_id if events span multiple runs
        runs_map: Dict[str, List[str]] = {}
        for ev in events:
            runs_map.setdefault(ev.run_id, []).append(ev.to_json_line() + "\n")

        with self._lock:
            for r_id, lines in runs_map.items():
                file_path = self._get_events_file(r_id)
                with open(file_path, "a", encoding="utf-8") as f:
                    f.writelines(lines)
                    f.flush()

    def _iter_events(self, run_id: str) -> Iterator[TanukiChronicleEvent]:
        """Iterate over events in a single run's events.jsonl."""
        file_path = self._get_events_file(run_id)
        if not file_path.exists():
            return
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                line_str = line.strip()
                if line_str:
                    try:
                        yield TanukiChronicleEvent.from_json_line(line_str)
                    except Exception:
                        continue

    def get_event(self, event_id: str) -> Optional[TanukiChronicleEvent]:
        """Search for an event by ID across runs."""
        for run_id in self.list_runs():
            for ev in self._iter_events(run_id):
                if ev.event_id == event_id:
                    return ev
        return None

    def get_events(
        self,
        run_id: Optional[str] = None,
        stage_id: Optional[Union[str, int]] = None,
        agent_id: Optional[str] = None,
        event_type: Optional[Union[EventType, str]] = None,
        limit: Optional[int] = None,
    ) -> List[TanukiChronicleEvent]:
        """Retrieve filtered events."""
        target_runs = [run_id] if run_id else self.list_runs()
        results: List[TanukiChronicleEvent] = []

        type_filter = (
            event_type.value if isinstance(event_type, EventType) else event_type
        ) if event_type else None

        for r_id in target_runs:
            for ev in self._iter_events(r_id):
                if stage_id is not None and str(ev.stage_id) != str(stage_id):
                    continue
                if agent_id is not None and ev.agent_id != agent_id:
                    continue
                if type_filter is not None and ev.event_type.value != type_filter:
                    continue
                results.append(ev)
                if limit is not None and len(results) >= limit:
                    return results

        return results

    def get_trace(self, run_id: str) -> ExecutionTrace:
        """Construct full ExecutionTrace for a run."""
        events = list(self._iter_events(run_id))
        root_event_id = events[0].event_id if events else None
        return ExecutionTrace(run_id=run_id, root_event_id=root_event_id, events=events)

    def list_runs(self) -> List[str]:
        """List all run IDs in storage directory."""
        if not self.base_dir.exists():
            return []
        runs = []
        for entry in self.base_dir.iterdir():
            if entry.is_dir() and (entry / "events.jsonl").exists():
                runs.append(entry.name)
        return sorted(runs)
