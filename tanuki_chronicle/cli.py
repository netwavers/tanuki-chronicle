"""
Command-line interface for TANUKI Chronicle.
"""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from typing import Optional

from .cas import CASStore
from .exporter import export_standalone_html
from .logger import ChronicleLogger
from .models import EventType, EventStatus
from .server import start_dashboard_server
from .storage import get_storage
from .trace import TraceAnalyzer


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="tanuki-chronicle",
        description="TANUKI Chronicle - Knowledge & Hypothesis World Tree Data Plane",
    )
    parser.add_argument(
        "--storage-type",
        choices=["jsonl", "sqlite", "dual"],
        default="jsonl",
        help="Storage backend type (default: jsonl)",
    )
    parser.add_argument(
        "--runs-dir",
        default=".chronicle/runs",
        help="Runs storage directory (default: .chronicle/runs)",
    )
    parser.add_argument(
        "--db-path",
        default=".chronicle/chronicle.db",
        help="SQLite database path (default: .chronicle/chronicle.db)",
    )
    parser.add_argument(
        "--cas-dir",
        default=".chronicle/artifacts",
        help="CAS storage directory (default: .chronicle/artifacts)",
    )

    subparsers = parser.add_subparsers(dest="command", help="Sub-commands")

    # runs command
    subparsers.add_parser("runs", help="List all recorded run IDs")

    # trace command
    trace_parser = subparsers.add_parser("trace", help="Show execution trace summary for a run")
    trace_parser.add_argument("run_id", help="Run ID to inspect")
    trace_parser.add_argument("--format", choices=["markdown", "json", "mermaid"], default="markdown")

    # events command
    events_parser = subparsers.add_parser("events", help="Dump events for a run")
    events_parser.add_argument("run_id", help="Run ID")
    events_parser.add_argument("--stage", help="Filter by stage ID")
    events_parser.add_argument("--limit", type=int, help="Limit number of events")

    # log command
    log_parser = subparsers.add_parser("log", help="Record a single event")
    log_parser.add_argument("--run-id", required=True, help="Run ID")
    log_parser.add_argument("--stage-id", default="1", help="Stage ID")
    log_parser.add_argument("--agent-id", default="cli", help="Agent ID")
    log_parser.add_argument("--agent-name", help="Agent Persona Name")
    log_parser.add_argument("--event-type", required=True, choices=[e.value for e in EventType])
    log_parser.add_argument("--status", default="success", choices=[s.value for s in EventStatus])
    log_parser.add_argument("--parent-event-id", action="append", dest="parent_event_ids", help="Parent event ID(s)")
    log_parser.add_argument("--input-artifact-id", action="append", dest="input_artifact_ids", help="Input artifact ID(s)")
    log_parser.add_argument("--output-artifact-id", action="append", dest="output_artifact_ids", help="Output artifact ID(s)")
    log_parser.add_argument("--meta", help="JSON metadata string")

    # verify command
    verify_parser = subparsers.add_parser("verify", help="Verify trace integrity and DAG validity")
    verify_parser.add_argument("run_id", help="Run ID")

    # dashboard command
    dash_parser = subparsers.add_parser("dashboard", help="Start World Tree interactive Web Dashboard")
    dash_parser.add_argument("--host", default="127.0.0.1", help="Server host (default: 127.0.0.1)")
    dash_parser.add_argument("--port", type=int, default=8080, help="Server port (default: 8080)")
    dash_parser.add_argument("--open", action="store_true", help="Open browser automatically")

    # export-html command
    export_parser = subparsers.add_parser("export-html", help="Export standalone self-contained HTML dashboard")
    export_parser.add_argument("run_id", help="Run ID to export")
    export_parser.add_argument("--output", "-o", help="Output HTML file path (default: <run_id>_dashboard.html)")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    storage = get_storage(
        backend_type=args.storage_type,
        runs_dir=args.runs_dir,
        db_path=args.db_path,
    )
    cas = CASStore(base_dir=args.cas_dir) if Path(args.cas_dir).exists() else None

    try:
        if args.command == "runs":
            runs = storage.list_runs()
            if not runs:
                print("No runs found in storage.")
            else:
                print(f"Recorded runs ({len(runs)}):")
                for r in runs:
                    print(f" - {r}")

        elif args.command == "trace":
            analyzer = TraceAnalyzer.from_storage(storage, args.run_id)
            if analyzer.event_count == 0:
                print(f"No events found for run '{args.run_id}'.")
                sys.exit(1)

            if args.format == "markdown":
                print(analyzer.to_summary_markdown())
            elif args.format == "mermaid":
                print(analyzer.to_mermaid_dag())
            elif args.format == "json":
                print(analyzer.trace.model_dump_json(indent=2))

        elif args.command == "events":
            events = storage.get_events(run_id=args.run_id, stage_id=args.stage, limit=args.limit)
            for ev in events:
                print(ev.to_json_line())

        elif args.command == "log":
            meta = json.loads(args.meta) if args.meta else {}
            logger = ChronicleLogger(
                run_id=args.run_id,
                stage_id=args.stage_id,
                agent_id=args.agent_id,
                agent_name=args.agent_name,
                storage=storage,
                cas=cas,
            )
            ev = logger.record_event(
                event_type=args.event_type,
                status=EventStatus(args.status),
                parent_event_ids=args.parent_event_ids,
                input_artifact_ids=args.input_artifact_ids,
                output_artifact_ids=args.output_artifact_ids,
                metadata=meta,
            )
            print(f"Event recorded successfully: {ev.event_id}")

        elif args.command == "verify":
            analyzer = TraceAnalyzer.from_storage(storage, args.run_id)
            print(f"Verifying Run: {args.run_id} ({analyzer.event_count} events)")
            if analyzer.event_count == 0:
                print("FAILED: No events in trace.")
                sys.exit(1)

            dag = analyzer.trace.get_dag()
            sorted_events = analyzer.trace.topological_sort()
            print(f"DAG Topological Sort: OK ({len(sorted_events)} events sorted)")
            roots = analyzer.get_roots()
            leaves = analyzer.get_leaves()
            print(f"Roots: {len(roots)}, Leaves: {len(leaves)}")
            print("Status: VALID")

        elif args.command == "dashboard":
            server = start_dashboard_server(
                storage=storage,
                cas=cas,
                host=args.host,
                port=args.port,
                open_browser=args.open,
            )
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("\nStopping World Tree Dashboard...")
            finally:
                server.server_close()

        elif args.command == "export-html":
            out_file = args.output or f"{args.run_id}_dashboard.html"
            print(f"Exporting standalone HTML dashboard for run '{args.run_id}' -> {out_file}...")
            export_standalone_html(
                trace_or_storage=storage,
                run_id=args.run_id,
                output_path=out_file,
            )
            print(f"Export completed successfully: {out_file}")

    finally:
        storage.close()


if __name__ == "__main__":
    main()
