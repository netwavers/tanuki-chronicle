"""
Command-line interface for TANUKI Chronicle.
"""

from __future__ import annotations
import argparse
import json
import sys
from typing import Optional

from .branch import BranchManager
from .cas import CASStore
from .logger import ChronicleLogger
from .models import EventType, EventStatus, BranchStatus, ReplayMode
from .replay import ReplayEngine
from .server import ChronicleServer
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
        default="sqlite",
        help="Storage backend type (default: sqlite)",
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

    # serve command
    serve_parser = subparsers.add_parser("serve", help="Start World Tree Web Dashboard and REST/SSE Server")
    serve_parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    serve_parser.add_argument("--port", type=int, default=8080, help="Bind port (default: 8080)")

    # branches command
    branches_parser = subparsers.add_parser("branches", help="List hypothesis branches")
    branches_parser.add_argument("--run-id", help="Filter by run ID")
    branches_parser.add_argument("--status", help="Filter by branch status")

    # fork command
    fork_parser = subparsers.add_parser("fork", help="Fork a new hypothesis branch from a node")
    fork_parser.add_argument("--run-id", required=True, help="Run ID")
    fork_parser.add_argument("--source-event-id", required=True, help="Fork point event ID")
    fork_parser.add_argument("--label", required=True, help="Hypothesis label/title")
    fork_parser.add_argument("--details", help="Hypothesis details")
    fork_parser.add_argument("--diff-json", help="Causal diff JSON string")
    fork_parser.add_argument("--agent-id", default="cli", help="Creator agent ID")

    # diff command
    diff_parser = subparsers.add_parser("diff", help="Calculate causal diff and LCA between branches")
    diff_parser.add_argument("branch_a", help="First branch ID")
    diff_parser.add_argument("branch_b", help="Second branch ID")
    diff_parser.add_argument("--run-id", help="Run ID")

    # replay command
    replay_parser = subparsers.add_parser("replay", help="Replay execution trace step-by-step")
    replay_parser.add_argument("--run-id", required=True, help="Source run ID")
    replay_parser.add_argument("--branch-id", default="main", help="Source branch ID")
    replay_parser.add_argument("--target-event-id", help="Target event ID")
    replay_parser.add_argument("--mode", default="virtual_deterministic", choices=["virtual_deterministic", "live_divergence"])

    # falsify command
    falsify_parser = subparsers.add_parser("falsify", help="Mark a hypothesis branch as falsified")
    falsify_parser.add_argument("branch_id", help="Branch ID to falsify")
    falsify_parser.add_argument("--evidence", required=True, help="Falsification evidence note")
    falsify_parser.add_argument("--artifact-id", help="Evidence artifact ID")

    # merge command
    merge_parser = subparsers.add_parser("merge", help="Merge a hypothesis branch into target branch")
    merge_parser.add_argument("source_branch_id", help="Source branch ID")
    merge_parser.add_argument("--target-branch-id", default="main", help="Target branch ID (default: main)")
    merge_parser.add_argument("--rationale", required=True, help="Decision rationale for merge")
    merge_parser.add_argument("--reviewer-id", default="cli", help="Reviewing agent ID")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    storage = get_storage(
        backend_type=args.storage_type,
        runs_dir=args.runs_dir,
        db_path=args.db_path,
    )
    cas = CASStore()
    branch_mgr = BranchManager(storage, cas)
    replay_engine = ReplayEngine(storage, cas, branch_mgr)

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

        elif args.command == "serve":
            server = ChronicleServer(
                host=args.host,
                port=args.port,
                storage=storage,
                cas=cas,
            )
            server.start(background=False)

        elif args.command == "branches":
            branches = branch_mgr.list_branches(run_id=args.run_id, status=args.status)
            if not branches:
                print("No hypothesis branches found.")
            else:
                print(f"Hypothesis Branches ({len(branches)}):")
                for b in branches:
                    print(f" - [{b.status.value.upper()}] {b.branch_id}: {b.hypothesis_label} (fork from {b.fork_point_event_id[:8]})")

        elif args.command == "fork":
            diff_obj = json.loads(args.diff_json) if args.diff_json else None
            branch = branch_mgr.fork_branch(
                run_id=args.run_id,
                source_event_id=args.source_event_id,
                hypothesis_label=args.label,
                hypothesis_details=args.details,
                causal_diff=diff_obj,
                created_by_agent_id=args.agent_id,
            )
            print(f"Hypothesis Branch Created: {branch.branch_id}")
            print(f" - Fork Point: {branch.fork_point_event_id}")
            print(f" - Status: {branch.status.value}")

        elif args.command == "diff":
            diff_res = branch_mgr.get_causal_diff(args.branch_a, args.branch_b, run_id=args.run_id)
            print(f"Causal Diff: {args.branch_a} vs {args.branch_b}")
            print(f" - Lowest Common Ancestor (LCA): {diff_res.lca_event_id}")
            print(f" - Branch A ({args.branch_a}): {diff_res.branch_a.get('events_count')} events")
            print(f" - Branch B ({args.branch_b}): {diff_res.branch_b.get('events_count')} events")
            print(f" - Added Artifacts in B: {diff_res.artifact_diff.get('added')}")
            print(f" - Removed Artifacts from A: {diff_res.artifact_diff.get('removed')}")

        elif args.command == "replay":
            session = replay_engine.start_session(
                source_run_id=args.run_id,
                source_branch_id=args.branch_id,
                target_event_id=args.target_event_id,
                mode=ReplayMode(args.mode),
            )
            timeline = replay_engine.get_timeline(session.replay_session_id)
            print(f"Replay Session Initialized: {session.replay_session_id} ({len(timeline)} steps)")
            step_num = 1
            while session.status.value != "completed":
                ev, session = replay_engine.step(session.replay_session_id)
                if ev:
                    print(f" [{step_num}/{len(timeline)}] Event {ev.event_id[:8]} ({ev.event_type.value}) - Stage {ev.stage_id}")
                    step_num += 1
            print("Replay completed successfully.")

        elif args.command == "falsify":
            branch = branch_mgr.falsify_branch(
                branch_id=args.branch_id,
                falsification_evidence=args.evidence,
                evidence_artifact_id=args.artifact_id,
            )
            print(f"Branch '{branch.branch_id}' marked as FALSIFIED.")
            print(f"Evidence: {branch.falsification_evidence}")

        elif args.command == "merge":
            merge_record = branch_mgr.merge_branch(
                source_branch_id=args.source_branch_id,
                target_branch_id=args.target_branch_id,
                decision_rationale=args.rationale,
                reviewed_by_agent_id=args.reviewer_id,
            )
            print(f"Branch '{merge_record.source_branch_id}' merged into '{merge_record.target_branch_id}'.")
            print(f"Merge Event ID: {merge_record.merge_event_id}")

    finally:
        storage.close()


if __name__ == "__main__":
    main()
