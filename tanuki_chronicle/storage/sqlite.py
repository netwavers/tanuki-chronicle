"""
SQLite Storage Backend for TANUKI Chronicle.

Provides relational indexing, transactional ACID persistence, and fast
graph/lineage querying capabilities for Chronicle events and Hypothesis World Tree.
"""

from __future__ import annotations
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Union

from ..models import (
    TanukiChronicleEvent,
    ExecutionTrace,
    EventType,
    EventStatus,
    HypothesisBranch,
    BranchStatus,
    ReplaySession,
    BranchMergeRecord,
)
from .base import StorageBackend


class SqliteStorageBackend(StorageBackend):
    """
    SQLite-backed event and branch store.
    
    Provides rich indexing on run_id, stage_id, agent_id, and relational
    joins across parent-child events, input/output artifacts, and hypothesis branches.
    """

    def __init__(self, db_path: Union[str, Path] = ".chronicle/chronicle.db"):
        self.db_path_str = str(db_path)
        if self.db_path_str != ":memory:":
            path = Path(db_path).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db_path = path
        else:
            self.db_path = None
        
        self._lock = threading.Lock()
        self._trace_cache: Dict[str, ExecutionTrace] = {}
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path_str, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.executescript("""
                    CREATE TABLE IF NOT EXISTS events (
                        event_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL,
                        stage_id TEXT NOT NULL,
                        agent_id TEXT NOT NULL,
                        agent_name TEXT,
                        event_type TEXT NOT NULL,
                        timestamp TEXT NOT NULL,
                        status TEXT NOT NULL,
                        tool_name TEXT,
                        tool_call_json TEXT,
                        world_tree_json TEXT,
                        metadata_json TEXT,
                        raw_json TEXT NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_events_run_id ON events(run_id);
                    CREATE INDEX IF NOT EXISTS idx_events_stage_id ON events(stage_id);
                    CREATE INDEX IF NOT EXISTS idx_events_agent_id ON events(agent_id);
                    CREATE INDEX IF NOT EXISTS idx_events_event_type ON events(event_type);
                    CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);
                    CREATE INDEX IF NOT EXISTS idx_events_status ON events(status);

                    CREATE TABLE IF NOT EXISTS event_parents (
                        event_id TEXT NOT NULL,
                        parent_event_id TEXT NOT NULL,
                        PRIMARY KEY (event_id, parent_event_id),
                        FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE
                    );
                    CREATE INDEX IF NOT EXISTS idx_parent_event_id ON event_parents(parent_event_id);

                    CREATE TABLE IF NOT EXISTS event_artifacts (
                        event_id TEXT NOT NULL,
                        artifact_id TEXT NOT NULL,
                        direction TEXT NOT NULL, -- 'input' or 'output'
                        PRIMARY KEY (event_id, artifact_id, direction),
                        FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE
                    );
                    CREATE INDEX IF NOT EXISTS idx_artifact_id ON event_artifacts(artifact_id);

                    -- Hypothesis Branches
                    CREATE TABLE IF NOT EXISTS hypothesis_branches (
                        branch_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL,
                        parent_branch_id TEXT,
                        fork_point_event_id TEXT NOT NULL,
                        fork_point_timestamp TEXT NOT NULL,
                        hypothesis_label TEXT NOT NULL,
                        hypothesis_details TEXT,
                        causal_diff_json TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'active',
                        falsification_evidence TEXT,
                        head_event_id TEXT,
                        merkle_root_hash TEXT,
                        created_by_agent_id TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        metadata_json TEXT,
                        raw_json TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_branches_run_id ON hypothesis_branches(run_id);
                    CREATE INDEX IF NOT EXISTS idx_branches_parent_id ON hypothesis_branches(parent_branch_id);
                    CREATE INDEX IF NOT EXISTS idx_branches_status ON hypothesis_branches(status);

                    -- Replay Sessions
                    CREATE TABLE IF NOT EXISTS replay_sessions (
                        replay_session_id TEXT PRIMARY KEY,
                        source_run_id TEXT NOT NULL,
                        source_branch_id TEXT NOT NULL,
                        start_event_id TEXT NOT NULL,
                        target_event_id TEXT,
                        current_event_id TEXT NOT NULL,
                        mode TEXT NOT NULL,
                        step_delay_ms REAL DEFAULT 500.0,
                        status TEXT NOT NULL DEFAULT 'initialized',
                        created_at TEXT NOT NULL,
                        raw_json TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_replay_run_id ON replay_sessions(source_run_id);

                    -- Branch Merges
                    CREATE TABLE IF NOT EXISTS branch_merges (
                        merge_id TEXT PRIMARY KEY,
                        source_branch_id TEXT NOT NULL,
                        target_branch_id TEXT NOT NULL,
                        merge_event_id TEXT NOT NULL,
                        strategy TEXT NOT NULL,
                        rationale TEXT NOT NULL,
                        reviewed_by_agent_id TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        raw_json TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_merges_source ON branch_merges(source_branch_id);
                    CREATE INDEX IF NOT EXISTS idx_merges_target ON branch_merges(target_branch_id);
                    """)
            finally:
                conn.close()

    def append_event(self, event: TanukiChronicleEvent) -> None:
        """Persist a single event into SQLite."""
        self.append_events([event])

    def append_events(self, events: List[TanukiChronicleEvent]) -> None:
        """Persist multiple events atomically inside a single transaction."""
        if not events:
            return

        with self._lock:
            for ev in events:
                self._trace_cache.pop(ev.run_id, None)
            conn = self._get_connection()
            try:
                with conn:
                    for ev in events:
                        tool_name = ev.tool_call.tool_name if ev.tool_call else None
                        tool_call_json = ev.tool_call.model_dump_json() if ev.tool_call else None
                        world_tree_json = ev.world_tree.model_dump_json() if ev.world_tree else None
                        metadata_json = json.dumps(ev.metadata)
                        raw_json = ev.to_json_line()

                        conn.execute(
                            """
                            INSERT OR REPLACE INTO events (
                                event_id, run_id, stage_id, agent_id, agent_name,
                                event_type, timestamp, status, tool_name,
                                tool_call_json, world_tree_json, metadata_json, raw_json
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                ev.event_id,
                                ev.run_id,
                                str(ev.stage_id),
                                ev.agent_id,
                                ev.agent_name,
                                ev.event_type.value,
                                ev.timestamp,
                                ev.status.value,
                                tool_name,
                                tool_call_json,
                                world_tree_json,
                                metadata_json,
                                raw_json,
                            ),
                        )

                        # Insert parent relationships
                        for pid in ev.parent_event_ids:
                            conn.execute(
                                "INSERT OR IGNORE INTO event_parents (event_id, parent_event_id) VALUES (?, ?)",
                                (ev.event_id, pid),
                            )

                        # Insert artifact relationships
                        for aid in ev.input_artifact_ids:
                            conn.execute(
                                "INSERT OR IGNORE INTO event_artifacts (event_id, artifact_id, direction) VALUES (?, ?, 'input')",
                                (ev.event_id, aid),
                            )
                        for aid in ev.output_artifact_ids:
                            conn.execute(
                                "INSERT OR IGNORE INTO event_artifacts (event_id, artifact_id, direction) VALUES (?, ?, 'output')",
                                (ev.event_id, aid),
                            )

                        # Update branch head if branch_id is present
                        if ev.world_tree and ev.world_tree.branch_id:
                            conn.execute(
                                """
                                UPDATE hypothesis_branches 
                                SET head_event_id = ?, updated_at = ?
                                WHERE branch_id = ?
                                """,
                                (ev.event_id, ev.timestamp, ev.world_tree.branch_id),
                            )
            finally:
                conn.close()

    def get_event(self, event_id: str) -> Optional[TanukiChronicleEvent]:
        """Retrieve a single event by ID."""
        conn = self._get_connection()
        try:
            cursor = conn.execute("SELECT raw_json FROM events WHERE event_id = ?", (event_id,))
            row = cursor.fetchone()
            if row:
                return TanukiChronicleEvent.from_json_line(row["raw_json"])
            return None
        finally:
            conn.close()

    def get_events(
        self,
        run_id: Optional[str] = None,
        stage_id: Optional[Union[str, int]] = None,
        agent_id: Optional[str] = None,
        event_type: Optional[Union[EventType, str]] = None,
        limit: Optional[int] = None,
    ) -> List[TanukiChronicleEvent]:
        """Retrieve filtered events."""
        clauses = []
        params: List[Any] = []

        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if stage_id is not None:
            clauses.append("stage_id = ?")
            params.append(str(stage_id))
        if agent_id is not None:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        if event_type is not None:
            val = event_type.value if isinstance(event_type, EventType) else event_type
            clauses.append("event_type = ?")
            params.append(val)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        limit_sql = f"LIMIT {int(limit)}" if limit is not None else ""
        query = f"SELECT raw_json FROM events {where_sql} ORDER BY timestamp ASC {limit_sql}"

        conn = self._get_connection()
        try:
            cursor = conn.execute(query, params)
            return [TanukiChronicleEvent.from_json_line(row["raw_json"]) for row in cursor.fetchall()]
        finally:
            conn.close()

    def get_trace(self, run_id: str) -> ExecutionTrace:
        """Construct full ExecutionTrace for a run."""
        with self._lock:
            if run_id in self._trace_cache:
                return self._trace_cache[run_id]
        events = self.get_events(run_id=run_id)
        root_event_id = events[0].event_id if events else None
        trace = ExecutionTrace(run_id=run_id, root_event_id=root_event_id, events=events)
        with self._lock:
            self._trace_cache[run_id] = trace
        return trace

    def list_runs(self) -> List[str]:
        """List distinct run IDs in database."""
        conn = self._get_connection()
        try:
            cursor = conn.execute("SELECT run_id FROM events GROUP BY run_id ORDER BY MIN(timestamp) ASC")
            return [row["run_id"] for row in cursor.fetchall()]
        finally:
            conn.close()

    # Branch Management Methods
    def create_branch(self, branch: HypothesisBranch) -> None:
        """Persist a new hypothesis branch."""
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    causal_diff_json = branch.causal_diff.model_dump_json()
                    metadata_json = json.dumps(branch.metadata)
                    raw_json = branch.model_dump_json()
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO hypothesis_branches (
                            branch_id, run_id, parent_branch_id, fork_point_event_id,
                            fork_point_timestamp, hypothesis_label, hypothesis_details,
                            causal_diff_json, status, falsification_evidence, head_event_id,
                            merkle_root_hash, created_by_agent_id, created_at, updated_at,
                            metadata_json, raw_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            branch.branch_id,
                            branch.run_id,
                            branch.parent_branch_id,
                            branch.fork_point_event_id,
                            branch.fork_point_timestamp,
                            branch.hypothesis_label,
                            branch.hypothesis_details,
                            causal_diff_json,
                            branch.status.value,
                            branch.falsification_evidence,
                            branch.head_event_id,
                            branch.merkle_root_hash,
                            branch.created_by_agent_id,
                            branch.created_at,
                            branch.updated_at,
                            metadata_json,
                            raw_json,
                        ),
                    )
            finally:
                conn.close()

    def update_branch(self, branch: HypothesisBranch) -> None:
        """Update an existing branch record."""
        self.create_branch(branch)

    def get_branch(self, branch_id: str) -> Optional[HypothesisBranch]:
        """Retrieve a hypothesis branch by ID."""
        conn = self._get_connection()
        try:
            cursor = conn.execute(
                "SELECT raw_json FROM hypothesis_branches WHERE branch_id = ?", (branch_id,)
            )
            row = cursor.fetchone()
            if row:
                return HypothesisBranch.model_validate_json(row["raw_json"])
            return None
        finally:
            conn.close()

    def list_branches(
        self,
        run_id: Optional[str] = None,
        status: Optional[Union[BranchStatus, str]] = None,
    ) -> List[HypothesisBranch]:
        """List hypothesis branches matching filters."""
        clauses = []
        params: List[Any] = []

        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if status is not None:
            st_val = status.value if isinstance(status, BranchStatus) else status
            clauses.append("status = ?")
            params.append(st_val)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT raw_json FROM hypothesis_branches {where_sql} ORDER BY created_at ASC"

        conn = self._get_connection()
        try:
            cursor = conn.execute(query, params)
            return [HypothesisBranch.model_validate_json(row["raw_json"]) for row in cursor.fetchall()]
        finally:
            conn.close()

    # Replay Session Methods
    def create_replay_session(self, session: ReplaySession) -> None:
        """Persist a new replay session."""
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    raw_json = session.model_dump_json()
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO replay_sessions (
                            replay_session_id, source_run_id, source_branch_id,
                            start_event_id, target_event_id, current_event_id,
                            mode, step_delay_ms, status, created_at, raw_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            session.replay_session_id,
                            session.source_run_id,
                            session.source_branch_id,
                            session.start_event_id,
                            session.target_event_id,
                            session.current_event_id,
                            session.mode.value,
                            session.step_delay_ms,
                            session.status.value,
                            session.created_at,
                            raw_json,
                        ),
                    )
            finally:
                conn.close()

    def update_replay_session(self, session: ReplaySession) -> None:
        """Update an existing replay session."""
        self.create_replay_session(session)

    def get_replay_session(self, session_id: str) -> Optional[ReplaySession]:
        """Retrieve a replay session by ID."""
        conn = self._get_connection()
        try:
            cursor = conn.execute(
                "SELECT raw_json FROM replay_sessions WHERE replay_session_id = ?", (session_id,)
            )
            row = cursor.fetchone()
            if row:
                return ReplaySession.model_validate_json(row["raw_json"])
            return None
        finally:
            conn.close()

    # Branch Merge Methods
    def record_branch_merge(self, merge_record: BranchMergeRecord) -> None:
        """Record a branch merge operation."""
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    raw_json = merge_record.model_dump_json()
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO branch_merges (
                            merge_id, source_branch_id, target_branch_id,
                            merge_event_id, strategy, rationale,
                            reviewed_by_agent_id, created_at, raw_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            merge_record.merge_id,
                            merge_record.source_branch_id,
                            merge_record.target_branch_id,
                            merge_record.merge_event_id,
                            merge_record.strategy,
                            merge_record.rationale,
                            merge_record.reviewed_by_agent_id,
                            merge_record.created_at,
                            raw_json,
                        ),
                    )
            finally:
                conn.close()

    def list_branch_merges(self, run_id: Optional[str] = None) -> List[BranchMergeRecord]:
        """List recorded branch merges."""
        conn = self._get_connection()
        try:
            cursor = conn.execute("SELECT raw_json FROM branch_merges ORDER BY created_at ASC")
            return [BranchMergeRecord.model_validate_json(row["raw_json"]) for row in cursor.fetchall()]
        finally:
            conn.close()
