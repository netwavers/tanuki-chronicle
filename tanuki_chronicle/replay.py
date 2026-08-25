"""
Deterministic & Live Replay Engine for TANUKI Chronicle.

Provides step-by-step playback, Virtual Deterministic replay using CAS caches,
and Live Divergence fork replay across hypothesis worldlines.
"""

from __future__ import annotations
from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional, Tuple, Union
import uuid

from .branch import BranchManager
from .cas import CASStore
from .models import (
    EventStatus,
    EventType,
    ExecutionTrace,
    ReplayMode,
    ReplaySession,
    ReplayStatus,
    TanukiChronicleEvent,
)
from .storage import StorageBackend


class ReplayEngine:
    """
    Controls virtual and live replay of Chronicle execution traces.
    """

    def __init__(
        self,
        storage: StorageBackend,
        cas: Optional[CASStore] = None,
        branch_manager: Optional[BranchManager] = None,
    ):
        self.storage = storage
        self.cas = cas or CASStore()
        self.branch_manager = branch_manager or BranchManager(storage, self.cas)

    def start_session(
        self,
        source_run_id: str,
        source_branch_id: str = "main",
        start_event_id: Optional[str] = None,
        target_event_id: Optional[str] = None,
        mode: Union[ReplayMode, str] = ReplayMode.VIRTUAL_DETERMINISTIC,
        step_delay_ms: float = 500.0,
    ) -> ReplaySession:
        """
        Initialize and persist a new replay session.
        """
        replay_mode = mode if isinstance(mode, ReplayMode) else ReplayMode(mode)

        # Retrieve history for the specified branch
        history = self.branch_manager.get_branch_history(
            branch_id=source_branch_id,
            run_id=source_run_id,
            include_ancestors=True,
        )

        if not history:
            trace = self.storage.get_trace(source_run_id)
            history = trace.topological_sort()

        if not history:
            raise ValueError(f"No events found for run '{source_run_id}' and branch '{source_branch_id}'.")

        actual_start_id = start_event_id or history[0].event_id
        actual_target_id = target_event_id or history[-1].event_id

        # Verify start_event_id is in history
        history_ids = [e.event_id for e in history]
        if actual_start_id not in history_ids:
            actual_start_id = history_ids[0]
        if actual_target_id not in history_ids:
            actual_target_id = history_ids[-1]

        now_iso = datetime.now(timezone.utc).isoformat()
        session_id = f"replay_{uuid.uuid4().hex[:12]}"

        session = ReplaySession(
            replay_session_id=session_id,
            source_run_id=source_run_id,
            source_branch_id=source_branch_id,
            start_event_id=actual_start_id,
            target_event_id=actual_target_id,
            current_event_id=actual_start_id,
            mode=replay_mode,
            step_delay_ms=step_delay_ms,
            status=ReplayStatus.INITIALIZED,
            created_at=now_iso,
        )

        self.storage.create_replay_session(session)
        return session

    def get_session(self, session_id: str) -> Optional[ReplaySession]:
        """Lookup replay session by ID."""
        return self.storage.get_replay_session(session_id)

    def get_timeline(self, session_id: str) -> List[TanukiChronicleEvent]:
        """
        Get ordered list of events in replay session from start to target.
        """
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Replay session '{session_id}' not found.")

        history = self.branch_manager.get_branch_history(
            branch_id=session.source_branch_id,
            run_id=session.source_run_id,
            include_ancestors=True,
        )

        if not history:
            trace = self.storage.get_trace(session.source_run_id)
            history = trace.topological_sort()

        # Find slice between start_event_id and target_event_id
        start_idx = 0
        target_idx = len(history) - 1

        for i, ev in enumerate(history):
            if ev.event_id == session.start_event_id:
                start_idx = i
            if session.target_event_id and ev.event_id == session.target_event_id:
                target_idx = i

        if start_idx <= target_idx:
            return history[start_idx : target_idx + 1]
        else:
            return history[target_idx : start_idx + 1]

    def step(self, session_id: str) -> Tuple[Optional[TanukiChronicleEvent], ReplaySession]:
        """
        Advance replay cursor by one step and return (current_event, session).
        In Virtual Deterministic mode, resolves artifact content from CAS without side effects.
        """
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Replay session '{session_id}' not found.")

        timeline = self.get_timeline(session_id)
        if not timeline:
            session.status = ReplayStatus.COMPLETED
            self.storage.update_replay_session(session)
            return None, session

        timeline_ids = [e.event_id for e in timeline]

        try:
            curr_idx = timeline_ids.index(session.current_event_id)
        except ValueError:
            curr_idx = 0

        # If at initialization, replay first event
        if session.status == ReplayStatus.INITIALIZED:
            session.status = ReplayStatus.PLAYING
            target_event = timeline[curr_idx]
        elif curr_idx + 1 < len(timeline):
            curr_idx += 1
            session.current_event_id = timeline_ids[curr_idx]
            session.status = ReplayStatus.PLAYING
            target_event = timeline[curr_idx]
        else:
            # Reached end
            session.status = ReplayStatus.COMPLETED
            target_event = timeline[curr_idx]

        if curr_idx == len(timeline) - 1:
            session.status = ReplayStatus.COMPLETED

        self.storage.update_replay_session(session)
        return target_event, session

    def pause(self, session_id: str) -> ReplaySession:
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Replay session '{session_id}' not found.")
        session.status = ReplayStatus.PAUSED
        self.storage.update_replay_session(session)
        return session

    def resume(self, session_id: str) -> ReplaySession:
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Replay session '{session_id}' not found.")
        session.status = ReplayStatus.PLAYING
        self.storage.update_replay_session(session)
        return session

    def reset(self, session_id: str) -> ReplaySession:
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Replay session '{session_id}' not found.")
        session.current_event_id = session.start_event_id
        session.status = ReplayStatus.INITIALIZED
        self.storage.update_replay_session(session)
        return session

    def replay_from_node(
        self,
        event_id: str,
    ) -> Dict[str, Any]:
        """
        Replay state and retrieved artifacts from an LCA event node without external I/O.
        Returns dictionary containing event info, output artifacts, and deserialized payloads.
        """
        event = self.storage.get_event(event_id)
        if not event:
            raise ValueError(f"Event '{event_id}' not found in storage.")

        result: Dict[str, Any] = {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "status": event.status,
            "artifacts": {},
            "raw_payload": None,
        }

        # Resolve output artifacts from CAS
        for art_id in event.output_artifact_ids:
            if self.cas.exists(art_id):
                text_content = self.cas.retrieve_text(art_id)
                result["artifacts"][art_id] = text_content
                if result["raw_payload"] is None:
                    try:
                        result["raw_payload"] = json.loads(text_content)
                    except Exception:
                        result["raw_payload"] = text_content

        # Resolve input artifacts from CAS if not yet resolved
        if not result["artifacts"]:
            for art_id in event.input_artifact_ids:
                if self.cas.exists(art_id):
                    text_content = self.cas.retrieve_text(art_id)
                    result["artifacts"][art_id] = text_content
                    if result["raw_payload"] is None:
                        try:
                            result["raw_payload"] = json.loads(text_content)
                        except Exception:
                            result["raw_payload"] = text_content

        return result

    def replay_run(
        self,
        run_id: str,
        branch_id: str = "main",
        target_event_id: Optional[str] = None,
    ) -> List[TanukiChronicleEvent]:
        """
        Deterministically replay a sequence of events up to target_event_id.
        """
        session = self.start_session(
            source_run_id=run_id,
            source_branch_id=branch_id,
            target_event_id=target_event_id,
            mode=ReplayMode.VIRTUAL_DETERMINISTIC,
        )
        timeline = self.get_timeline(session.replay_session_id)
        session.status = ReplayStatus.COMPLETED
        session.current_event_id = timeline[-1].event_id if timeline else session.start_event_id
        self.storage.update_replay_session(session)
        return timeline
