"""
Command-line interface for TANUKI Chronicle.
"""

from __future__ import annotations
import argparse
import json
import sys
from typing import Optional

from .cas import CASStore
from .logger import ChronicleLogger
from .models import EventType, EventStatus
from .storage import get_storage
from .trace import TraceAnalyzer
from .tree import ChronicleTree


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

    subparsers = parser.add_subparsers(dest="command", help="Sub-commands")

    # runs command
    subparsers.add_parser("runs", help="List all recorded run IDs")

    # trace command
    trace_parser = subparsers.add_parser("trace", help="Show execution trace summary for a run")
    trace_parser.add_argument("run_id", help="Run ID to inspect")
    trace_parser.add_argument("--format", choices=["markdown", "json", "mermaid", "tree"], default="markdown")

    # lineage command
    lineage_parser = subparsers.add_parser("lineage", help="Inspect and dump artifact lineage tree")
    lineage_parser.add_argument("run_id", help="Run ID to inspect")
    lineage_parser.add_argument("artifact_id", nargs="?", default=None, help="Target Artifact ID (default: terminal artifact)")
    lineage_parser.add_argument("--format", choices=["text", "markdown", "mermaid", "json"], default="text")

    # tree command
    tree_parser = subparsers.add_parser("tree", help="Visual tree dump for run artifacts")
    tree_parser.add_argument("run_id", help="Run ID")
    tree_parser.add_argument("--artifact-id", help="Target Artifact ID")
    tree_parser.add_argument("--format", choices=["text", "markdown", "mermaid", "json"], default="text")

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

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    storage = get_storage(
        backend_type=args.storage_type,
        runs_dir=args.runs_dir,
        db_path=args.db_path,
    )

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
            elif args.format == "tree":
                tree = ChronicleTree(analyzer.trace)
                print(tree.dump())

        elif args.command in ("lineage", "tree"):
            tree = ChronicleTree.from_storage(storage, args.run_id)
            art_id = getattr(args, "artifact_id", None)
            output = tree.dump(artifact_id=art_id, format=args.format)
            print(output)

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

    finally:
        storage.close()


if __name__ == "__main__":
    main()
