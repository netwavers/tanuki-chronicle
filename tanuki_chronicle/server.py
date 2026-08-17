"""
Zero-Dependency REST & SSE API Server for TANUKI Chronicle World Tree.

Serves the Web Dashboard, provides REST endpoints for branches, replay,
causal diffs, artifact retrieval, and SSE real-time event broadcasting.
"""

from __future__ import annotations
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import queue
import socketserver
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import urllib.parse

from .branch import BranchManager
from .cas import CASStore
from .models import (
    BranchNotFoundException,
    BranchStatus,
    CausalDiffRecord,
    CyclicCausalityException,
    EventStatus,
    EventType,
    ReplayMode,
)
from .replay import ReplayEngine
from .storage import StorageBackend, get_storage
from .trace import TraceAnalyzer

# Global SSE subscriber queues
_SSE_CLIENTS: Set[queue.Queue] = set()
_SSE_LOCK = threading.Lock()


def broadcast_sse(event_type: str, data: Dict[str, Any]) -> None:
    """Broadcast real-time message to all active SSE streaming clients."""
    payload = json.dumps({"event": event_type, "data": data, "timestamp": time.time()})
    msg = f"event: message\ndata: {payload}\n\n".encode("utf-8")
    with _SSE_LOCK:
        dead_clients = set()
        for q in _SSE_CLIENTS:
            try:
                q.put_nowait(msg)
            except Exception:
                dead_clients.add(q)
        _SSE_CLIENTS.difference_update(dead_clients)


class ChronicleAPIHandler(BaseHTTPRequestHandler):
    """
    HTTP Request Handler routing REST API endpoints and dashboard UI.
    """

    storage: StorageBackend = None  # Injected on server startup
    cas: CASStore = None
    branch_manager: BranchManager = None
    replay_engine: ReplayEngine = None

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy standard request logging in test/dev
        if os.environ.get("CHRONICLE_DEBUG") == "1":
            super().log_message(format, *args)

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, message: str, status: int = 400) -> None:
        self._send_json({"error": message, "status": status}, status=status)

    def _read_json_body(self) -> Dict[str, Any]:
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length == 0:
            return {}
        body = self.rfile.read(content_length).decode("utf-8")
        try:
            return json.loads(body)
        except Exception as e:
            raise ValueError(f"Invalid JSON payload: {e}")

    def do_OPTIONS(self) -> None:
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        query = urllib.parse.parse_qs(parsed_url.query)

        # 1. Health / Status
        if path in ("/api/health", "/api/status"):
            self._send_json({
                "status": "ok",
                "service": "tanuki-chronicle",
                "version": "0.2.0",
                "storage_backend": self.storage.__class__.__name__,
            })
            return

        # 2. Runs List
        if path == "/api/runs":
            runs = self.storage.list_runs()
            self._send_json({"runs": runs})
            return

        # 3. Execution Trace DAG
        if path == "/api/tree/trace":
            run_id = query.get("run_id", [None])[0]
            if not run_id:
                runs = self.storage.list_runs()
                run_id = runs[0] if runs else None

            if not run_id:
                self._send_json({"events": [], "branches": [], "stages": []})
                return

            analyzer = TraceAnalyzer.from_storage(self.storage, run_id)
            branches = self.branch_manager.list_branches(run_id=run_id)
            self._send_json({
                "run_id": run_id,
                "event_count": analyzer.event_count,
                "events": [e.model_dump() for e in analyzer.trace.topological_sort()],
                "dag": analyzer.trace.get_dag(),
                "artifact_lineage": analyzer.trace.get_artifact_lineage(),
                "stages": analyzer.get_stage_summaries(),
                "branches": [b.model_dump() for b in branches],
                "roots": [e.event_id for e in analyzer.get_roots()],
                "leaves": [e.event_id for e in analyzer.get_leaves()],
            })
            return

        # 4. Branches List
        if path == "/api/tree/branches":
            run_id = query.get("run_id", [None])[0]
            status_filter = query.get("status", [None])[0]
            branches = self.branch_manager.list_branches(run_id=run_id, status=status_filter)
            self._send_json({"branches": [b.model_dump() for b in branches]})
            return

        # 5. Branch Details or Causal Diff
        if path.startswith("/api/tree/branches/"):
            sub_path = path[len("/api/tree/branches/") :]
            # Check for diff: /api/tree/branches/{id}/diff/{other_id}
            if "/diff/" in sub_path:
                parts = sub_path.split("/diff/")
                branch_a_id = urllib.parse.unquote(parts[0])
                branch_b_id = urllib.parse.unquote(parts[1])
                run_id = query.get("run_id", [None])[0]
                try:
                    diff_res = self.branch_manager.get_causal_diff(branch_a_id, branch_b_id, run_id=run_id)
                    self._send_json(diff_res.model_dump())
                except Exception as e:
                    self._send_error(str(e), status=400)
                return

            # Single branch: /api/tree/branches/{id}
            branch_id = urllib.parse.unquote(sub_path)
            branch = self.branch_manager.get_branch(branch_id)
            if branch:
                self._send_json(branch.model_dump())
            else:
                self._send_error(f"Branch '{branch_id}' not found", status=404)
            return

        # 6. Replay Session Detail
        if path.startswith("/api/tree/replay/"):
            session_id = urllib.parse.unquote(path[len("/api/tree/replay/") :])
            session = self.replay_engine.get_session(session_id)
            if session:
                timeline = self.replay_engine.get_timeline(session_id)
                self._send_json({
                    "session": session.model_dump(),
                    "timeline": [e.model_dump() for e in timeline],
                })
            else:
                self._send_error(f"Replay session '{session_id}' not found", status=404)
            return

        # 7. CAS Artifact Retrieval
        if path.startswith("/api/artifacts/"):
            art_hash = urllib.parse.unquote(path[len("/api/artifacts/") :])
            try:
                text_content = self.cas.retrieve_text(art_hash)
                body = text_content.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)
                return
            except FileNotFoundError:
                self._send_error(f"Artifact hash '{art_hash}' not found in CAS store", status=404)
                return

        # 8. Server-Sent Events (SSE) Stream
        if path == "/api/tree/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            client_queue: queue.Queue = queue.Queue(maxsize=100)
            with _SSE_LOCK:
                _SSE_CLIENTS.add(client_queue)

            try:
                # Send initial handshake
                init_msg = f"event: connected\ndata: {json.dumps({'status': 'connected', 'timestamp': time.time()})}\n\n"
                self.wfile.write(init_msg.encode("utf-8"))
                self.wfile.flush()

                while True:
                    try:
                        msg = client_queue.get(timeout=20.0)
                        self.wfile.write(msg)
                        self.wfile.flush()
                    except queue.Empty:
                        # Keep-alive heartbeat
                        self.wfile.write(b": heartbeat\n\n")
                        self.wfile.flush()
            except (ConnectionResetError, BrokenPipeError, Exception):
                pass
            finally:
                with _SSE_LOCK:
                    _SSE_CLIENTS.discard(client_queue)
            return

        # 9. Dashboard UI Index
        if path in ("/", "/dashboard", "/index.html"):
            dashboard_file = Path(__file__).parent / "dashboard" / "index.html"
            if dashboard_file.exists():
                content = dashboard_file.read_bytes()
            else:
                content = b"<h1>TANUKI Chronicle Dashboard (Missing index.html)</h1>"

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        self._send_error(f"Endpoint '{path}' not found", status=404)

    def do_POST(self) -> None:
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path

        try:
            body = self._read_json_body()
        except ValueError as ve:
            self._send_error(str(ve), status=400)
            return

        # 1. Fork Branch: POST /api/tree/fork
        if path == "/api/tree/fork":
            run_id = body.get("run_id")
            source_event_id = body.get("source_event_id")
            hypothesis_label = body.get("hypothesis_label")
            hypothesis_details = body.get("hypothesis_details")
            causal_diff = body.get("causal_diff")
            agent_id = body.get("created_by_agent_id", "agent")

            if not source_event_id or not hypothesis_label:
                self._send_error("Missing required fields: 'source_event_id' and 'hypothesis_label'", status=400)
                return

            try:
                branch = self.branch_manager.fork_branch(
                    run_id=run_id or "default",
                    source_event_id=source_event_id,
                    hypothesis_label=hypothesis_label,
                    hypothesis_details=hypothesis_details,
                    causal_diff=causal_diff,
                    created_by_agent_id=agent_id,
                )
                broadcast_sse("branch_created", branch.model_dump())
                self._send_json(branch.model_dump(), status=201)
            except Exception as e:
                self._send_error(f"Fork failed: {e}", status=400)
            return

        # 2. Start Replay Session: POST /api/tree/replay
        if path == "/api/tree/replay":
            source_run_id = body.get("source_run_id")
            source_branch_id = body.get("source_branch_id", "main")
            start_event_id = body.get("start_event_id")
            target_event_id = body.get("target_event_id")
            mode = body.get("mode", ReplayMode.VIRTUAL_DETERMINISTIC)
            step_delay_ms = float(body.get("step_delay_ms", 500.0))

            if not source_run_id:
                runs = self.storage.list_runs()
                if runs:
                    source_run_id = runs[0]
                else:
                    self._send_error("No runs available in storage to replay.", status=400)
                    return

            try:
                session = self.replay_engine.start_session(
                    source_run_id=source_run_id,
                    source_branch_id=source_branch_id,
                    start_event_id=start_event_id,
                    target_event_id=target_event_id,
                    mode=mode,
                    step_delay_ms=step_delay_ms,
                )
                self._send_json(session.model_dump(), status=201)
            except Exception as e:
                self._send_error(f"Replay start failed: {e}", status=400)
            return

        # 3. Step Replay Session: POST /api/tree/replay/{session_id}/step
        if path.startswith("/api/tree/replay/") and path.endswith("/step"):
            session_id = urllib.parse.unquote(path[len("/api/tree/replay/") : -len("/step")])
            try:
                ev, session = self.replay_engine.step(session_id)
                res_data = {
                    "event": ev.model_dump() if ev else None,
                    "session": session.model_dump(),
                }
                broadcast_sse("replay_step", res_data)
                self._send_json(res_data)
            except Exception as e:
                self._send_error(f"Replay step error: {e}", status=400)
            return

        # 4. Falsify Branch: POST /api/tree/branches/{branch_id}/falsify
        if path.startswith("/api/tree/branches/") and path.endswith("/falsify"):
            branch_id = urllib.parse.unquote(path[len("/api/tree/branches/") : -len("/falsify")])
            evidence = body.get("falsification_evidence", "Hypothesis falsified by evaluation.")
            art_id = body.get("evidence_artifact_id")
            agent_id = body.get("agent_id", "reviewer")

            try:
                branch = self.branch_manager.falsify_branch(
                    branch_id=branch_id,
                    falsification_evidence=evidence,
                    evidence_artifact_id=art_id,
                    agent_id=agent_id,
                )
                broadcast_sse("hypothesis_status_changed", branch.model_dump())
                self._send_json(branch.model_dump())
            except Exception as e:
                self._send_error(f"Falsify failed: {e}", status=400)
            return

        # 5. Merge Branch: POST /api/tree/branches/{branch_id}/merge
        if path.startswith("/api/tree/branches/") and path.endswith("/merge"):
            branch_id = urllib.parse.unquote(path[len("/api/tree/branches/") : -len("/merge")])
            target_id = body.get("target_branch_id", "main")
            strategy = body.get("merge_strategy", "three_way_causal_merge")
            rationale = body.get("decision_rationale", "Merged after validation.")
            reviewer_id = body.get("reviewed_by_agent_id", "lead_agent")

            try:
                merge_record = self.branch_manager.merge_branch(
                    source_branch_id=branch_id,
                    target_branch_id=target_id,
                    strategy=strategy,
                    decision_rationale=rationale,
                    reviewed_by_agent_id=reviewer_id,
                )
                broadcast_sse("branch_merged", merge_record.model_dump())
                self._send_json(merge_record.model_dump())
            except CyclicCausalityException as ce:
                self._send_error(f"Cyclic causality error: {ce}", status=409)
            except Exception as e:
                self._send_error(f"Merge failed: {e}", status=400)
            return

        self._send_error(f"Endpoint '{path}' not found", status=404)


class ThreadedHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    """Multi-threaded HTTP server allowing parallel requests and SSE streams."""
    daemon_threads = True


class ChronicleServer:
    """
    Manages background or foreground execution of the TANUKI Chronicle Web Server.
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8080,
        storage: Optional[StorageBackend] = None,
        cas: Optional[CASStore] = None,
    ):
        self.host = host
        self.port = port
        self.storage = storage or get_storage("sqlite")
        self.cas = cas or CASStore()
        self.branch_manager = BranchManager(self.storage, self.cas)
        self.replay_engine = ReplayEngine(self.storage, self.cas, self.branch_manager)

        # Inject singletons into request handler
        ChronicleAPIHandler.storage = self.storage
        ChronicleAPIHandler.cas = self.cas
        ChronicleAPIHandler.branch_manager = self.branch_manager
        ChronicleAPIHandler.replay_engine = self.replay_engine

        self.httpd = ThreadedHTTPServer((self.host, self.port), ChronicleAPIHandler)
        self._thread: Optional[threading.Thread] = None

    def start(self, background: bool = False) -> None:
        """Start the server."""
        print(f"[TANUKI Chronicle] Server listening on http://{self.host}:{self.port}")
        if background:
            self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
            self._thread.start()
        else:
            try:
                self.httpd.serve_forever()
            except KeyboardInterrupt:
                print("\n[TANUKI Chronicle] Shutting down server...")
            finally:
                self.stop()

    def stop(self) -> None:
        """Stop the HTTP server cleanly."""
        self.httpd.shutdown()
        self.httpd.server_close()
        self.storage.close()
