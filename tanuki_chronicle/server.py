"""
Zero-Dependency REST & SSE API Server for TANUKI Chronicle World Tree.

Serves the Web Dashboard, provides REST endpoints for branches, replay,
causal diffs, artifact retrieval, news worldline views, and SSE real-time event broadcasting.
"""

from __future__ import annotations
from datetime import datetime, timezone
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
import uuid

from .branch import BranchManager
from .cas import CASStore
from .debate import (
    DebateEngine,
    CyclicDebateCausalityException,
    DebateTreeNotFoundException,
    DebateNodeNotFoundException,
    DEFAULT_DEBATE_PERSONAS,
)
from .diff_engine import DiffEngine
from .models import (
    BranchNotFoundException,
    BranchStatus,
    CausalDiffRecord,
    CyclicCausalityException,
    EventStatus,
    EventType,
    NewsHistoryItem,
    NewsHistoryResponse,
    NewsWorldlineDigest,
    ReplayMode,
    SemanticCausalDiffReport,
)
from .replay import ReplayEngine
from .schemas.debate_models import (
    DebateNodeType,
    DebateNodeStatus,
    DebateEdgeRelation,
    NodeMetrics,
    DebatePersona,
    DebateNode,
    DebateEdge,
    ConsensusState,
    DebateWorldTree,
    DebateForkRequest,
    DebateStepRequest,
    DebateDiffReport,
)
from .storage import StorageBackend, get_storage
from .trace import TraceAnalyzer
from .tree import ChronicleTree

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
    debate_engine: DebateEngine = None

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy standard request logging in test/dev
        if os.environ.get("CHRONICLE_DEBUG") == "1":
            super().log_message(format, *args)

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        is_gzip = False
        if "gzip" in self.headers.get("Accept-Encoding", "") and len(body) > 1024:
            import gzip
            body = gzip.compress(body, compresslevel=1)
            is_gzip = True

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if is_gzip:
            self.send_header("Content-Encoding", "gzip")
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

    def _extract_news_digest_response(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Extract multi-worldline digest, LCA event, and diff report for a given news run."""
        try:
            trace = self.storage.get_trace(run_id)
            if not trace or not trace.events:
                return None

            lca_event_id = None
            candidate_pool_cas_id = None
            alpha_digest = None
            beta_digest = None
            causal_diff_report = None
            timestamp = trace.events[-1].timestamp if trace.events else datetime.now(timezone.utc).isoformat()

            for ev in trace.events:
                # LCA node event
                if ev.metadata.get("is_lca_node") or ev.metadata.get("action") == "candidates_pooled":
                    lca_event_id = ev.event_id
                    candidate_pool_cas_id = ev.metadata.get("cas_pool_hash") or (ev.output_artifact_ids[0] if ev.output_artifact_ids else None)

                # Alpha artifact event
                if ev.metadata.get("artifact_name") in ("news_alpha.json", "news.json") or (ev.world_tree and ev.world_tree.branch_id == "worldline_alpha"):
                    if ev.event_type == EventType.ARTIFACT_CREATED and ev.output_artifact_ids:
                        cas_id = ev.output_artifact_ids[0]
                        try:
                            content = self.cas.retrieve_text(cas_id)
                            raw_items = json.loads(content)
                            if isinstance(raw_items, dict) and "items" in raw_items:
                                alpha_digest = raw_items
                            elif isinstance(raw_items, list):
                                alpha_digest = {
                                    "branch_id": "worldline_alpha",
                                    "persona_name": ev.metadata.get("persona") or "天知たぬき",
                                    "run_timestamp": ev.timestamp,
                                    "cas_artifact_id": cas_id,
                                    "item_count": len(raw_items),
                                    "items": raw_items,
                                    "execution_stats": {"temperature": ev.metadata.get("temperature", 0.8), "item_count": len(raw_items)},
                                }
                        except Exception:
                            pass

                # Beta artifact event
                if ev.metadata.get("artifact_name") == "news_beta.json" or (ev.world_tree and "beta" in (ev.world_tree.branch_id or "")):
                    if ev.event_type == EventType.ARTIFACT_CREATED and ev.output_artifact_ids:
                        cas_id = ev.output_artifact_ids[0]
                        try:
                            content = self.cas.retrieve_text(cas_id)
                            raw_items = json.loads(content)
                            if isinstance(raw_items, dict) and "items" in raw_items:
                                beta_digest = raw_items
                            elif isinstance(raw_items, list):
                                beta_digest = {
                                    "branch_id": ev.world_tree.branch_id or "worldline_beta_deep_reasoning",
                                    "persona_name": ev.metadata.get("persona") or "和賀江ほむら",
                                    "run_timestamp": ev.timestamp,
                                    "cas_artifact_id": cas_id,
                                    "item_count": len(raw_items),
                                    "items": raw_items,
                                    "execution_stats": {"temperature": ev.metadata.get("temperature", 0.2), "item_count": len(raw_items)},
                                }
                        except Exception:
                            pass

                # Diff report event
                if ev.metadata.get("action") == "causal_diff_evaluated" or ev.metadata.get("diff_report_cas_hash"):
                    diff_hash = ev.metadata.get("diff_report_cas_hash") or (ev.output_artifact_ids[0] if ev.output_artifact_ids else None)
                    if diff_hash:
                        try:
                            diff_json = self.cas.retrieve_text(diff_hash)
                            causal_diff_report = json.loads(diff_json)
                        except Exception:
                            pass

            if not lca_event_id and trace.events:
                lca_event_id = trace.events[0].event_id
            if not candidate_pool_cas_id and trace.events and trace.events[0].output_artifact_ids:
                candidate_pool_cas_id = trace.events[0].output_artifact_ids[0]

            worldlines = {}
            if alpha_digest:
                worldlines["worldline_alpha"] = alpha_digest
            if beta_digest:
                worldlines["worldline_beta"] = beta_digest

            return {
                "run_id": run_id,
                "timestamp": timestamp,
                "lca_event_id": lca_event_id or f"ev_lca_{run_id}",
                "candidate_pool_cas_id": candidate_pool_cas_id or "sha256:unknown",
                "worldlines": worldlines,
                "causal_diff": causal_diff_report,
            }
        except Exception:
            return None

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
            runs = self.storage.list_runs()
            self._send_json({
                "status": "ok",
                "service": "tanuki-chronicle",
                "version": "0.3.0",
                "storage_backend": self.storage.__class__.__name__,
                "total_runs": len(runs),
            })
            return

        # 1.5 Debate World Tree Endpoints
        if path == "/api/debate/trees":
            if not self.debate_engine:
                self._send_json({"trees": [], "total": 0})
                return
            trees = self.debate_engine.list_debate_trees()
            self._send_json({"trees": trees, "total": len(trees)})
            return

        if path.startswith("/api/debate/trees/"):
            sub = path[len("/api/debate/trees/") :]
            if not self.debate_engine:
                self._send_error("Debate engine not initialized", status=500)
                return

            if "/events" in sub:
                # SSE real-time stream for debate events
                client_queue = queue.Queue(maxsize=128)
                with _SSE_LOCK:
                    _SSE_CLIENTS.add(client_queue)

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                try:
                    init_msg = f"event: connected\ndata: {json.dumps({'status': 'connected', 'service': 'debate_events', 'timestamp': time.time()})}\n\n"
                    self.wfile.write(init_msg.encode("utf-8"))
                    self.wfile.flush()

                    while True:
                        try:
                            msg = client_queue.get(timeout=20.0)
                            self.wfile.write(msg)
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": heartbeat\n\n")
                            self.wfile.flush()
                except (ConnectionResetError, BrokenPipeError, Exception):
                    pass
                finally:
                    with _SSE_LOCK:
                        _SSE_CLIENTS.discard(client_queue)
                return

            if "/payload/" in sub:
                parts = sub.split("/payload/")
                t_id = urllib.parse.unquote(parts[0])
                p_hash = urllib.parse.unquote(parts[1])
                try:
                    content = self.cas.retrieve_text(p_hash)
                    self._send_json({"tree_id": t_id, "payload_hash": p_hash, "content": content})
                except Exception as e:
                    self._send_error(f"Payload '{p_hash}' not found in CAS: {e}", status=404)
                return

            if "/diff" in sub:
                t_id = urllib.parse.unquote(sub.split("/diff")[0])
                node_a = query.get("node_a", [None])[0]
                node_b = query.get("node_b", [None])[0]
                if not node_a or not node_b:
                    self._send_error("Missing query parameters 'node_a' and 'node_b'", status=400)
                    return
                try:
                    diff_report = self.debate_engine.compute_debate_diff(t_id, node_a, node_b)
                    self._send_json(diff_report.model_dump())
                except Exception as e:
                    self._send_error(f"Failed to compute debate diff: {e}", status=400)
                return

            t_id = urllib.parse.unquote(sub)
            tree = self.debate_engine.get_debate_tree(t_id)
            if tree:
                self._send_json(tree.model_dump())
            else:
                self._send_error(f"Debate tree '{t_id}' not found", status=404)
            return

        # 2. News Worldlines REST Endpoints
        if path == "/api/news/worldlines/latest":
            runs = self.storage.list_runs()
            news_runs = [r for r in runs if "news" in r.lower()]
            target_run = news_runs[0] if news_runs else (runs[0] if runs else None)
            if not target_run:
                self._send_error("No news runs found in chronicle storage", status=404)
                return
            data = self._extract_news_digest_response(target_run)
            if data:
                self._send_json(data)
            else:
                self._send_error(f"Could not extract worldlines data for run '{target_run}'", status=404)
            return

        if path == "/api/news/worldlines/history":
            limit = int(query.get("limit", [10])[0])
            offset = int(query.get("offset", [0])[0])
            runs = self.storage.list_runs()
            news_runs = [r for r in runs if "news" in r.lower()] or runs
            total = len(news_runs)
            paged_runs = news_runs[offset : offset + limit]

            history_items = []
            for r_id in paged_runs:
                res = self._extract_news_digest_response(r_id)
                if res:
                    c_diff = res.get("causal_diff") or {}
                    w_alpha = res.get("worldlines", {}).get("worldline_alpha") or {}
                    w_beta = res.get("worldlines", {}).get("worldline_beta") or {}
                    jaccard = c_diff.get("selection_jaccard_similarity")
                    depth_delta = None
                    if "causal_depth_score_beta" in c_diff and "causal_depth_score_alpha" in c_diff:
                        depth_delta = round(c_diff["causal_depth_score_beta"] - c_diff["causal_depth_score_alpha"], 2)

                    history_items.append({
                        "run_id": r_id,
                        "timestamp": res.get("timestamp"),
                        "lca_event_id": res.get("lca_event_id"),
                        "candidate_pool_cas_id": res.get("candidate_pool_cas_id"),
                        "alpha_item_count": w_alpha.get("item_count", len(w_alpha.get("items", []))),
                        "beta_item_count": w_beta.get("item_count", len(w_beta.get("items", []))),
                        "jaccard_similarity": jaccard,
                        "depth_delta": depth_delta,
                        "status": "success",
                    })
                else:
                    history_items.append({
                        "run_id": r_id,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "status": "partial",
                    })

            self._send_json({"total": total, "offset": offset, "limit": limit, "runs": history_items})
            return

        if path.startswith("/api/news/worldlines/"):
            sub = path[len("/api/news/worldlines/") :]
            if sub.endswith("/diff"):
                r_id = sub[:-5]
                data = self._extract_news_digest_response(r_id)
                if data and data.get("causal_diff"):
                    self._send_json(data["causal_diff"])
                else:
                    self._send_error(f"Diff report not found for run '{r_id}'", status=404)
                return
            else:
                r_id = urllib.parse.unquote(sub)
                data = self._extract_news_digest_response(r_id)
                if data:
                    self._send_json(data)
                else:
                    self._send_error(f"Worldline run '{r_id}' not found", status=404)
                return

        # 3. Runs List & Details (supporting test_server.py)
        if path == "/api/runs":
            runs = self.storage.list_runs()
            run_summaries = []
            for r in runs:
                trace = self.storage.get_trace(r)
                title = "Chronicle Run"
                status = "success"
                for ev in trace.events:
                    if "title" in ev.metadata:
                        title = ev.metadata["title"]
                    if ev.status == EventStatus.FAILURE:
                        status = "failure"
                run_summaries.append({
                    "run_id": r,
                    "title": title,
                    "event_count": len(trace.events),
                    "status": status,
                    "created_at": trace.events[0].timestamp if trace.events else "",
                })
            self._send_json({"runs": run_summaries})
            return

        if path.startswith("/api/runs/"):
            rest = path[len("/api/runs/") :]
            parts = rest.split("/")
            r_id = urllib.parse.unquote(parts[0])

            runs = self.storage.list_runs()
            if r_id not in runs:
                self._send_error(f"Run '{r_id}' not found", status=404)
                return

            analyzer = TraceAnalyzer.from_storage(self.storage, r_id)

            if len(parts) == 1:
                # GET /api/runs/{run_id}
                self._send_json({
                    "run_id": r_id,
                    "total_events": analyzer.event_count,
                    "stages": analyzer.get_stage_summaries(),
                    "roots": [e.event_id for e in analyzer.get_roots()],
                    "leaves": [e.event_id for e in analyzer.get_leaves()],
                })
                return

            sub = parts[1]
            if sub == "tree":
                # GET /api/runs/{run_id}/tree (Optimized single-pass collection)
                nodes = []
                edges = []
                artifacts_set = set()
                stages_map = {}

                for ev in analyzer.trace.events:
                    st_id = ev.stage_id
                    if st_id not in stages_map:
                        stages_map[st_id] = {
                            "stage_id": st_id,
                            "event_count": 0,
                            "first_event_at": ev.timestamp,
                            "last_event_at": ev.timestamp,
                            "status": "success",
                        }
                    stages_map[st_id]["event_count"] += 1
                    stages_map[st_id]["last_event_at"] = ev.timestamp

                    nodes.append({
                        "id": ev.event_id,
                        "label": ev.event_type.value,
                        "stage": ev.stage_id,
                        "agent": ev.agent_name or ev.agent_id,
                        "status": ev.status.value,
                    })
                    for pid in ev.parent_event_ids:
                        edges.append({"from": pid, "to": ev.event_id, "type": "causal"})
                    for art_out in ev.output_artifact_ids:
                        nodes.append({"id": art_out, "label": "artifact", "type": "artifact"})
                        edges.append({"from": ev.event_id, "to": art_out, "type": "artifact_output"})
                        artifacts_set.add(art_out)
                    for art_inp in ev.input_artifact_ids:
                        edges.append({"from": art_inp, "to": ev.event_id, "type": "artifact_input"})

                self._send_json({
                    "run_id": r_id,
                    "event_count": analyzer.event_count,
                    "nodes": nodes,
                    "edges": edges,
                    "artifacts": list(artifacts_set),
                    "stages": list(stages_map.values()),
                })
                return

            if sub == "timeline":
                # GET /api/runs/{run_id}/timeline
                stages = []
                for s in analyzer.get_stage_summaries():
                    s_id = s["stage_id"]
                    evs = analyzer.trace.get_events_by_stage(s_id)
                    spans = []
                    for ev in evs:
                        if ev.tool_call:
                            spans.append({
                                "event_id": ev.event_id,
                                "tool_name": ev.tool_call.tool_name,
                                "duration_ms": ev.tool_call.duration_ms or 0,
                            })
                        elif ev.output_artifact_ids:
                            spans.append({
                                "event_id": ev.event_id,
                                "artifact_ids": ev.output_artifact_ids,
                            })
                    stages.append({
                        "stage_id": s_id,
                        "event_count": len(evs),
                        "spans": spans or [{"event_id": evs[0].event_id}] if evs else [],
                    })

                self._send_json({
                    "run_id": r_id,
                    "schema_version": "v0.1",
                    "stages": stages,
                })
                return

            if sub == "events":
                # GET /api/runs/{run_id}/events
                stage_filter = query.get("stage_id", [None])[0]
                limit_val = query.get("limit", [None])[0]
                evs = analyzer.trace.events
                if stage_filter is not None:
                    evs = [e for e in evs if str(e.stage_id) == str(stage_filter)]
                total_evs = len(evs)
                if limit_val is not None:
                    evs = evs[: int(limit_val)]
                self._send_json({"total": total_evs, "events": [e.model_dump() for e in evs]})
                return

        # 4. Single Event Endpoint
        if path.startswith("/api/events/"):
            ev_id = urllib.parse.unquote(path[len("/api/events/") :])
            for r_id in self.storage.list_runs():
                trace = self.storage.get_trace(r_id)
                ev = trace.get_event(ev_id)
                if ev:
                    self._send_json(ev.model_dump())
                    return
            self._send_error(f"Event '{ev_id}' not found", status=404)
            return

        # 5. Execution Trace DAG (Tree endpoints)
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

        # 6. Branches List
        if path == "/api/tree/branches":
            run_id = query.get("run_id", [None])[0]
            status_filter = query.get("status", [None])[0]
            branches = self.branch_manager.list_branches(run_id=run_id, status=status_filter)
            self._send_json({"branches": [b.model_dump() for b in branches]})
            return

        # 7. Branch Details or Causal Diff
        if path.startswith("/api/tree/branches/"):
            sub_path = path[len("/api/tree/branches/") :]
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

            branch_id = urllib.parse.unquote(sub_path)
            branch = self.branch_manager.get_branch(branch_id)
            if branch:
                self._send_json(branch.model_dump())
            else:
                self._send_error(f"Branch '{branch_id}' not found", status=404)
            return

        # 8. Replay Session Detail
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

        # 9. Artifact Content & Lineage (supporting test_server.py and CAS store)
        if path.startswith("/api/artifacts/"):
            sub_art = path[len("/api/artifacts/") :]
            # Handle /api/artifacts/{id}/content or /api/artifacts/{id}/lineage
            if sub_art.endswith("/content"):
                art_id = urllib.parse.unquote(sub_art[:-8])
                raw_flag = query.get("raw", ["false"])[0].lower() in ("1", "true")
                content = None
                exists = False

                # Try CAS retrieval directly
                try:
                    content = self.cas.retrieve_text(art_id)
                    exists = True
                except Exception:
                    pass

                # If not found directly, look up producing event in traces
                if not exists:
                    for r in self.storage.list_runs():
                        tr = self.storage.get_trace(r)
                        for ev in tr.events:
                            if art_id in ev.output_artifact_ids:
                                for out_a in ev.output_artifact_ids:
                                    try:
                                        content = self.cas.retrieve_text(out_a)
                                        exists = True
                                        break
                                    except Exception:
                                        pass
                            if exists:
                                break
                        if exists:
                            break

                if not exists:
                    self._send_error(f"Artifact '{art_id}' not found", status=404)
                    return

                if raw_flag:
                    body = content.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/markdown; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                else:
                    self._send_json({
                        "artifact_id": art_id,
                        "content": content,
                        "is_binary": False,
                        "exists": True,
                    })
                    return

            if sub_art.endswith("/lineage"):
                art_id = urllib.parse.unquote(sub_art[:-8])
                # Find run producing artifact
                found_trace = None
                producing_ev = None
                antecedents = []

                for r in self.storage.list_runs():
                    tr = self.storage.get_trace(r)
                    for ev in tr.events:
                        if art_id in ev.output_artifact_ids:
                            found_trace = tr
                            producing_ev = ev
                            antecedents = list(ev.input_artifact_ids)
                            break
                    if found_trace:
                        break

                if not found_trace:
                    self._send_error(f"Lineage for '{art_id}' not found", status=404)
                    return

                tree = ChronicleTree(found_trace)
                node = tree.build_lineage_tree(art_id)

                def _flatten_nodes(n):
                    res = [n.model_dump()]
                    for p in n.parents:
                        res.extend(_flatten_nodes(p))
                    return res

                self._send_json({
                    "artifact_id": art_id,
                    "antecedent_artifacts": antecedents,
                    "producing_event": producing_ev.model_dump() if producing_ev else None,
                    "nodes": _flatten_nodes(node),
                })
                return

            # Direct CAS retrieval: /api/artifacts/{hash}
            art_hash = urllib.parse.unquote(sub_art)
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

        # 10. Server-Sent Events (SSE) Stream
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
                init_msg = f"event: connected\ndata: {json.dumps({'status': 'connected', 'timestamp': time.time()})}\n\n"
                self.wfile.write(init_msg.encode("utf-8"))
                self.wfile.flush()

                while True:
                    try:
                        msg = client_queue.get(timeout=20.0)
                        self.wfile.write(msg)
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": heartbeat\n\n")
                        self.wfile.flush()
            except (ConnectionResetError, BrokenPipeError, Exception):
                pass
            finally:
                with _SSE_LOCK:
                    _SSE_CLIENTS.discard(client_queue)
            return

        # 11. Dashboard UI Index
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

        # 0. Debate Tree Endpoints
        if path == "/api/debate/trees/create":
            if not self.debate_engine:
                self._send_error("Debate engine not initialized", status=500)
                return
            topic = body.get("topic")
            root_context_event_id = body.get("root_context_event_id", f"ev_lca_{uuid.uuid4().hex[:6]}")
            participants_raw = body.get("participants")
            participants = None
            if participants_raw:
                try:
                    participants = [DebatePersona.model_validate(p) for p in participants_raw]
                except Exception:
                    participants = None
            max_rounds = int(body.get("max_rounds", 3))
            tree_id = body.get("tree_id")
            metadata = body.get("metadata", {})

            if not topic:
                self._send_error("Missing required field 'topic'", status=400)
                return

            try:
                tree = self.debate_engine.create_debate_tree(
                    topic=topic,
                    root_context_event_id=root_context_event_id,
                    participants=participants,
                    max_rounds=max_rounds,
                    tree_id=tree_id,
                    metadata=metadata,
                )
                res = tree.model_dump()
                broadcast_sse("debate_tree_created", res)
                self._send_json(res, status=201)
            except Exception as e:
                self._send_error(f"Failed to create debate tree: {e}", status=400)
            return

        if path.startswith("/api/debate/trees/"):
            sub = path[len("/api/debate/trees/") :]
            if not self.debate_engine:
                self._send_error("Debate engine not initialized", status=500)
                return

            if sub.endswith("/fork"):
                t_id = urllib.parse.unquote(sub[:-5])
                src_node = body.get("source_node_id")
                author = body.get("author_persona_id", "persona_tanuki")
                claim = body.get("claim_summary")
                detailed_arg = body.get("detailed_argument", "")
                mod_params = body.get("modified_params", {})
                reason = body.get("reason", "")
                metrics_raw = body.get("metrics")
                metrics = NodeMetrics.model_validate(metrics_raw) if metrics_raw else None
                node_id = body.get("node_id")

                if not claim:
                    self._send_error("Missing required field 'claim_summary'", status=400)
                    return

                try:
                    node = self.debate_engine.fork_debate_hypothesis(
                        tree_id=t_id,
                        source_node_id=src_node,
                        author_persona_id=author,
                        claim_summary=claim,
                        detailed_argument=detailed_arg,
                        modified_params=mod_params,
                        reason=reason,
                        metrics=metrics,
                        node_id=node_id,
                    )
                    res = node.model_dump()
                    broadcast_sse("debate_node_added", {"tree_id": t_id, "node": res})
                    self._send_json(res, status=201)
                except Exception as e:
                    self._send_error(f"Debate fork failed: {e}", status=400)
                return

            if sub.endswith("/step"):
                t_id = urllib.parse.unquote(sub[:-5])
                try:
                    if body.get("autonomous") or not body.get("node_type"):
                        node = self.debate_engine.run_autonomous_step(
                            tree_id=t_id,
                            target_persona_id=body.get("target_persona_id"),
                        )
                    else:
                        node_type_str = body.get("node_type")
                        node_type = DebateNodeType(node_type_str)
                        author = body.get("author_persona_id", "persona_homura")
                        parent_ids = body.get("parent_node_ids", [])
                        claim = body.get("claim_summary", "")
                        detailed_arg = body.get("detailed_argument", "")
                        metrics_raw = body.get("metrics")
                        metrics = NodeMetrics.model_validate(metrics_raw) if metrics_raw else None
                        node_id = body.get("node_id")

                        node = self.debate_engine.step_debate(
                            tree_id=t_id,
                            node_type=node_type,
                            author_persona_id=author,
                            parent_node_ids=parent_ids,
                            claim_summary=claim,
                            detailed_argument=detailed_arg,
                            metrics=metrics,
                            node_id=node_id,
                        )
                    res = node.model_dump()
                    broadcast_sse("debate_step_executed", {"tree_id": t_id, "node": res})
                    self._send_json(res, status=201)
                except Exception as e:
                    self._send_error(f"Debate step failed: {e}", status=400)
                return

            if sub.endswith("/replay"):
                t_id = urllib.parse.unquote(sub[:-7])
                mode = body.get("mode", "virtual_deterministic")
                try:
                    replay_res = self.debate_engine.replay_debate_tree(t_id, mode=mode)
                    broadcast_sse("debate_replayed", replay_res)
                    self._send_json(replay_res, status=200)
                except Exception as e:
                    self._send_error(f"Debate replay failed: {e}", status=400)
                return

        # 1. News Replay: POST /api/news/worldlines/replay
        if path == "/api/news/worldlines/replay":
            run_id = body.get("run_id")
            if not run_id:
                runs = self.storage.list_runs()
                run_id = runs[0] if runs else None

            if not run_id:
                self._send_error("No run_id specified and no runs exist.", status=400)
                return

            from .tanuki_news_pipeline import TanukiNewsForkPipeline
            pipeline = TanukiNewsForkPipeline(storage=self.storage, cas=self.cas, branch_engine=self.branch_manager.engine if hasattr(self.branch_manager, "engine") else None)
            try:
                new_run_id = f"news_replay_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
                d_a, d_b, rep, tr = pipeline.run_fork_replay_experiment(run_id=new_run_id)
                res = {
                    "status": "success",
                    "original_run_id": run_id,
                    "replayed_run_id": new_run_id,
                    "worldlines": {
                        "worldline_alpha": d_a.model_dump(),
                        "worldline_beta": d_b.model_dump(),
                    },
                    "causal_diff": rep.model_dump(),
                }
                broadcast_sse("news_replayed", res)
                self._send_json(res, status=201)
            except Exception as e:
                self._send_error(f"News replay failed: {e}", status=400)
            return

        # 2. Fork Branch: POST /api/tree/fork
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

        # 3. Start Replay Session: POST /api/tree/replay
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

        # 4. Step Replay Session: POST /api/tree/replay/{session_id}/step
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

        # 5. Falsify Branch: POST /api/tree/branches/{branch_id}/falsify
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

        # 6. Merge Branch: POST /api/tree/branches/{branch_id}/merge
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
        debate_engine: Optional[DebateEngine] = None,
    ):
        self.host = host
        self.port = port
        self.storage = storage or get_storage("sqlite")
        self.cas = cas or CASStore()
        self.branch_manager = BranchManager(self.storage, self.cas)
        self.replay_engine = ReplayEngine(self.storage, self.cas, self.branch_manager)
        self.debate_engine = debate_engine or DebateEngine(self.storage, self.cas)

        # Inject singletons into request handler
        ChronicleAPIHandler.storage = self.storage
        ChronicleAPIHandler.cas = self.cas
        ChronicleAPIHandler.branch_manager = self.branch_manager
        ChronicleAPIHandler.replay_engine = self.replay_engine
        ChronicleAPIHandler.debate_engine = self.debate_engine

        self.httpd = ThreadedHTTPServer((self.host, self.port), ChronicleAPIHandler)
        self.port = self.httpd.server_address[1]  # Support port=0 (dynamic assignment)
        self._thread: Optional[threading.Thread] = None

    def start(self, background: bool = False, block: bool = True) -> None:
        """Start the server."""
        print(f"[TANUKI Chronicle] Server listening on http://{self.host}:{self.port}")
        if background or not block:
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
