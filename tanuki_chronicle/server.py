"""
TANUKI Chronicle - REST API & Visualization Web Server.

Provides high-performance HTTP endpoints for World Tree graph data,
DAG execution traces, Merkle artifact lineage, and CAS artifact content retrieval.
Includes a modern interactive World Tree dashboard.
"""

from __future__ import annotations
import json
import mimetypes
from pathlib import Path
import re
import socket
import threading
from typing import Any, Dict, List, Optional, Tuple, Union
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn

from .cas import CASStore
from .models import EventType, EventStatus, TanukiChronicleEvent
from .storage import StorageBackend, DualStorageBackend, get_storage
from .trace import TraceAnalyzer


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    """Multi-threaded HTTP server for concurrent request handling."""
    daemon_threads = True
    allow_reuse_address = True


class ChronicleAPIHandler(BaseHTTPRequestHandler):
    """
    HTTP Request Handler serving REST API endpoints and the World Tree Dashboard.
    """

    wbufsize = 64 * 1024
    protocol_version = "HTTP/1.1"

    storage: StorageBackend
    cas: CASStore
    dashboard_html: str

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress standard stderr request logging unless debugging."""
        pass

    def _set_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, HEAD")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Accept, X-Requested-With")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._set_cors_headers()
        self.end_headers()

    def do_HEAD(self) -> None:
        self.send_response(200)
        self._set_cors_headers()
        self.end_headers()

    def send_json(self, data: Any, status: int = 200) -> None:
        """Send a JSON formatted response with optional gzip compression."""
        json_bytes = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode("utf-8")
        
        accept_encoding = self.headers.get("Accept-Encoding", "") if self.headers else ""
        if "gzip" in accept_encoding and len(json_bytes) > 1024:
            import gzip
            json_bytes = gzip.compress(json_bytes, compresslevel=1)
            is_gzip = True
        else:
            is_gzip = False

        self.send_response(status)
        self._set_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if is_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(json_bytes)))
        self.end_headers()
        self.wfile.write(json_bytes)


    def send_error_json(self, message: str, status: int = 400, details: Optional[Any] = None) -> None:
        """Send a structured JSON error response."""
        payload = {"error": message, "status": status}
        if details is not None:
            payload["details"] = details
        self.send_json(payload, status=status)

    def do_GET(self) -> None:
        """Route and handle GET requests."""
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        query_params = urllib.parse.parse_qs(parsed_url.query)

        try:
            # 1. Dashboard UI
            if path in ("/", "/dashboard", "/index.html"):
                self._handle_dashboard()
                return

            # 2. Health check
            if path in ("/api/health", "/api/status"):
                self._handle_health()
                return

            # 3. GET /api/runs (List runs & metadata)
            if path in ("/api/runs", "/api/runs/"):
                self._handle_list_runs()
                return

            # 4. Artifact Content: /api/artifacts/<artifact_id>/content
            m_art_content = re.match(r"^/api/artifacts/(?P<artifact_id>.+)/content$", path)
            if m_art_content:
                artifact_id = urllib.parse.unquote(m_art_content.group("artifact_id"))
                self._handle_artifact_content(artifact_id, query_params)
                return

            # 5. Artifact Lineage: /api/artifacts/<artifact_id>/lineage
            m_art_lineage = re.match(r"^/api/artifacts/(?P<artifact_id>.+)/lineage$", path)
            if m_art_lineage:
                artifact_id = urllib.parse.unquote(m_art_lineage.group("artifact_id"))
                self._handle_artifact_lineage(artifact_id, query_params)
                return

            # 6. Run Tree: /api/runs/<run_id>/tree
            m_run_tree = re.match(r"^/api/runs/(?P<run_id>[^/]+)/tree$", path)
            if m_run_tree:
                run_id = urllib.parse.unquote(m_run_tree.group("run_id"))
                self._handle_run_tree(run_id)
                return

            # 7. Run Events: /api/runs/<run_id>/events
            m_run_events = re.match(r"^/api/runs/(?P<run_id>[^/]+)/events$", path)
            if m_run_events:
                run_id = urllib.parse.unquote(m_run_events.group("run_id"))
                self._handle_run_events(run_id, query_params)
                return

            # 8. Run Details: /api/runs/<run_id>
            m_run_detail = re.match(r"^/api/runs/(?P<run_id>[^/]+)$", path)
            if m_run_detail:
                run_id = urllib.parse.unquote(m_run_detail.group("run_id"))
                self._handle_run_detail(run_id)
                return

            # 9. Query param fallbacks for artifact endpoints: /api/artifacts/content or /api/artifacts/lineage
            if path == "/api/artifacts/content":
                art_id = query_params.get("artifact_id", [None])[0]
                if not art_id:
                    self.send_error_json("Missing 'artifact_id' query parameter", 400)
                    return
                self._handle_artifact_content(art_id, query_params)
                return

            if path == "/api/artifacts/lineage":
                art_id = query_params.get("artifact_id", [None])[0]
                if not art_id:
                    self.send_error_json("Missing 'artifact_id' query parameter", 400)
                    return
                self._handle_artifact_lineage(art_id, query_params)
                return

            # 10. Single Event: /api/events/<event_id>
            m_event = re.match(r"^/api/events/(?P<event_id>[^/]+)$", path)
            if m_event:
                event_id = urllib.parse.unquote(m_event.group("event_id"))
                self._handle_single_event(event_id)
                return

            # Unknown route -> 404
            self.send_error_json(f"Endpoint '{path}' not found", 404)

        except Exception as ex:
            self.send_error_json("Internal server error", 500, details=str(ex))

    def _handle_dashboard(self) -> None:
        """Serve embedded dashboard HTML."""
        html_bytes = self.dashboard_html.encode("utf-8")
        self.send_response(200)
        self._set_cors_headers()
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html_bytes)))
        self.end_headers()
        self.wfile.write(html_bytes)

    def _handle_health(self) -> None:
        """Return health status and backend metadata."""
        runs = self.storage.list_runs()
        self.send_json({
            "status": "ok",
            "version": "0.1.0",
            "service": "TANUKI Chronicle REST API",
            "storage_backend": self.storage.__class__.__name__,
            "total_runs": len(runs),
            "artifacts_cas_dir": str(self.cas.base_dir),
        })

    def _handle_list_runs(self) -> None:
        """GET /api/runs - List all recorded runs and summaries."""
        summaries = self.storage.get_run_summaries()
        self.send_json({
            "runs": summaries,
            "total": len(summaries),
        })

    def _handle_run_detail(self, run_id: str) -> None:
        """GET /api/runs/<run_id> - Get run overview and stage summaries."""
        summaries = self.storage.get_run_summaries()
        run_meta = next((s for s in summaries if s["run_id"] == run_id), None)
        if not run_meta:
            self.send_error_json(f"Run '{run_id}' not found", 404)
            return

        analyzer = TraceAnalyzer.from_storage(self.storage, run_id)
        self.send_json({
            "run_id": run_id,
            "summary": run_meta,
            "stages": analyzer.get_stage_summaries(),
            "roots": [ev.event_id for ev in analyzer.get_roots()],
            "leaves": [ev.event_id for ev in analyzer.get_leaves()],
            "total_events": analyzer.event_count,
        })

    def _handle_run_tree(self, run_id: str) -> None:
        """GET /api/runs/<run_id>/tree - Return DAG graph nodes & edges."""
        graph_data = self.storage.get_tree(run_id)
        if not graph_data or graph_data.get("event_count", 0) == 0:
            self.send_error_json(f"Run '{run_id}' not found", 404)
            return

        self.send_json(graph_data)


    def _handle_run_events(self, run_id: str, query_params: Dict[str, List[str]]) -> None:
        """GET /api/runs/<run_id>/events - Return raw events list with filters."""
        stage_id = query_params.get("stage_id", [None])[0] or query_params.get("stage", [None])[0]
        agent_id = query_params.get("agent_id", [None])[0]
        event_type = query_params.get("event_type", [None])[0]
        limit_str = query_params.get("limit", [None])[0]
        limit = int(limit_str) if limit_str and limit_str.isdigit() else None

        events = self.storage.get_events(
            run_id=run_id,
            stage_id=stage_id,
            agent_id=agent_id,
            event_type=event_type,
            limit=limit,
        )
        self.send_json({
            "run_id": run_id,
            "total": len(events),
            "events": [json.loads(ev.to_json_line()) for ev in events],
        })

    def _handle_single_event(self, event_id: str) -> None:
        """GET /api/events/<event_id> - Retrieve single event by ID."""
        event = self.storage.get_event(event_id)
        if not event:
            self.send_error_json(f"Event '{event_id}' not found", 404)
            return
        self.send_json(json.loads(event.to_json_line()))

    def _handle_artifact_lineage(self, artifact_id: str, query_params: Dict[str, List[str]]) -> None:
        """GET /api/artifacts/<artifact_id>/lineage - Merkle lineage tree."""
        run_id = query_params.get("run_id", [None])[0]
        lineage_data = self.storage.get_artifact_lineage(artifact_id, run_id=run_id)
        self.send_json(lineage_data)

    def _handle_artifact_content(self, artifact_id: str, query_params: Dict[str, List[str]]) -> None:
        """GET /api/artifacts/<artifact_id>/content - CAS artifact content preview."""
        # Resolve hash from artifact_id
        content_hash = artifact_id
        if artifact_id.startswith("tanuki://artifact/"):
            content_hash = artifact_id.split("tanuki://artifact/", 1)[1]
        
        # Look up file in CAS
        file_path = self.cas.get_path(content_hash)
        if not file_path or not file_path.exists():
            # Try searching for artifact in storage metadata to find hash
            clean_name = artifact_id.split("/")[-1]
            file_path = self.cas.get_path(clean_name)

        if not file_path or not file_path.exists():
            self.send_error_json(f"Artifact content not found in CAS for '{artifact_id}'", 404)
            return

        # Determine MIME type
        mime_type, _ = mimetypes.guess_type(file_path.name)
        if not mime_type:
            mime_type = "text/markdown" if file_path.suffix in (".md", ".markdown") else "application/octet-stream"

        size_bytes = file_path.stat().st_size
        raw_mode = query_params.get("raw", ["false"])[0].lower() in ("true", "1", "yes")

        # Stream raw content if requested
        if raw_mode:
            raw_bytes = file_path.read_bytes()
            self.send_response(200)
            self._set_cors_headers()
            self.send_header("Content-Type", mime_type)
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.end_headers()
            self.wfile.write(raw_bytes)
            return

        # Return JSON preview
        try:
            content_text = file_path.read_text(encoding="utf-8")
            is_binary = False
        except UnicodeDecodeError:
            content_text = None
            is_binary = True

        self.send_json({
            "artifact_id": artifact_id,
            "content_hash": content_hash,
            "filename": file_path.name,
            "uri": str(file_path),
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "is_binary": is_binary,
            "content": content_text,
            "exists": True,
        })


class ChronicleServer:
    """
    Embedded Multi-Threaded HTTP Server for TANUKI Chronicle.
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8000,
        storage: Optional[StorageBackend] = None,
        cas: Optional[CASStore] = None,
        storage_type: str = "dual",
        runs_dir: Union[str, Path] = ".chronicle/runs",
        db_path: Union[str, Path] = ".chronicle/chronicle.db",
        artifacts_dir: Union[str, Path] = ".chronicle/artifacts",
    ):
        self.host = host
        self.port = port
        self.storage = storage or get_storage(
            backend_type=storage_type,
            runs_dir=runs_dir,
            db_path=db_path,
        )
        self.cas = cas or CASStore(base_dir=artifacts_dir)
        self.httpd: Optional[ThreadingHTTPServer] = None
        self._server_thread: Optional[threading.Thread] = None

    @property
    def server_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _create_handler_class(self):
        storage = self.storage
        cas = self.cas
        dashboard_html = get_dashboard_html()

        class ConfiguredHandler(ChronicleAPIHandler):
            pass

        ConfiguredHandler.storage = storage
        ConfiguredHandler.cas = cas
        ConfiguredHandler.dashboard_html = dashboard_html
        return ConfiguredHandler

    def start(self, block: bool = False) -> None:
        """Start the HTTP server."""
        handler_cls = self._create_handler_class()
        self.httpd = ThreadingHTTPServer((self.host, self.port), handler_cls)
        self.port = self.httpd.server_port  # Updates if port 0 was passed

        if block:
            try:
                self.httpd.serve_forever()
            except KeyboardInterrupt:
                self.stop()
        else:
            self._server_thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
            self._server_thread.start()

    def stop(self) -> None:
        """Gracefully shut down the HTTP server."""
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
        if self._server_thread and self._server_thread.is_alive():
            self._server_thread.join(timeout=2.0)
            self._server_thread = None

    def __enter__(self) -> ChronicleServer:
        self.start(block=False)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()


def create_fastapi_app(
    storage: Optional[StorageBackend] = None,
    cas: Optional[CASStore] = None,
):
    """
    Factory function to create a FastAPI application if FastAPI is installed.
    Provides identical endpoints and OpenAPI / Swagger documentation.
    """
    try:
        from fastapi import FastAPI, HTTPException, Query, Response
        from fastapi.middleware.cors import CORSMiddleware
        from fastapi.responses import HTMLResponse, JSONResponse
    except ImportError:
        return None

    storage_backend = storage or get_storage(backend_type="dual")
    cas_store = cas or CASStore()

    app = FastAPI(
        title="TANUKI Chronicle API",
        description="Knowledge & Hypothesis World Tree Data Plane REST API",
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/", response_class=HTMLResponse)
    @app.get("/dashboard", response_class=HTMLResponse)
    def get_dashboard():
        return HTMLResponse(content=get_dashboard_html(), status_code=200)

    @app.get("/api/health")
    def health():
        runs = storage_backend.list_runs()
        return {
            "status": "ok",
            "version": "0.1.0",
            "service": "TANUKI Chronicle REST API (FastAPI)",
            "storage_backend": storage_backend.__class__.__name__,
            "total_runs": len(runs),
        }

    @app.get("/api/runs")
    def list_runs():
        summaries = storage_backend.get_run_summaries()
        return {"runs": summaries, "total": len(summaries)}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        events = storage_backend.get_events(run_id=run_id)
        if not events:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        analyzer = TraceAnalyzer.from_storage(storage_backend, run_id)
        summaries = storage_backend.get_run_summaries()
        run_meta = next((s for s in summaries if s["run_id"] == run_id), None)
        return {
            "run_id": run_id,
            "summary": run_meta,
            "stages": analyzer.get_stage_summaries(),
            "roots": [ev.event_id for ev in analyzer.get_roots()],
            "leaves": [ev.event_id for ev in analyzer.get_leaves()],
            "total_events": analyzer.event_count,
        }

    @app.get("/api/runs/{run_id}/tree")
    def get_tree(run_id: str):
        events = storage_backend.get_events(run_id=run_id)
        if not events:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return storage_backend.get_tree(run_id)

    @app.get("/api/runs/{run_id}/events")
    def get_events(
        run_id: str,
        stage_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        event_type: Optional[str] = None,
        limit: Optional[int] = None,
    ):
        events = storage_backend.get_events(
            run_id=run_id, stage_id=stage_id, agent_id=agent_id, event_type=event_type, limit=limit
        )
        return {
            "run_id": run_id,
            "total": len(events),
            "events": [json.loads(ev.to_json_line()) for ev in events],
        }

    @app.get("/api/artifacts/{artifact_id:path}/lineage")
    def get_artifact_lineage(artifact_id: str, run_id: Optional[str] = None):
        return storage_backend.get_artifact_lineage(artifact_id, run_id=run_id)

    @app.get("/api/artifacts/{artifact_id:path}/content")
    def get_artifact_content(artifact_id: str, raw: bool = False):
        content_hash = artifact_id
        if artifact_id.startswith("tanuki://artifact/"):
            content_hash = artifact_id.split("tanuki://artifact/", 1)[1]
        
        file_path = cas_store.get_path(content_hash)
        if not file_path or not file_path.exists():
            clean_name = artifact_id.split("/")[-1]
            file_path = cas_store.get_path(clean_name)

        if not file_path or not file_path.exists():
            raise HTTPException(status_code=404, detail=f"Artifact content not found for '{artifact_id}'")

        mime_type, _ = mimetypes.guess_type(file_path.name)
        if not mime_type:
            mime_type = "text/markdown" if file_path.suffix in (".md", ".markdown") else "application/octet-stream"

        if raw:
            return Response(content=file_path.read_bytes(), media_type=mime_type)

        try:
            content_text = file_path.read_text(encoding="utf-8")
            is_binary = False
        except UnicodeDecodeError:
            content_text = None
            is_binary = True

        return {
            "artifact_id": artifact_id,
            "content_hash": content_hash,
            "filename": file_path.name,
            "uri": str(file_path),
            "mime_type": mime_type,
            "size_bytes": file_path.stat().st_size,
            "is_binary": is_binary,
            "content": content_text,
            "exists": True,
        }

    return app


def get_dashboard_html() -> str:
    """Return responsive single-page HTML/CSS/JS dashboard for World Tree visualization."""
    return """<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>TANUKI Chronicle 🌳 世界樹可視化ダッシュボード</title>
  <style>
    :root {
      --bg-primary: #0f172a;
      --bg-secondary: #1e293b;
      --bg-card: #334155;
      --text-main: #f8fafc;
      --text-muted: #94a3b8;
      --accent-tree: #10b981;
      --accent-stage: #38bdf8;
      --accent-agent: #a855f7;
      --accent-artifact: #f59e0b;
      --accent-failure: #ef4444;
      --border-color: #475569;
      --font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background-color: var(--bg-primary);
      color: var(--text-main);
      font-family: var(--font-family);
      display: flex;
      flex-direction: column;
      height: 100vh;
      overflow: hidden;
    }

    header {
      background: var(--bg-secondary);
      border-bottom: 1px solid var(--border-color);
      padding: 12px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }

    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
      font-size: 1.15rem;
      font-weight: 700;
      letter-spacing: 0.5px;
    }

    .brand-badge {
      background: rgba(16, 185, 129, 0.15);
      color: var(--accent-tree);
      border: 1px solid rgba(16, 185, 129, 0.3);
      padding: 2px 8px;
      border-radius: 9999px;
      font-size: 0.75rem;
      font-weight: 600;
    }

    .header-controls {
      display: flex;
      align-items: center;
      gap: 12px;
    }

    select, button, input {
      background: var(--bg-card);
      color: var(--text-main);
      border: 1px solid var(--border-color);
      padding: 6px 12px;
      border-radius: 6px;
      font-size: 0.875rem;
      outline: none;
      transition: border-color 0.2s;
    }
    select:focus, button:focus, input:focus {
      border-color: var(--accent-stage);
    }
    button {
      cursor: pointer;
      background: #2563eb;
      border: none;
      font-weight: 500;
    }
    button:hover { background: #1d4ed8; }

    main {
      display: flex;
      flex: 1;
      overflow: hidden;
    }

    .sidebar {
      width: 280px;
      background: var(--bg-secondary);
      border-right: 1px solid var(--border-color);
      display: flex;
      flex-direction: column;
      overflow-y: auto;
    }

    .sidebar-section {
      padding: 16px;
      border-bottom: 1px solid var(--border-color);
    }

    .sidebar-title {
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 1px;
      color: var(--text-muted);
      margin-bottom: 8px;
    }

    .metric-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }

    .metric-card {
      background: var(--bg-primary);
      padding: 10px;
      border-radius: 6px;
      border: 1px solid rgba(255,255,255,0.05);
    }

    .metric-value {
      font-size: 1.25rem;
      font-weight: 700;
      color: var(--accent-stage);
    }

    .metric-label {
      font-size: 0.7rem;
      color: var(--text-muted);
    }

    .content-area {
      flex: 1;
      display: flex;
      flex-direction: column;
      background: #090d16;
      position: relative;
    }

    .nav-tabs {
      background: var(--bg-secondary);
      display: flex;
      border-bottom: 1px solid var(--border-color);
      padding: 0 16px;
    }

    .tab-btn {
      background: transparent;
      border: none;
      color: var(--text-muted);
      padding: 10px 16px;
      font-size: 0.875rem;
      cursor: pointer;
      border-bottom: 2px solid transparent;
      border-radius: 0;
    }
    .tab-btn.active {
      color: var(--text-main);
      border-bottom-color: var(--accent-stage);
      font-weight: 600;
    }

    .tab-content {
      flex: 1;
      overflow: auto;
      padding: 16px;
      display: none;
    }
    .tab-content.active {
      display: block;
    }

    /* Graph Container */
    #graphContainer {
      width: 100%;
      height: 100%;
      position: relative;
      background: radial-gradient(circle at center, #131d31 0%, #090d16 100%);
      overflow: auto;
    }

    /* Event Drawer / Details Panel */
    .drawer {
      width: 360px;
      background: var(--bg-secondary);
      border-left: 1px solid var(--border-color);
      display: flex;
      flex-direction: column;
      overflow-y: auto;
      padding: 16px;
    }
    .drawer-header {
      font-size: 1rem;
      font-weight: 700;
      margin-bottom: 12px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .json-box {
      background: var(--bg-primary);
      padding: 12px;
      border-radius: 6px;
      font-family: monospace;
      font-size: 0.75rem;
      color: #38bdf8;
      white-space: pre-wrap;
      word-break: break-all;
      max-height: 400px;
      overflow-y: auto;
      border: 1px solid var(--border-color);
    }

    /* Table Styles */
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.825rem;
    }
    th, td {
      padding: 8px 12px;
      text-align: left;
      border-bottom: 1px solid var(--border-color);
    }
    th {
      background: var(--bg-secondary);
      color: var(--text-muted);
      font-weight: 600;
    }
    tr:hover {
      background: rgba(255,255,255,0.03);
    }

    /* Status Badges */
    .badge {
      display: inline-block;
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 0.7rem;
      font-weight: 600;
      text-transform: uppercase;
    }
    .badge-success { background: rgba(16, 185, 129, 0.2); color: #34d399; }
    .badge-failure { background: rgba(239, 68, 68, 0.2); color: #f87171; }
    .badge-in_progress { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }

    /* Node styles in graph */
    .node-box {
      cursor: pointer;
      transition: transform 0.15s, stroke 0.15s;
    }
    .node-box:hover {
      filter: brightness(1.2);
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span>TANUKI Chronicle</span>
      <span class="brand-badge">World Tree v0.1</span>
    </div>
    <div class="header-controls">
      <label for="runSelect" style="font-size:0.8rem; color:var(--text-muted);">実行Run:</label>
      <select id="runSelect">
        <option value="">読み込み中...</option>
      </select>
      <button id="refreshBtn" onclick="loadAll()">更新</button>
    </div>
  </header>

  <main>
    <div class="sidebar">
      <div class="sidebar-section">
        <div class="sidebar-title">実行サマリー</div>
        <div class="metric-grid">
          <div class="metric-card">
            <div class="metric-value" id="mEvents">-</div>
            <div class="metric-label">総イベント数</div>
          </div>
          <div class="metric-card">
            <div class="metric-value" id="mStages">-</div>
            <div class="metric-label">ステージ数</div>
          </div>
          <div class="metric-card">
            <div class="metric-value" id="mArtifacts">-</div>
            <div class="metric-label">成果物数</div>
          </div>
          <div class="metric-card">
            <div class="metric-value" id="mAgents">-</div>
            <div class="metric-label">エージェント</div>
          </div>
        </div>
      </div>
      <div class="sidebar-section" id="stageSummaryContainer">
        <div class="sidebar-title">Stage 進行状況</div>
        <div id="stageList" style="font-size:0.8rem; color:var(--text-muted);">データなし</div>
      </div>
    </div>

    <div class="content-area">
      <div class="nav-tabs">
        <button class="tab-btn active" onclick="switchTab('tabGraph', this)">🌳 世界樹 DAG グラフ</button>
        <button class="tab-btn" onclick="switchTab('tabEvents', this)">📜 イベントログ</button>
        <button class="tab-btn" onclick="switchTab('tabArtifacts', this)">🧬 成果物 & 系譜</button>
      </div>

      <div id="tabGraph" class="tab-content active" style="padding:0; height:calc(100% - 41px);">
        <div id="graphContainer">
          <svg id="dagSvg" width="100%" height="100%" style="min-width:900px; min-height:600px;"></svg>
        </div>
      </div>

      <div id="tabEvents" class="tab-content">
        <table id="eventsTable">
          <thead>
            <tr>
              <th>#</th>
              <th>Event ID</th>
              <th>Stage</th>
              <th>種別</th>
              <th>Agent</th>
              <th>状態</th>
              <th>タイムスタンプ</th>
            </tr>
          </thead>
          <tbody id="eventsTbody">
            <tr><td colspan="7">データを取得中...</td></tr>
          </tbody>
        </table>
      </div>

      <div id="tabArtifacts" class="tab-content">
        <div style="display:flex; gap:16px; height:100%;">
          <div style="width:300px; border-right:1px solid var(--border-color); padding-right:12px;">
            <div class="sidebar-title">成果物一覧</div>
            <div id="artifactList" style="display:flex; flex-direction:column; gap:8px;"></div>
          </div>
          <div style="flex:1;">
            <div class="sidebar-title">CAS 成果物プレビュー</div>
            <div id="artifactPreview" class="json-box" style="height:calc(100% - 30px); max-height:none;">成果物を選択してください</div>
          </div>
        </div>
      </div>
    </div>

    <div class="drawer" id="detailDrawer">
      <div class="drawer-header">
        <span>ノード詳細</span>
        <button onclick="document.getElementById('detailDrawer').style.display='none'" style="background:none; border:none; color:var(--text-muted); cursor:pointer;">✕</button>
      </div>
      <div id="drawerBody" style="display:flex; flex-direction:column; gap:12px;">
        <div style="font-size:0.8rem; color:var(--text-muted);">グラフ上のノードをクリックすると詳細が表示されます。</div>
      </div>
    </div>
  </main>

  <script>
    let currentRunId = "";
    let currentTreeData = null;

    function switchTab(tabId, btn) {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById(tabId).classList.add('active');
    }

    async function loadAll() {
      try {
        const res = await fetch('/api/runs');
        const data = await res.json();
        const select = document.getElementById('runSelect');
        select.innerHTML = '';
        
        if (!data.runs || data.runs.length === 0) {
          select.innerHTML = '<option value="">(記録されたRunがありません)</option>';
          return;
        }

        data.runs.forEach(r => {
          const opt = document.createElement('option');
          opt.value = r.run_id;
          opt.textContent = `${r.title || r.run_id} (${r.event_count}件)`;
          select.appendChild(opt);
        });

        if (!currentRunId || !data.runs.some(r => r.run_id === currentRunId)) {
          currentRunId = data.runs[0].run_id;
        }
        select.value = currentRunId;
        select.onchange = (e) => { currentRunId = e.target.value; loadRunData(); };

        await loadRunData();
      } catch (e) {
        console.error('Failed to load runs:', e);
      }
    }

    async function loadRunData() {
      if (!currentRunId) return;
      try {
        const res = await fetch(`/api/runs/${encodeURIComponent(currentRunId)}/tree`);
        currentTreeData = await res.json();

        // Update metrics
        document.getElementById('mEvents').textContent = currentTreeData.event_count || 0;
        document.getElementById('mStages').textContent = currentTreeData.stages ? currentTreeData.stages.length : 0;
        document.getElementById('mArtifacts').textContent = currentTreeData.artifacts ? currentTreeData.artifacts.length : 0;
        
        const agentsSet = new Set(currentTreeData.nodes.filter(n => n.node_type === 'event').map(n => n.agent_name || n.agent_id));
        document.getElementById('mAgents').textContent = agentsSet.size;

        // Render Stages
        const stList = document.getElementById('stageList');
        stList.innerHTML = '';
        if (currentTreeData.stages) {
          currentTreeData.stages.forEach(st => {
            const div = document.createElement('div');
            div.style.padding = '4px 0';
            div.innerHTML = `<strong>Stage ${st.stage_id}</strong>: ${st.event_count} events (${(st.agents || []).join(', ')})`;
            stList.appendChild(div);
          });
        }

        // Render Events Table
        renderEventsTable(currentTreeData.nodes.filter(n => n.node_type === 'event'));

        // Render Artifacts Tab
        renderArtifactsTab(currentTreeData.artifacts || []);

        // Render DAG SVG
        renderDAG(currentTreeData);
      } catch (e) {
        console.error('Failed to load tree data:', e);
      }
    }

    function renderEventsTable(events) {
      const tbody = document.getElementById('eventsTbody');
      tbody.innerHTML = '';
      events.forEach((ev, idx) => {
        const tr = document.createElement('tr');
        tr.style.cursor = 'pointer';
        tr.onclick = () => showNodeDetails(ev);
        const badgeClass = `badge-${ev.status || 'success'}`;
        tr.innerHTML = `
          <td>${idx + 1}</td>
          <td style="font-family:monospace; color:#38bdf8;">${ev.id.substring(0, 8)}</td>
          <td>Stage ${ev.stage_id}</td>
          <td><strong>${ev.event_type}</strong></td>
          <td>${ev.agent_name || ev.agent_id}</td>
          <td><span class="badge ${badgeClass}">${ev.status}</span></td>
          <td style="font-size:0.75rem; color:var(--text-muted);">${ev.timestamp ? ev.timestamp.substring(11, 19) : ''}</td>
        `;
        tbody.appendChild(tr);
      });
    }

    function renderArtifactsTab(artifacts) {
      const list = document.getElementById('artifactList');
      list.innerHTML = '';
      if (artifacts.length === 0) {
        list.innerHTML = '<div style="color:var(--text-muted); font-size:0.8rem;">成果物なし</div>';
        return;
      }
      artifacts.forEach(art => {
        const item = document.createElement('div');
        item.style.padding = '8px 10px';
        item.style.background = 'var(--bg-card)';
        item.style.borderRadius = '6px';
        item.style.cursor = 'pointer';
        item.innerHTML = `
          <div style="font-weight:600; font-size:0.85rem; color:#f59e0b;">${art.name || art.artifact_id}</div>
          <div style="font-size:0.7rem; color:var(--text-muted); font-family:monospace;">${(art.content_hash || '').substring(0, 16)}...</div>
        `;
        item.onclick = async () => {
          const prevBox = document.getElementById('artifactPreview');
          prevBox.textContent = '読み込み中...';
          try {
            const res = await fetch(`/api/artifacts/${encodeURIComponent(art.artifact_id)}/content`);
            const data = await res.json();
            if (data.content !== null && data.content !== undefined) {
              prevBox.textContent = data.content;
            } else {
              prevBox.textContent = JSON.stringify(data, null, 2);
            }
          } catch (e) {
            prevBox.textContent = '取得失敗: ' + e;
          }
        };
        list.appendChild(item);
      });
    }

    function renderDAG(tree) {
      const svg = document.getElementById('dagSvg');
      svg.innerHTML = '';

      if (!tree || !tree.nodes || tree.nodes.length === 0) {
        return;
      }

      // Group nodes by stage
      const stageMap = new Map();
      tree.nodes.forEach(n => {
        const sKey = String(n.stage_id || '1');
        if (!stageMap.has(sKey)) stageMap.set(sKey, []);
        stageMap.get(sKey).push(n);
      });

      const stages = Array.from(stageMap.keys()).sort();
      const nodePositions = new Map();

      const stageWidth = 240;
      const nodeHeight = 60;
      const nodeWidth = 180;
      const startX = 60;
      const startY = 60;

      stages.forEach((st, stIdx) => {
        const x = startX + stIdx * stageWidth;
        const nList = stageMap.get(st);
        nList.forEach((n, nIdx) => {
          const y = startY + nIdx * (nodeHeight + 30);
          nodePositions.set(n.id, { x, y, width: nodeWidth, height: nodeHeight, data: n });
        });
      });

      // Defs for arrows
      const defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
      defs.innerHTML = `
        <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill="#64748b" />
        </marker>
        <marker id="arrow-art" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill="#f59e0b" />
        </marker>
      `;
      svg.appendChild(defs);

      // Render Edges
      tree.edges.forEach(e => {
        const src = nodePositions.get(e.source);
        const tgt = nodePositions.get(e.target);
        if (src && tgt) {
          const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
          const sx = src.x + src.width;
          const sy = src.y + src.height / 2;
          const tx = tgt.x;
          const ty = tgt.y + tgt.height / 2;
          const mx = (sx + tx) / 2;

          const isArt = e.type && e.type.includes('artifact');
          path.setAttribute('d', `M ${sx} ${sy} C ${mx} ${sy}, ${mx} ${ty}, ${tx} ${ty}`);
          path.setAttribute('fill', 'none');
          path.setAttribute('stroke', isArt ? '#f59e0b' : '#64748b');
          path.setAttribute('stroke-width', isArt ? '1.5' : '2');
          path.setAttribute('marker-end', isArt ? 'url(#arrow-art)' : 'url(#arrow)');
          if (isArt) path.setAttribute('stroke-dasharray', '4');
          svg.appendChild(path);
        }
      });

      // Render Nodes
      nodePositions.forEach((pos, id) => {
        const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        g.setAttribute('class', 'node-box');
        g.onclick = () => showNodeDetails(pos.data);

        const isArtifact = pos.data.node_type === 'artifact';
        const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
        rect.setAttribute('x', pos.x);
        rect.setAttribute('y', pos.y);
        rect.setAttribute('width', pos.width);
        rect.setAttribute('height', pos.height);
        rect.setAttribute('rx', '8');
        rect.setAttribute('fill', isArtifact ? '#1e1b4b' : '#1e293b');
        rect.setAttribute('stroke', isArtifact ? '#f59e0b' : '#38bdf8');
        rect.setAttribute('stroke-width', '1.5');
        g.appendChild(rect);

        const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
        text.setAttribute('x', pos.x + 10);
        text.setAttribute('y', pos.y + 24);
        text.setAttribute('fill', '#f8fafc');
        text.setAttribute('font-size', '12');
        text.setAttribute('font-weight', '600');
        text.textContent = (pos.data.label || id).substring(0, 20);
        g.appendChild(text);

        const subText = document.createElementNS('http://www.w3.org/2000/svg', 'text');
        subText.setAttribute('x', pos.x + 10);
        subText.setAttribute('y', pos.y + 44);
        subText.setAttribute('fill', '#94a3b8');
        subText.setAttribute('font-size', '10');
        subText.textContent = isArtifact ? 'Artifact' : (pos.data.agent_name || pos.data.agent_id || '');
        g.appendChild(subText);

        svg.appendChild(g);
      });
    }

    function showNodeDetails(node) {
      document.getElementById('detailDrawer').style.display = 'flex';
      const body = document.getElementById('drawerBody');
      body.innerHTML = `
        <div style="font-weight:700; font-size:0.95rem; color:#38bdf8;">${node.label || node.id}</div>
        <div style="font-size:0.8rem; color:var(--text-muted);">種別: <strong>${node.node_type || 'event'}</strong> | Stage: <strong>${node.stage_id}</strong></div>
        <div style="font-size:0.8rem; color:var(--text-muted);">Agent: <strong>${node.agent_name || node.agent_id}</strong></div>
        <div style="font-size:0.8rem; color:var(--text-muted);">状態: <span class="badge badge-${node.status}">${node.status}</span></div>
        <div class="sidebar-title" style="margin-top:8px;">JSON ペイロード</div>
        <div class="json-box">${JSON.stringify(node, null, 2)}</div>
      `;
    }

    window.onload = loadAll;
  </script>
</body>
</html>
"""
