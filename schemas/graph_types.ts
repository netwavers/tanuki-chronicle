/**
 * TANUKI Chronicle - World Tree Graph Visualization Protocol Types (v0.1)
 * 
 * Defines the contract and data transfer objects (DTOs) for the Web Dashboard,
 * REST APIs, and SSE event streaming.
 */

import { EventStatus, EventType, ToolCallPayload, WorldTreeContext } from './types';

export type NodeType =
  | 'event'
  | 'artifact'
  | 'stage'
  | 'hypothesis_branch'
  | 'decision'
  | 'cluster';

export type EdgeType =
  | 'causal'
  | 'artifact_input'
  | 'artifact_output'
  | 'derivation'
  | 'branch_fork'
  | 'branch_merge';

export interface GraphNode {
  /** Unique identifier of node (Event UUID, Artifact CAS hash, Stage ID) */
  id: string;
  /** Semantic node category */
  type: NodeType;
  /** Primary label displayed on canvas */
  label: string;
  /** Sub-label or agent name / tool name */
  sub_label?: string | null;
  /** Event discriminator if node represents an event */
  event_type?: EventType | null;
  /** Current state */
  status: EventStatus;
  /** Stage group */
  stage_id: string | number;
  /** Executing agent ID */
  agent_id: string;
  /** Executing agent name */
  agent_name?: string | null;
  /** RFC 3339 UTC timestamp */
  timestamp: string;
  /** Execution latency in milliseconds */
  duration_ms?: number | null;
  /** Pre-computed topological layer for O(V) Sugiyama positioning */
  layer: number;
  /** Causal depth from root nodes */
  depth: number;
  /** Cluster grouping ID for LOD rendering */
  cluster_id?: string | null;
  /** Content-addressed storage hash (for artifacts) */
  cas_hash?: string | null;
  /** Antecedent artifacts consumed by this node */
  input_artifact_ids?: string[];
  /** Descendant artifacts produced by this node */
  output_artifact_ids?: string[];
  /** Tool execution details */
  tool_call?: ToolCallPayload | null;
  /** World Tree evolutionary hypothesis metadata */
  world_tree?: WorldTreeContext | null;
  /** Extensible execution metrics (tokens, memory, cost) */
  metrics?: Record<string, number>;
  /** Arbitrary domain metadata */
  metadata?: Record<string, unknown>;
}

export interface GraphEdge {
  /** Edge ID: `${source}->${target}:${type}` */
  id: string;
  /** Source node ID */
  source: string;
  /** Target node ID */
  target: string;
  /** Edge semantic relationship */
  type: EdgeType;
  /** Weight or priority */
  weight?: number;
  /** Optional edge label or tool argument annotation */
  label?: string | null;
  /** Extensible edge metadata */
  metadata?: Record<string, unknown>;
}

export interface GraphCluster {
  /** Cluster identifier (e.g. stage:1 or agent:wakae) */
  id: string;
  /** Display title */
  label: string;
  /** Grouping criterion */
  type: 'stage' | 'agent' | 'hypothesis_branch';
  /** Node IDs included in this cluster */
  node_ids: string[];
  /** Whether the cluster is rendered collapsed on canvas */
  collapsed: boolean;
  /** Aggregate summary for LOD rendering */
  summary: {
    total_nodes: number;
    status_counts: Record<string, number>;
    duration_ms: number;
  };
}

export interface GraphStats {
  total_events: number;
  total_artifacts: number;
  total_stages: number;
  total_duration_ms: number;
  status_distribution: Record<EventStatus, number>;
  max_depth: number;
  max_width: number;
}

export interface ViewportHint {
  default_focus_node_id?: string | null;
  suggested_zoom?: number;
}

export interface WorldTreeGraphResponse {
  run_id: string;
  schema_version: 'v0.1';
  generated_at: string;
  root_node_ids: string[];
  terminal_node_ids: string[];
  nodes: GraphNode[];
  edges: GraphEdge[];
  clusters: GraphCluster[];
  stats: GraphStats;
  viewport_hint?: ViewportHint;
}

export interface TimelineSpan {
  span_id: string;
  parent_span_id?: string | null;
  label: string;
  agent_id: string;
  agent_name?: string | null;
  stage_id: string | number;
  start_time: string;
  end_time?: string | null;
  duration_ms?: number | null;
  status: EventStatus;
  event_ids: string[];
}

export interface TimelineStageGroup {
  stage_id: string | number;
  label: string;
  start_time: string;
  end_time?: string | null;
  status: EventStatus;
  spans: TimelineSpan[];
}

export interface TimelineResponse {
  run_id: string;
  schema_version: 'v0.1';
  start_time: string;
  end_time?: string | null;
  stages: TimelineStageGroup[];
}

export interface ArtifactLineageGraphResponse {
  target_artifact_id: string;
  schema_version: 'v0.1';
  nodes: GraphNode[];
  edges: GraphEdge[];
  ancestor_artifact_ids: string[];
  descendant_artifact_ids: string[];
  causal_event_ids: string[];
}

export interface ArtifactContentResponse {
  artifact_id: string;
  content_hash: string;
  name: string;
  mime_type: string;
  size_bytes: number;
  content_preview?: string | null;
  is_truncated: boolean;
  total_lines?: number;
  byte_offset: number;
}

export interface SSEEventFrame {
  event: 'event_append' | 'status_update' | 'branch_fork' | 'run_complete';
  data: {
    event_id: string;
    run_id: string;
    node: GraphNode;
    delta_edges: GraphEdge[];
    timestamp: string;
  };
}
