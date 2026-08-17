/**
 * TypeScript Type Definitions for tanuki-news Production Multi-Worldline Pipeline.
 * Compliant with TANUKI Chronicle SDD (Specification-Driven Development).
 */

export interface TopicWeightsConfig {
  ai: number;
  gadget: number;
  architecture: number;
  general: number;
}

export interface WorldlineProfile {
  worldline_id: string;
  persona_name: string;
  is_primary: boolean;
  output_filename: string;
  model: string;
  temperature: number;
  max_output_tokens: number;
  topic_weights: TopicWeightsConfig;
  prompt_template: string;
}

export interface LCAConfig {
  candidate_pool_size: number;
  dedup_history_size: number;
  fetch_timeout_sec: number;
}

export interface WorldlinesConfig {
  version: string;
  enabled: boolean;
  lca: LCAConfig;
  profiles: WorldlineProfile[];
  storage: {
    sqlite_path: string;
    cas_dir: string;
    runs_dir: string;
  };
}

export interface NewsItem {
  title: string;
  url: string;
  source: string;
  category: string;
  published_at?: string;
  comment: string;
  score: number;
  insight_metadata?: Record<string, unknown>;
}

export interface NewsWorldlineDigest {
  branch_id: string;
  persona_name: string;
  run_timestamp: string;
  cas_artifact_id: string;
  item_count: number;
  items: NewsItem[];
  execution_stats?: Record<string, unknown>;
}

export interface SemanticCausalDiffReport {
  lca_event_id: string;
  branch_alpha_id: string;
  branch_beta_id: string;
  selection_jaccard_similarity: number;
  unique_to_alpha_count: number;
  unique_to_beta_count: number;
  overlap_count: number;
  average_comment_length_alpha: number;
  average_comment_length_beta: number;
  causal_depth_score_alpha: number;
  causal_depth_score_beta: number;
  alpha_cas_hash: string;
  beta_cas_hash: string;
  raw_text_diff?: string;
  evaluation_summary: string;
  is_falsified: boolean;
}

export interface LatestNewsDigestResponse {
  run_id: string;
  timestamp: string;
  lca_event_id: string;
  candidate_pool_cas_id: string;
  worldlines: {
    worldline_alpha: NewsWorldlineDigest;
    worldline_beta: NewsWorldlineDigest;
    [key: string]: NewsWorldlineDigest;
  };
  causal_diff: SemanticCausalDiffReport;
}

export interface NewsHistoryItemSummary {
  run_id: string;
  timestamp: string;
  lca_event_id: string;
  candidate_count: number;
  alpha_item_count: number;
  beta_item_count: number;
  jaccard_similarity: number;
  depth_score_delta: number;
}

export interface NewsHistoryResponse {
  total: number;
  limit: number;
  offset: number;
  runs: NewsHistoryItemSummary[];
}
