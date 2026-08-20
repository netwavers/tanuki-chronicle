/**
 * TANUKI Chronicle - tanuki-news Fork/Replay Type Definitions (v0.1 / Stage 1-2)
 */

export interface NewsTopicWeights {
  ai: number;
  gadget: number;
  architecture: number;
  general: number;
}

export interface TanukiNewsCausalDiff {
  modified_params: {
    persona?: "天知たぬき" | "和賀江ほむら";
    temperature?: number;
    max_tokens?: number;
    topic_weights?: Partial<NewsTopicWeights>;
    prompt_template?: string;
  };
  injected_artifact_ids?: string[];
  overridden_tool_call?: Record<string, unknown>;
  reason: string;
}

export interface NewsItem {
  title: string;
  url: string;
  source: string;
  category: string;
  published_at: string;
  comment: string;
  score: number;
  insight_metadata?: Record<string, unknown>;
}

export interface NewsWorldlineDigest {
  branch_id: string;
  persona_name: string;
  run_timestamp: string;
  items: NewsItem[];
  cas_artifact_id: string;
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
