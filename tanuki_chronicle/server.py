"""
HTTP Server & REST API for TANUKI Chronicle World Tree Web Dashboard.

Provides zero-external-dependency built-in web dashboard server using Python's
standard library http.server and ThreadingHTTPServer.
"""

from __future__ import annotations
from http import HTTPStatus
import http.server
import json
import mimetypes
from pathlib import Path
import socketserver
import sys
from typing import Any, Dict, List, Optional
import urllib.parse
import webbrowser

from .cas import CASStore
from .models import ExecutionTrace, TanukiChronicleEvent
from .storage import StorageBackend, get_storage
from .trace import TraceAnalyzer


WEB_DIR = Path(__file__).parent / "web"


class ChronicleServerHandler(http.server.BaseHTTPRequestHandler):
    """
    HTTP Request Handler for TANUKI Chronicle Dashboard and API.
    """

    storage: StorageBackend
    cas: Optional[CASStore] = None

    def log_message(self, format: str, *args: Any) -> None:
        """Custom concise logging format."""
        sys.stderr.write(f"[WorldTree Dashboard] {self.address_string()} - {format % args}\n")

    def do_GET(self) -> None:
        """Handle GET requests for static assets and REST API."""
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path

        try:
            # API Routes
            if path == "/api/runs":
                self._handle_api_runs()
            elif path.startswith("/api/runs/"):
                sub_path = path[len("/api/runs/"):]
                if "/lineage/" in sub_path:
                    run_id_part, _, artifact_id_part = sub_path.partition("/lineage/")
                    run_id = urllib.parse.unquote(run_id_part)
                    artifact_id = urllib.parse.unquote(artifact_id_part)
                    self._handle_api_lineage(run_id, artifact_id)
                else:
                    run_id = urllib.parse.unquote(sub_path)
                    self._handle_api_run_detail(run_id)
            elif path.startswith("/api/artifacts/") or path.startswith("/api/cas/"):
                prefix_len = len("/api/artifacts/") if path.startswith("/api/artifacts/") else len("/api/cas/")
                raw_hash = urllib.parse.unquote(path[prefix_len:])
                self._handle_api_artifact_content(raw_hash)
            # Static Web Assets
            elif path in ["", "/", "/index.html"]:
                self._serve_static_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
            elif path == "/app.css":
                self._serve_static_file(WEB_DIR / "app.css", "text/css; charset=utf-8")
            elif path == "/app.js":
                self._serve_static_file(WEB_DIR / "app.js", "application/javascript; charset=utf-8")
            elif path == "/favicon.ico":
                self._serve_favicon()
            else:
                # Try serving from web directory if file exists
                safe_rel = path.lstrip("/")
                file_path = (WEB_DIR / safe_rel).resolve()
                if file_path.is_file() and str(file_path).startswith(str(WEB_DIR.resolve())):
                    mime, _ = mimetypes.guess_type(str(file_path))
                    self._serve_static_file(file_path, mime or "application/octet-stream")
                else:
                    self._send_json({"error": "File not found"}, status=HTTPStatus.NOT_FOUND)

        except Exception as e:
            self._send_json({"error": str(e)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        """Handle POST requests (e.g. JSONL log upload)."""
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path

        try:
            if path == "/api/upload":
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length).decode("utf-8")

                events: List[TanukiChronicleEvent] = []
                lines = [l.strip() for l in body.split("\n") if l.strip()]

                for line in lines:
                    try:
                        ev = TanukiChronicleEvent.from_json_line(line)
                        events.append(ev)
                    except Exception:
                        pass

                if not events:
                    # Try parsing as full JSON object
                    try:
                        data = json.loads(body)
                        if "events" in data:
                            for raw_ev in data["events"]:
                                events.append(TanukiChronicleEvent.model_validate(raw_ev))
                    except Exception:
                        pass

                if not events:
                    self._send_json({"error": "No valid events found in payload"}, status=HTTPStatus.BAD_REQUEST)
                    return

                # Record uploaded events into storage
                for ev in events:
                    self.storage.append_event(ev)

                run_ids = list({e.run_id for e in events})
                self._send_json({
                    "status": "success",
                    "events_imported": len(events),
                    "run_ids": run_ids,
                })
            else:
                self._send_json({"error": "Invalid POST endpoint"}, status=HTTPStatus.NOT_FOUND)

        except Exception as e:
            self._send_json({"error": str(e)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    # --- API Handlers ---
    def _handle_api_runs(self) -> None:
        """List all recorded runs with summary metrics."""
        run_ids = self.storage.list_runs()
        runs_data = []

        for rid in run_ids:
            try:
                trace = self.storage.get_trace(rid)
                analyzer = TraceAnalyzer(trace)
                summaries = analyzer.get_stage_summaries()

                agents = sorted(list({
                    ev.agent_name or ev.agent_id for ev in trace.events if ev.agent_name or ev.agent_id
                }))

                start_time = trace.events[0].timestamp if trace.events else None
                end_time = trace.events[-1].timestamp if trace.events else None

                runs_data.append({
                    "run_id": rid,
                    "event_count": len(trace.events),
                    "stages": [str(s["stage_id"]) for s in summaries],
                    "agents": agents,
                    "start_time": start_time,
                    "end_time": end_time,
                    "status": "failure" if any(e.status.value == "failure" for e in trace.events) else "success",
                })
            except Exception:
                runs_data.append({
                    "run_id": rid,
                    "event_count": 0,
                    "stages": [],
                    "agents": [],
                    "status": "unknown"
                })

        self._send_json({"runs": runs_data})

    def _handle_api_run_detail(self, run_id: str) -> None:
        """Fetch full trace details, stage summaries, and artifact map for a run."""
        trace = self.storage.get_trace(run_id)
        if not trace or len(trace.events) == 0:
            self._send_json({"error": f"Run '{run_id}' not found"}, status=HTTPStatus.NOT_FOUND)
            return

        analyzer = TraceAnalyzer(trace)
        summaries = analyzer.get_stage_summaries()
        dag = trace.get_dag()

        # Build artifact lookup map
        artifacts_map: Dict[str, Any] = {}
        for ev in trace.events:
            for art_id in ev.output_artifact_ids:
                if art_id not in artifacts_map:
                    art_info = {
                        "artifact_id": art_id,
                        "name": art_id.split("/")[-1],
                        "created_by_event_id": ev.event_id,
                        "derived_from_artifact_ids": ev.input_artifact_ids,
                    }
                    if self.cas:
                        clean_hash = art_id
                        if clean_hash.startswith("tanuki://artifact/"):
                            clean_hash = clean_hash[len("tanuki://artifact/"):]
                        if self.cas.exists(clean_hash):
                            art_info["content_hash"] = clean_hash
                            art_path = self.cas.get_path(clean_hash)
                            if art_path:
                                art_info["size_bytes"] = art_path.stat().st_size
                                mime, _ = mimetypes.guess_type(str(art_path))
                                art_info["mime_type"] = mime or "text/plain"
                    artifacts_map[art_id] = art_info

        payload = {
            "run_id": trace.run_id,
            "events": [ev.model_dump() for ev in trace.events],
            "stages": summaries,
            "dag_adjacency": dag,
            "roots": [ev.event_id for ev in analyzer.get_roots()],
            "leaves": [ev.event_id for ev in analyzer.get_leaves()],
            "artifacts": artifacts_map,
        }

        self._send_json(payload)

    def _handle_api_lineage(self, run_id: str, artifact_id: str) -> None:
        """Fetch causal Merkle lineage for a specific artifact ID."""
        trace = self.storage.get_trace(run_id)
        if not trace:
            self._send_json({"error": f"Run '{run_id}' not found"}, status=HTTPStatus.NOT_FOUND)
            return

        analyzer = TraceAnalyzer(trace)
        lineage_events = analyzer.get_lineage_for_artifact(artifact_id)

        ancestor_art_ids = set()
        for ev in lineage_events:
            for inp in ev.input_artifact_ids:
                ancestor_art_ids.add(inp)

        self._send_json({
            "run_id": run_id,
            "target_artifact_id": artifact_id,
            "lineage_events": [ev.model_dump() for ev in lineage_events],
            "ancestor_artifact_ids": sorted(list(ancestor_art_ids)),
        })

    def _handle_api_artifact_content(self, art_hash_or_id: str) -> None:
        """Fetch raw content of an artifact from CASStore."""
        if not self.cas:
            self._send_json({"error": "CAS Store not configured"}, status=HTTPStatus.NOT_FOUND)
            return

        clean_hash = art_hash_or_id
        if clean_hash.startswith("tanuki://artifact/"):
            clean_hash = clean_hash[len("tanuki://artifact/"):]

        if not self.cas.exists(clean_hash):
            self._send_json({"error": f"Artifact '{art_hash_or_id}' not found in CAS"}, status=HTTPStatus.NOT_FOUND)
            return

        try:
            content = self.cas.retrieve_text(clean_hash)
            art_path = self.cas.get_path(clean_hash)
            mime = "text/plain; charset=utf-8"
            if art_path:
                guessed_mime, _ = mimetypes.guess_type(str(art_path))
                if guessed_mime:
                    mime = f"{guessed_mime}; charset=utf-8"
            self._send_bytes(content.encode("utf-8"), content_type=mime)
        except Exception as e:
            self._send_json({"error": str(e)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    # --- HTTP Response Utilities ---
    def _send_json(self, data: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_static_file(self, file_path: Path, content_type: str) -> None:
        if not file_path.is_file():
            self._send_json({"error": "File not found"}, status=HTTPStatus.NOT_FOUND)
            return

        body = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _serve_favicon(self) -> None:
        # Minimal inline SVG favicon
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text y=".9em" font-size="90">🌲</text></svg>'
        body = svg.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "image/svg+xml")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, body: bytes, content_type: str = "text/plain; charset=utf-8") -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)


class ThreadedChronicleServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    """Multi-threaded HTTP Server with socket address reuse."""
    allow_reuse_address = True
    daemon_threads = True


def start_dashboard_server(
    storage: StorageBackend,
    cas: Optional[CASStore] = None,
    host: str = "127.0.0.1",
    port: int = 8080,
    open_browser: bool = False,
) -> ThreadedChronicleServer:
    """
    Launch the World Tree Web Dashboard HTTP Server.
    """
    # Configure handler class attributes
    ChronicleServerHandler.storage = storage
    ChronicleServerHandler.cas = cas

    server_address = (host, port)
    httpd = ThreadedChronicleServer(server_address, ChronicleServerHandler)
    url = f"http://{host}:{port}/"

    print("=" * 68)
    print("🌲 TANUKI Chronicle - 世界樹 Web ダッシュボード (World Tree UI)")
    print(f"🚀 Server running at: {url}")
    print(f"📁 Storage Backend:   {storage.__class__.__name__}")
    print(f"📦 CAS Store:         {cas.base_dir if cas else 'Disabled'}")
    print("=" * 68)

    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    return httpd


def run_dashboard_cli(
    storage_type: str = "jsonl",
    runs_dir: str = ".chronicle/runs",
    db_path: str = ".chronicle/chronicle.db",
    cas_dir: str = ".chronicle/artifacts",
    host: str = "127.0.0.1",
    port: int = 8080,
    open_browser: bool = False,
) -> None:
    """CLI entry point for running the dashboard server."""
    storage = get_storage(
        backend_type=storage_type,
        runs_dir=runs_dir,
        db_path=db_path,
    )
    cas = CASStore(base_dir=cas_dir) if Path(cas_dir).exists() else None

    httpd = start_dashboard_server(
        storage=storage,
        cas=cas,
        host=host,
        port=port,
        open_browser=open_browser,
    )

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping World Tree Dashboard server...")
    finally:
        httpd.server_close()
        storage.close()
        print("Server shutdown cleanly.")
