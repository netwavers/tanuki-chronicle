"""
Base storage interfaces for TANUKI Chronicle.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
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


class StorageBackend(ABC):
    """Abstract interface for Chronicle event & world tree storage backends."""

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

    # Branch Management Operations
    @abstractmethod
    def create_branch(self, branch: HypothesisBranch) -> None:
        """Persist a new hypothesis branch."""
        pass

    @abstractmethod
    def update_branch(self, branch: HypothesisBranch) -> None:
        """Update an existing branch record."""
        pass

    @abstractmethod
    def get_branch(self, branch_id: str) -> Optional[HypothesisBranch]:
        """Retrieve a hypothesis branch by ID."""
        pass

    @abstractmethod
    def list_branches(
        self,
        run_id: Optional[str] = None,
        status: Optional[Union[BranchStatus, str]] = None,
    ) -> List[HypothesisBranch]:
        """List hypothesis branches matching filters."""
        pass

    # Replay Session Operations
    @abstractmethod
    def create_replay_session(self, session: ReplaySession) -> None:
        """Persist a new replay session."""
        pass

    @abstractmethod
    def update_replay_session(self, session: ReplaySession) -> None:
        """Update an existing replay session."""
        pass

    @abstractmethod
    def get_replay_session(self, session_id: str) -> Optional[ReplaySession]:
        """Retrieve a replay session by ID."""
        pass

    # Branch Merge History Operations
    @abstractmethod
    def record_branch_merge(self, merge_record: BranchMergeRecord) -> None:
        """Record a branch merge operation."""
        pass

    @abstractmethod
    def list_branch_merges(self, run_id: Optional[str] = None) -> List[BranchMergeRecord]:
        """List recorded branch merges."""
        pass

    def close(self) -> None:
        """Clean up resources or file handles if necessary."""
        pass
