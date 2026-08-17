"""
Storage backends for TANUKI Chronicle.
"""

from __future__ import annotations
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from ..models import (
    TanukiChronicleEvent,
    ExecutionTrace,
    EventType,
    HypothesisBranch,
    BranchStatus,
    ReplaySession,
    BranchMergeRecord,
)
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

    # Branch Operations
    def create_branch(self, branch: HypothesisBranch) -> None:
        self.jsonl.create_branch(branch)
        self.sqlite.create_branch(branch)

    def update_branch(self, branch: HypothesisBranch) -> None:
        self.jsonl.update_branch(branch)
        self.sqlite.update_branch(branch)

    def get_branch(self, branch_id: str) -> Optional[HypothesisBranch]:
        return self.sqlite.get_branch(branch_id)

    def list_branches(
        self,
        run_id: Optional[str] = None,
        status: Optional[Union[BranchStatus, str]] = None,
    ) -> List[HypothesisBranch]:
        return self.sqlite.list_branches(run_id=run_id, status=status)

    # Replay Operations
    def create_replay_session(self, session: ReplaySession) -> None:
        self.jsonl.create_replay_session(session)
        self.sqlite.create_replay_session(session)

    def update_replay_session(self, session: ReplaySession) -> None:
        self.jsonl.update_replay_session(session)
        self.sqlite.update_replay_session(session)

    def get_replay_session(self, session_id: str) -> Optional[ReplaySession]:
        return self.sqlite.get_replay_session(session_id)

    # Merge Operations
    def record_branch_merge(self, merge_record: BranchMergeRecord) -> None:
        self.jsonl.record_branch_merge(merge_record)
        self.sqlite.record_branch_merge(merge_record)

    def list_branch_merges(self, run_id: Optional[str] = None) -> List[BranchMergeRecord]:
        return self.sqlite.list_branch_merges(run_id=run_id)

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
