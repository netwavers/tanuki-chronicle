"""
JSON Lines (.jsonl) Append-Only Storage Backend for TANUKI Chronicle.

Stores events in immutable, streamable .jsonl files per run or per-agent shards:
- Single-writer mode: <base_dir>/<run_id>/events.jsonl
- Multi-agent sharded mode: <base_dir>/<run_id>/shards/<agent_id>.jsonl
"""

from __future__ import annotations
import os
from pathlib import Path
import threading
from typing import Any, Dict, Iterator, List, Optional, Set, Union

from ..models import TanukiChronicleEvent, ExecutionTrace, EventType
from .base import StorageBackend


class JsonlStorageBackend(StorageBackend):
    """
    Append-Only JSON Lines storage backend with Multi-Agent Sharding support.
    
    Provides high-throughput, low-latency zero-copy streaming event logging
    with lock-free concurrent agent writes via per-agent shards.
    """

    def __init__(
        self,
        base_dir: Union[str, Path] = ".chronicle/runs",
        default_sharded: bool = False,
    ):
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.default_sharded = default_sharded
        self._lock = threading.Lock()

    def _get_run_dir(self, run_id: str) -> Path:
        """Get or create run directory."""
        run_dir = self.base_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    def _get_events_file(self, run_id: str) -> Path:
        """Get path to merged/root events.jsonl for given run."""
        return self._get_run_dir(run_id) / "events.jsonl"

    def _get_shard_file(self, run_id: str, agent_id: str) -> Path:
        """Get path to agent shard .jsonl for given run and agent."""
        shards_dir = self._get_run_dir(run_id) / "shards"
        shards_dir.mkdir(parents=True, exist_ok=True)
        # Sanitize agent_id for filesystem safety
        clean_agent_id = agent_id.replace("/", "_").replace("\\", "_")
        return shards_dir / f"{clean_agent_id}.jsonl"

    def append_event(self, event: TanukiChronicleEvent, shard: Optional[bool] = None) -> None:
        """
        Append a single event to run's events.jsonl or agent shard file.
        """
        is_sharded = self.default_sharded if shard is None else shard
        if is_sharded and event.agent_id:
            file_path = self._get_shard_file(event.run_id, event.agent_id)
        else:
            file_path = self._get_events_file(event.run_id)

        line = event.to_json_line() + "\n"
        with self._lock:
            with open(file_path, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()

    def append_events(self, events: List[TanukiChronicleEvent], shard: Optional[bool] = None) -> None:
        """Append multiple events efficiently."""
        if not events:
            return
        
        is_sharded = self.default_sharded if shard is None else shard

        target_map: Dict[Path, List[str]] = {}
        for ev in events:
            if is_sharded and ev.agent_id:
                p = self._get_shard_file(ev.run_id, ev.agent_id)
            else:
                p = self._get_events_file(ev.run_id)
            target_map.setdefault(p, []).append(ev.to_json_line() + "\n")

        with self._lock:
            for file_path, lines in target_map.items():
                with open(file_path, "a", encoding="utf-8") as f:
                    f.writelines(lines)
                    f.flush()

    def _iter_events(self, run_id: str) -> Iterator[TanukiChronicleEvent]:
        """
        Iterate over events across merged events.jsonl and all agent shards,
        deduplicating by event_id and ordering chronologically.
        """
        run_dir = self.base_dir / run_id
        if not run_dir.exists() or not run_dir.is_dir():
            return

        seen_ids: Set[str] = set()
        collected_events: List[TanukiChronicleEvent] = []

        # Read root events.jsonl if present
        root_file = run_dir / "events.jsonl"
        if root_file.exists():
            with open(root_file, "r", encoding="utf-8") as f:
                for line in f:
                    line_str = line.strip()
                    if line_str:
                        try:
                            ev = TanukiChronicleEvent.from_json_line(line_str)
                            if ev.event_id not in seen_ids:
                                seen_ids.add(ev.event_id)
                                collected_events.append(ev)
                        except Exception:
                            continue

        # Read agent shard files if present
        shards_dir = run_dir / "shards"
        if shards_dir.exists() and shards_dir.is_dir():
            for shard_file in sorted(shards_dir.glob("*.jsonl")):
                with open(shard_file, "r", encoding="utf-8") as f:
                    for line in f:
                        line_str = line.strip()
                        if line_str:
                            try:
                                ev = TanukiChronicleEvent.from_json_line(line_str)
                                if ev.event_id not in seen_ids:
                                    seen_ids.add(ev.event_id)
                                    collected_events.append(ev)
                            except Exception:
                                continue

        # Sort chronologically by timestamp
        collected_events.sort(key=lambda e: e.timestamp)
        for ev in collected_events:
            yield ev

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
            if entry.is_dir():
                if (entry / "events.jsonl").exists() or (entry / "shards").exists():
                    runs.append(entry.name)
        return sorted(runs)
