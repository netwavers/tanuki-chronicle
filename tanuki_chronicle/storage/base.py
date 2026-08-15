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

    def close(self) -> None:
        """Clean up resources or file handles if necessary."""
        pass
