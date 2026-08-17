/**
 * TANUKI Chronicle - Core Data Model & Type Definitions (v0.1)
 * 
 * Defines the formal types for Event Log, Execution Trace DAG, 
 * and Artifact Lineage (Merkle Provenance).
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
