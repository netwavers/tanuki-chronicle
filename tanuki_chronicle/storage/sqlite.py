"""
SQLite Storage Backend for TANUKI Chronicle.

Provides relational indexing, transactional ACID persistence, and fast
graph/lineage querying capabilities for Chronicle events.
"""

from __future__ import annotations
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Union

from ..models import TanukiChronicleEvent, ExecutionTrace, EventType, EventStatus
from .base import StorageBackend


class SqliteStorageBackend(StorageBackend):
    """
    SQLite-backed event store.
    
    Provides rich indexing on run_id, stage_id, agent_id, and relational
    joins across parent-child events and input/output artifacts.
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
        events = self.get_events(run_id=run_id)
        root_event_id = events[0].event_id if events else None
        return ExecutionTrace(run_id=run_id, root_event_id=root_event_id, events=events)

    def list_runs(self) -> List[str]:
        """List distinct run IDs in database."""
        conn = self._get_connection()
        try:
            cursor = conn.execute("SELECT run_id FROM events GROUP BY run_id ORDER BY MIN(timestamp) ASC")
            return [row["run_id"] for row in cursor.fetchall()]
        finally:
            conn.close()
