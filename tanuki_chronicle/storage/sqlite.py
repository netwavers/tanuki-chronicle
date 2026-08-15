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
        self._tree_cache: Dict[str, Dict[str, Any]] = {}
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
            for ev in events:
                self._tree_cache.pop(ev.run_id, None)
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

    def get_run_summaries(self) -> List[Dict[str, Any]]:
        """Fast indexed retrieval of run summaries from SQLite."""
        conn = self._get_connection()
        try:
            cursor = conn.execute("""
                SELECT 
                    run_id,
                    COUNT(*) as event_count,
                    MIN(timestamp) as start_time,
                    MAX(timestamp) as end_time,
                    (SELECT status FROM events e2 WHERE e2.run_id = events.run_id ORDER BY timestamp DESC LIMIT 1) as latest_status,
                    (SELECT metadata_json FROM events e3 WHERE e3.run_id = events.run_id AND e3.event_type = 'task_init' LIMIT 1) as init_meta
                FROM events
                GROUP BY run_id
                ORDER BY MIN(timestamp) DESC
            """)
            summaries = []
            for row in cursor.fetchall():
                run_id = row["run_id"]
                title = None
                init_meta_str = row["init_meta"]
                if init_meta_str:
                    try:
                        meta = json.loads(init_meta_str)
                        title = meta.get("title")
                    except Exception:
                        pass

                cur_meta = conn.execute("SELECT DISTINCT stage_id, agent_id, agent_name FROM events WHERE run_id = ?", (run_id,))
                stages_set = set()
                agents_map = {}
                for r in cur_meta.fetchall():
                    stages_set.add(r["stage_id"])
                    agents_map[r["agent_id"]] = r["agent_name"] or r["agent_id"]

                agents_list = [{"agent_id": aid, "agent_name": aname} for aid, aname in agents_map.items()]
                summaries.append({
                    "run_id": run_id,
                    "title": title or f"Run {run_id}",
                    "event_count": row["event_count"],
                    "start_time": row["start_time"],
                    "end_time": row["end_time"],
                    "status": row["latest_status"] or "success",
                    "stages": sorted(list(stages_set), key=lambda x: str(x)),
                    "agents": agents_list,
                })
            return summaries
        finally:
            conn.close()

    def get_tree(self, run_id: str) -> Dict[str, Any]:
        """Fast indexed DAG graph extraction for a run."""
        with self._lock:
            if run_id in self._tree_cache:
                return self._tree_cache[run_id]

        conn = self._get_connection()
        try:
            cursor = conn.execute("""
                SELECT event_id, stage_id, agent_id, agent_name, event_type, timestamp, status, tool_name, tool_call_json, world_tree_json, metadata_json
                FROM events WHERE run_id = ? ORDER BY timestamp ASC
            """, (run_id,))
            rows = cursor.fetchall()
            if not rows:
                return {
                    "run_id": run_id,
                    "event_count": 0,
                    "root_event_id": None,
                    "nodes": [],
                    "edges": [],
                    "artifacts": [],
                    "stages": [],
                    "summary": {
                        "total_events": 0,
                        "total_nodes": 0,
                        "total_edges": 0,
                        "total_artifacts": 0,
                        "roots": [],
                        "leaves": [],
                        "start_time": None,
                        "end_time": None,
                    },
                }

            # Fetch parent relationships
            p_cursor = conn.execute("""
                SELECT ep.event_id, ep.parent_event_id
                FROM event_parents ep
                JOIN events e ON ep.event_id = e.event_id
                WHERE e.run_id = ?
            """, (run_id,))
            parents_map: Dict[str, List[str]] = {}
            for r in p_cursor.fetchall():
                eid, pid = r[0], r[1]
                if eid in parents_map:
                    parents_map[eid].append(pid)
                else:
                    parents_map[eid] = [pid]

            # Fetch artifact relationships
            a_cursor = conn.execute("""
                SELECT ea.event_id, ea.artifact_id, ea.direction
                FROM event_artifacts ea
                JOIN events e ON ea.event_id = e.event_id
                WHERE e.run_id = ?
            """, (run_id,))
            in_arts_map: Dict[str, List[str]] = {}
            out_arts_map: Dict[str, List[str]] = {}
            for r in a_cursor.fetchall():
                eid, aid, direction = r[0], r[1], r[2]
                if direction == "input":
                    if eid in in_arts_map:
                        in_arts_map[eid].append(aid)
                    else:
                        in_arts_map[eid] = [aid]
                else:
                    if eid in out_arts_map:
                        out_arts_map[eid].append(aid)
                    else:
                        out_arts_map[eid] = [aid]

            nodes: List[Dict[str, Any]] = []
            edges: List[Dict[str, Any]] = []
            artifacts_map: Dict[str, Dict[str, Any]] = {}
            stages_map: Dict[str, Dict[str, Any]] = {}
            edge_ids: Set[str] = set()
            parent_ids_set: Set[str] = set()
            roots: List[str] = []

            for row in rows:
                eid = row[0]
                stage_id = row[1]
                agent_id = row[2]
                agent_name = row[3] or agent_id
                event_type = row[4]
                timestamp = row[5]
                status = row[6]
                tool_name = row[7]

                pids = parents_map.get(eid, [])
                in_arts = in_arts_map.get(eid, [])
                out_arts = out_arts_map.get(eid, [])

                label = tool_name or event_type
                st_key = str(stage_id)

                if not pids:
                    roots.append(eid)
                for pid in pids:
                    parent_ids_set.add(pid)
                    edge_id = f"{pid}->{eid}"
                    if edge_id not in edge_ids:
                        edge_ids.add(edge_id)
                        edges.append({"id": edge_id, "source": pid, "target": eid, "type": "causal"})

                # Track stages
                if st_key not in stages_map:
                    stages_map[st_key] = {
                        "stage_id": stage_id,
                        "event_count": 0,
                        "agents": set(),
                        "tool_calls": 0,
                        "artifacts_created": 0,
                        "failures": 0,
                        "start_time": timestamp,
                        "end_time": timestamp,
                    }
                st_data = stages_map[st_key]
                st_data["event_count"] += 1
                st_data["agents"].add(agent_name)
                if event_type == "tool_call_completed":
                    st_data["tool_calls"] += 1
                elif event_type == "artifact_created":
                    st_data["artifacts_created"] += 1
                if status == "failure" or event_type == "failure_captured":
                    st_data["failures"] += 1
                st_data["end_time"] = timestamp

                # Parse optional JSON fields only if present
                tool_call_data = json.loads(row[8]) if row[8] else None
                world_tree_data = json.loads(row[9]) if row[9] else None
                metadata_data = json.loads(row[10]) if row[10] else {}

                # Track artifacts
                for aid in out_arts:
                    art_name = metadata_data.get("artifact_name", aid.split("/")[-1])
                    content_hash = metadata_data.get("content_hash", aid.split("/")[-1])
                    mime_type = metadata_data.get("mime_type", "text/markdown")
                    if aid not in artifacts_map:
                        artifacts_map[aid] = {
                            "artifact_id": aid,
                            "name": art_name,
                            "content_hash": content_hash,
                            "mime_type": mime_type,
                            "created_by_event_id": eid,
                            "stage_id": stage_id,
                            "created_at": timestamp,
                        }
                    edge_id = f"{eid}->{aid}"
                    if edge_id not in edge_ids:
                        edge_ids.add(edge_id)
                        edges.append({"id": edge_id, "source": eid, "target": aid, "type": "artifact_output"})

                for aid in in_arts:
                    edge_id = f"{aid}->{eid}"
                    if edge_id not in edge_ids:
                        edge_ids.add(edge_id)
                        edges.append({"id": edge_id, "source": aid, "target": eid, "type": "artifact_input"})

                nodes.append({
                    "id": eid,
                    "node_type": "event",
                    "event_type": event_type,
                    "label": label,
                    "stage_id": stage_id,
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "status": status,
                    "timestamp": timestamp,
                    "parent_event_ids": pids,
                    "input_artifact_ids": in_arts,
                    "output_artifact_ids": out_arts,
                    "tool_call": tool_call_data,
                    "world_tree": world_tree_data,
                    "metadata": metadata_data,
                })

            # Append artifact nodes
            for aid, ainfo in artifacts_map.items():
                nodes.append({
                    "id": aid,
                    "node_type": "artifact",
                    "event_type": "artifact",
                    "label": ainfo.get("name", aid.split("/")[-1]),
                    "stage_id": ainfo.get("stage_id", 1),
                    "agent_id": "cas",
                    "agent_name": "CAS Store",
                    "status": "success",
                    "timestamp": ainfo.get("created_at", ""),
                    "artifact_info": ainfo,
                })

            leaves = [n["id"] for n in nodes if n["node_type"] == "event" and n["id"] not in parent_ids_set]

            stage_summaries = []
            for s_data in stages_map.values():
                s_data["agents"] = sorted(list(s_data["agents"]))
                stage_summaries.append(s_data)

            result = {
                "run_id": run_id,
                "event_count": len(rows),
                "root_event_id": roots[0] if roots else None,
                "nodes": nodes,
                "edges": edges,
                "artifacts": list(artifacts_map.values()),
                "stages": stage_summaries,
                "summary": {
                    "total_events": len(rows),
                    "total_nodes": len(nodes),
                    "total_edges": len(edges),
                    "total_artifacts": len(artifacts_map),
                    "roots": roots,
                    "leaves": leaves,
                    "start_time": nodes[0]["timestamp"] if nodes else None,
                    "end_time": nodes[-1]["timestamp"] if nodes else None,
                },
            }
            with self._lock:
                self._tree_cache[run_id] = result
            return result
        finally:
            conn.close()




