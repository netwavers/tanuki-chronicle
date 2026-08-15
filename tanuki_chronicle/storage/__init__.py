"""
Storage backends for TANUKI Chronicle.
"""

from __future__ import annotations
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from ..models import TanukiChronicleEvent, ExecutionTrace, EventType
from .base import StorageBackend
from .jsonl import JsonlStorageBackend
from .sqlite import SqliteStorageBackend


class DualStorageBackend(StorageBackend):
    """
    Dual storage backend that writes to both JSONL (immutable streaming log)
    and SQLite (rich indexed queries) simultaneously.
    """

    def __init__(
        self,
        jsonl_backend: Optional[JsonlStorageBackend] = None,
        sqlite_backend: Optional[SqliteStorageBackend] = None,
        jsonl_dir: Union[str, Path] = ".chronicle/runs",
        sqlite_path: Union[str, Path] = ".chronicle/chronicle.db",
    ):
        self.jsonl = jsonl_backend or JsonlStorageBackend(base_dir=jsonl_dir)
        self.sqlite = sqlite_backend or SqliteStorageBackend(db_path=sqlite_path)

    def append_event(self, event: TanukiChronicleEvent) -> None:
        self.jsonl.append_event(event)
        self.sqlite.append_event(event)

    def append_events(self, events: List[TanukiChronicleEvent]) -> None:
        self.jsonl.append_events(events)
        self.sqlite.append_events(events)

    def get_event(self, event_id: str) -> Optional[TanukiChronicleEvent]:
        # Fast indexed lookup via SQLite
        return self.sqlite.get_event(event_id)

    def get_events(
        self,
        run_id: Optional[str] = None,
        stage_id: Optional[Union[str, int]] = None,
        agent_id: Optional[str] = None,
        event_type: Optional[Union[EventType, str]] = None,
        limit: Optional[int] = None,
    ) -> List[TanukiChronicleEvent]:
        return self.sqlite.get_events(
            run_id=run_id, stage_id=stage_id, agent_id=agent_id, event_type=event_type, limit=limit
        )

    def get_trace(self, run_id: str) -> ExecutionTrace:
        return self.sqlite.get_trace(run_id)

    def list_runs(self) -> List[str]:
        return self.sqlite.list_runs()

    def get_run_summaries(self) -> List[Dict[str, Any]]:
        return self.sqlite.get_run_summaries()

    def get_tree(self, run_id: str) -> Dict[str, Any]:
        return self.sqlite.get_tree(run_id)

    def get_artifact_lineage(self, artifact_id: str, run_id: Optional[str] = None) -> Dict[str, Any]:
        return self.sqlite.get_artifact_lineage(artifact_id, run_id=run_id)

    def close(self) -> None:
        self.jsonl.close()
        self.sqlite.close()



def get_storage(
    backend_type: str = "jsonl",
    runs_dir: Union[str, Path] = ".chronicle/runs",
    db_path: Union[str, Path] = ".chronicle/chronicle.db",
) -> StorageBackend:
    """
    Factory helper to instantiate the appropriate storage backend.
    """
    backend_type = backend_type.lower()
    if backend_type == "jsonl":
        return JsonlStorageBackend(base_dir=runs_dir)
    elif backend_type == "sqlite":
        return SqliteStorageBackend(db_path=db_path)
    elif backend_type == "dual":
        return DualStorageBackend(jsonl_dir=runs_dir, sqlite_path=db_path)
    else:
        raise ValueError(f"Unknown storage backend type: {backend_type}. Choose 'jsonl', 'sqlite', or 'dual'.")


__all__ = [
    "StorageBackend",
    "JsonlStorageBackend",
    "SqliteStorageBackend",
    "DualStorageBackend",
    "get_storage",
]
