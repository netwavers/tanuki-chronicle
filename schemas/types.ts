/**
 * TANUKI Chronicle - Core Data Model & Type Definitions (v0.2 / Stage 8)
 * 
 * Defines the formal types for Event Log, Execution Trace DAG, 
 * Artifact Lineage (Merkle Provenance), and Hypothesis World Tree (Branching & Replay).
 */

export type EventStatus = 
  | 'in_progress'
  | 'success'
  | 'failure'
  | 'retried'
  | 'skipped'
  | 'blocked';

export type EventType =
  | 'task_init'
  | 'stage_transition'
  | 'agent_invoked'
  | 'tool_call_started'
  | 'tool_call_completed'
  | 'artifact_created'
  | 'artifact_consumed'
  | 'artifact_updated'
  | 'review_evaluated'
  | 'hypothesis_branched'
  | 'branch_merged'
  | 'failure_captured'
  | 'task_completed';

export type BranchStatus =
  | 'active'
  | 'converged'
  | 'falsified'
  | 'merged'
  | 'abandoned';

export type ReplayMode =
  | 'virtual_deterministic'
  | 'live_divergence';

export type ReplayStatus =
  | 'initialized'
  | 'playing'
  | 'paused'
  | 'completed'
  | 'aborted';

export type MergeStrategy =
  | 'fast_forward'
  | 'three_way_causal_merge'
  | 'squash_lineage';

export interface ToolCallPayload {
  tool_name: string;
  call_id?: string;
  arguments?: Record<string, unknown>;
  result_summary?: string;
  duration_ms?: number;
  error?: string | null;
  [key: string]: unknown;
}

export interface WorldTreeContext {
  branch_id?: string;
  hypothesis_id?: string;
  commit_id?: string;
  parent_commit_ids?: string[];
  falsification_note?: string;
  [key: string]: unknown;
}

export interface TanukiChronicleEvent {
  /** Globally unique event identifier (UUID v4 or ULID) */
  event_id: string;
  /** Top-level task or run identifier */
  run_id: string;
  /** Stage identifier or sequential index */
  stage_id: string | number;
  /** Identifier or UUID of executing agent */
  agent_id: string;
  /** Human-readable name or persona role */
  agent_name?: string;
  /** Direct causal ancestor (Backwards compatibility scalar) */
  parent_event_id?: string | null;
  /** Antecedent event IDs forming DAG (Fan-in / Join) */
  parent_event_ids?: string[];
  /** Lifecycle event discriminator */
  event_type: EventType;
  /** RFC 3339 / ISO 8601 UTC timestamp */
  timestamp: string;
  /** Single input artifact ID (scalar alias) */
  input_artifact_id?: string | null;
  /** Input artifact IDs / Content-addressed hashes (CAS) */
  input_artifact_ids?: string[];
  /** Single output artifact ID (scalar alias) */
  output_artifact_id?: string | null;
  /** Output artifact IDs / Content-addressed hashes (CAS) */
  output_artifact_ids?: string[];
  /** Tool invocation payload */
  tool_call?: ToolCallPayload | null;
  /** Terminal or intermediate state */
  status: EventStatus;
  /** World Tree evolutionary branch context */
  world_tree?: WorldTreeContext | null;
  /** Arbitrary domain metadata */
  metadata?: Record<string, unknown>;
}

export interface ArtifactNode {
  artifact_id: string;
  content_hash: string; // e.g. sha256:...
  uri: string;
  name: string;
  mime_type: string;
  size_bytes: number;
  created_at: string;
  created_by_event_id: string;
  derived_from_artifact_ids: string[];
  metadata?: Record<string, unknown>;
}

export interface ExecutionTraceSpan {
  span_id: string;
  run_id: string;
  stage_id: string | number;
  agent_id: string;
  parent_span_id?: string | null;
  start_time: string;
  end_time?: string;
  events: TanukiChronicleEvent[];
  status: EventStatus;
}

export interface CausalDiffRecord {
  modified_params?: Record<string, unknown>;
  injected_artifact_ids?: string[];
  overridden_tool_call?: Record<string, unknown> | null;
  reason?: string;
  [key: string]: unknown;
}

export interface HypothesisBranch {
  branch_id: string;
  run_id: string;
  parent_branch_id: string | null;
  fork_point_event_id: string;
  fork_point_timestamp: string;
  hypothesis_label: string;
  hypothesis_details?: string | null;
  causal_diff: CausalDiffRecord;
  status: BranchStatus;
  falsification_evidence?: string | null;
  head_event_id?: string | null;
  merkle_root_hash?: string | null;
  created_by_agent_id: string;
  created_at: string;
  updated_at: string;
  metadata?: Record<string, unknown>;
}

export interface ReplaySession {
  replay_session_id: string;
  source_run_id: string;
  source_branch_id: string;
  start_event_id: string;
  target_event_id?: string | null;
  current_event_id: string;
  mode: ReplayMode;
  step_delay_ms?: number;
  status: ReplayStatus;
  created_at: string;
}

export interface ForkRequest {
  run_id: string;
  source_event_id: string;
  source_branch_id?: string | null;
  hypothesis_label: string;
  hypothesis_details?: string | null;
  causal_diff?: CausalDiffRecord;
  created_by_agent_id: string;
}

export interface BranchMergeRequest {
  target_branch_id: string;
  merge_strategy?: MergeStrategy;
  decision_rationale: string;
  reviewed_by_agent_id: string;
}

export interface BranchDiffResponse {
  lca_event_id: string;
  branch_a: {
    branch_id: string;
    events_count: number;
    head_event_id?: string | null;
  };
  branch_b: {
    branch_id: string;
    events_count: number;
    head_event_id?: string | null;
  };
  artifact_diff: {
    added: string[];
    removed: string[];
    modified: string[];
  };
}
