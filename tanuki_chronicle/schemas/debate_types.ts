/**
 * TANUKI Chronicle - Multi-Agent Debate World Tree TypeScript Type Definitions (v1.0 / Phase 3)
 */

export type DebateNodeType =
  | "hypothesis"
  | "argument"
  | "counter_argument"
  | "synthesis"
  | "consensus"
  | "rejection";

export type DebateNodeStatus =
  | "proposed"
  | "under_debate"
  | "falsified"
  | "accepted"
  | "superseded";

export type DebateEdgeRelation =
  | "proposes"
  | "supports"
  | "refutes"
  | "synthesizes"
  | "resolves";

export interface NodeMetrics {
  logical_soundness: number;
  empirical_evidence_score: number;
  novelty_score: number;
  [key: string]: unknown;
}

export interface DebatePersona {
  persona_id: string;
  name: string;
  role: string;
  epistemic_stance: string;
  temperature: number;
  [key: string]: unknown;
}

export interface DebateNode {
  node_id: string;
  tree_id: string;
  node_type: DebateNodeType;
  author_persona_id: string;
  epoch: number;
  parent_node_ids: string[];
  claim_summary: string;
  cas_payload_hash: string;
  merkle_hash: string;
  status: DebateNodeStatus;
  metrics: NodeMetrics;
  metadata?: Record<string, unknown>;
  created_at: string;
}

export interface DebateEdge {
  edge_id: string;
  source_node_id: string;
  target_node_id: string;
  relation: DebateEdgeRelation;
  weight: number;
  metadata?: Record<string, unknown>;
}

export interface ConsensusState {
  is_resolved: boolean;
  winning_node_id: string | null;
  agreement_score: number;
  resolution_summary: string | null;
  resolved_at?: string | null;
}

export interface DebateWorldTree {
  tree_id: string;
  topic: string;
  root_context_event_id: string;
  max_rounds: number;
  participants: DebatePersona[];
  nodes: DebateNode[];
  edges: DebateEdge[];
  consensus_state: ConsensusState;
  metadata?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DebateForkRequest {
  tree_id: string;
  source_node_id: string;
  author_persona_id: string;
  claim_summary: string;
  detailed_argument: string;
  modified_params?: Record<string, unknown>;
  reason: string;
}

export interface DebateStepRequest {
  tree_id: string;
  node_type: DebateNodeType;
  author_persona_id: string;
  parent_node_ids: string[];
  claim_summary: string;
  detailed_argument: string;
}

export interface DebateDiffReport {
  tree_id: string;
  node_a_id: string;
  node_b_id: string;
  lca_node_id?: string | null;
  semantic_distance: number;
  tension_summary: string;
  synthesis_opportunity?: string | null;
  created_at: string;
}
