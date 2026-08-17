"""
LCA Semantic Causal Differential Evaluation Engine for TANUKI Chronicle.

Provides Jaccard selection metrics, structural/causal depth scoring,
CAS content diffing, and SemanticCausalDiffReport generation across worldline branches.
"""

from __future__ import annotations
import difflib
import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from .cas import CASStore
from .models import (
    NewsItem,
    NewsWorldlineDigest,
    SemanticCausalDiffReport,
    TanukiChronicleEvent,
)
from .storage import StorageBackend


class CausalDiffEngine:
    """
    Evaluates causal, semantic, and artifact differentials between hypothesis branches.
    """

    def __init__(self, storage: Optional[StorageBackend] = None, cas: Optional[CASStore] = None):
        self.storage = storage
        self.cas = cas or CASStore()

    @staticmethod
    def calculate_jaccard_similarity(
        urls_a: List[str],
        urls_b: List[str],
    ) -> Tuple[float, int, int, int]:
        """
        Calculate Jaccard similarity index and set cardinalities between two URL lists.
        Returns: (jaccard_similarity, unique_to_a, unique_to_b, overlap_count)
        """
        set_a = set(urls_a)
        set_b = set(urls_b)

        if not set_a and not set_b:
            return 1.0, 0, 0, 0

        intersection = set_a & set_b
        union = set_a | set_b

        similarity = len(intersection) / len(union) if union else 1.0
        unique_a = len(set_a - set_b)
        unique_b = len(set_b - set_a)
        overlap = len(intersection)

        return round(similarity, 4), unique_a, unique_b, overlap

    @staticmethod
    def score_causal_depth(comment: str) -> float:
        """
        Score structural, causal, and architectural depth of an AI comment (1.0 to 5.0).
        """
        if not comment or not comment.strip():
            return 1.0

        score = 1.0
        text = comment.strip()

        # 1. Causal connectors & logic terms (+0.5 each, up to +1.5)
        causal_keywords = [
            "により", "の結果", "の構造", "によって", "を起因として",
            "の契機", "なぜなら", "背景には", "したがって", "影響を与え",
            "因果", "因果関係", "決定論", "トレードオフ", "前提条件",
        ]
        causal_matches = sum(1 for kw in causal_keywords if kw in text)
        score += min(causal_matches * 0.5, 1.5)

        # 2. Architecture & systems terminology (+0.5 each, up to +1.5)
        system_keywords = [
            "アーキテクチャ", "システム", "レイヤー", "プロトコル",
            "データ構造", "最適化", "抽象化", "コンテキスト", "DAG",
            "不変", "CAS", "スケーラビリティ", "分散", "モデル",
            "パイプライン", "推論", "低遅延", "境界",
        ]
        system_matches = sum(1 for kw in system_keywords if kw in text)
        score += min(system_matches * 0.5, 1.5)

        # 3. Length & sentence complexity (+0.5 to +1.0)
        if len(text) >= 150:
            score += 1.0
        elif len(text) >= 80:
            score += 0.5

        return round(min(max(score, 1.0), 5.0), 2)

    @classmethod
    def compute_average_depth(cls, items: List[NewsItem]) -> float:
        """Compute average causal depth score across a list of NewsItem."""
        if not items:
            return 1.0
        scores = [cls.score_causal_depth(item.comment) for item in items]
        return round(sum(scores) / len(scores), 2)

    @staticmethod
    def compute_average_comment_length(items: List[NewsItem]) -> float:
        """Compute average character length of comments."""
        if not items:
            return 0.0
        lengths = [len(item.comment.strip()) for item in items]
        return round(sum(lengths) / len(lengths), 1)

    @staticmethod
    def generate_unified_diff(content_a: str, content_b: str, label_a: str = "worldline_alpha", label_b: str = "worldline_beta") -> str:
        """Generate unified diff between two text/json contents."""
        lines_a = content_a.splitlines(keepends=True)
        lines_b = content_b.splitlines(keepends=True)
        diff_lines = difflib.unified_diff(
            lines_a,
            lines_b,
            fromfile=label_a,
            tofile=label_b,
            lineterm="",
        )
        return "\n".join(diff_lines)

    def compare_news_digests(
        self,
        digest_alpha: NewsWorldlineDigest,
        digest_beta: NewsWorldlineDigest,
        lca_event_id: str,
        content_alpha_str: Optional[str] = None,
        content_beta_str: Optional[str] = None,
    ) -> SemanticCausalDiffReport:
        """
        Compare two NewsWorldlineDigest instances and produce a SemanticCausalDiffReport.
        """
        urls_alpha = [item.url for item in digest_alpha.items]
        urls_beta = [item.url for item in digest_beta.items]

        jaccard_sim, uniq_alpha, uniq_beta, overlap = self.calculate_jaccard_similarity(urls_alpha, urls_beta)

        avg_len_alpha = self.compute_average_comment_length(digest_alpha.items)
        avg_len_beta = self.compute_average_comment_length(digest_beta.items)

        depth_alpha = self.compute_average_depth(digest_alpha.items)
        depth_beta = self.compute_average_depth(digest_beta.items)

        # Generate text diff if content is available
        raw_text_diff = None
        if content_alpha_str is not None and content_beta_str is not None:
            raw_text_diff = self.generate_unified_diff(
                content_alpha_str,
                content_beta_str,
                label_a=f"{digest_alpha.branch_id} ({digest_alpha.persona_name})",
                label_b=f"{digest_beta.branch_id} ({digest_beta.persona_name})",
            )

        summary = (
            f"Jaccard Selection Sim: {jaccard_sim:.2f} ({overlap} overlap, "
            f"{uniq_alpha} alpha-only, {uniq_beta} beta-only) | "
            f"Comment Length: {avg_len_alpha}ch -> {avg_len_beta}ch | "
            f"Causal Depth Score: {depth_alpha} -> {depth_beta} (delta: +{depth_beta - depth_alpha:.2f}) | "
            f"CAS Separation: alpha={digest_alpha.cas_artifact_id[:12]}..., beta={digest_beta.cas_artifact_id[:12]}..."
        )

        return SemanticCausalDiffReport(
            lca_event_id=lca_event_id,
            branch_alpha_id=digest_alpha.branch_id,
            branch_beta_id=digest_beta.branch_id,
            selection_jaccard_similarity=jaccard_sim,
            unique_to_alpha_count=uniq_alpha,
            unique_to_beta_count=uniq_beta,
            overlap_count=overlap,
            average_comment_length_alpha=avg_len_alpha,
            average_comment_length_beta=avg_len_beta,
            causal_depth_score_alpha=depth_alpha,
            causal_depth_score_beta=depth_beta,
            alpha_cas_hash=digest_alpha.cas_artifact_id,
            beta_cas_hash=digest_beta.cas_artifact_id,
            raw_text_diff=raw_text_diff,
            evaluation_summary=summary,
            is_falsified=False,
        )

    def evaluate_causal_diff(
        self,
        branch_alpha_id: str,
        branch_beta_id: str,
        run_id: Optional[str] = None,
        lca_event_id: Optional[str] = None,
    ) -> SemanticCausalDiffReport:
        """
        Extract artifacts from storage & CAS for both branches, compute LCA if not provided,
        and generate a complete SemanticCausalDiffReport.
        """
        if not self.storage:
            raise ValueError("StorageBackend is required for evaluate_causal_diff")

        target_run_id = run_id
        if not target_run_id:
            runs = self.storage.list_runs()
            if runs:
                target_run_id = runs[0]

        trace = self.storage.get_trace(target_run_id) if target_run_id else None

        # Find LCA if not passed
        actual_lca_id = lca_event_id
        if not actual_lca_id and trace:
            evs_a = [e for e in trace.events if (e.world_tree and e.world_tree.branch_id == branch_alpha_id) or (branch_alpha_id == "main" and not e.world_tree)]
            evs_b = [e for e in trace.events if (e.world_tree and e.world_tree.branch_id == branch_beta_id)]
            if evs_a and evs_b:
                actual_lca_id = trace.find_lca(evs_a[-1].event_id, evs_b[-1].event_id)

        if not actual_lca_id:
            actual_lca_id = "lca_unknown"

        # Find artifact created events for branch A and branch B
        events_a = [e for e in (trace.events if trace else []) if (e.world_tree and e.world_tree.branch_id == branch_alpha_id) or (branch_alpha_id == "main" and not e.world_tree)]
        events_b = [e for e in (trace.events if trace else []) if (e.world_tree and e.world_tree.branch_id == branch_beta_id)]

        art_id_a = None
        for ev in reversed(events_a):
            if ev.output_artifact_ids:
                art_id_a = ev.output_artifact_ids[0]
                break

        art_id_b = None
        for ev in reversed(events_b):
            if ev.output_artifact_ids:
                art_id_b = ev.output_artifact_ids[0]
                break

        content_a_str = self.cas.retrieve_text(art_id_a) if art_id_a else "[]"
        content_b_str = self.cas.retrieve_text(art_id_b) if art_id_b else "[]"

        data_a = json.loads(content_a_str) if content_a_str else []
        data_b = json.loads(content_b_str) if content_b_str else []

        items_a = [NewsItem(**item) if isinstance(item, dict) else item for item in data_a]
        items_b = [NewsItem(**item) if isinstance(item, dict) else item for item in data_b]

        digest_a = NewsWorldlineDigest(
            branch_id=branch_alpha_id,
            persona_name="天知たぬき",
            run_timestamp="",
            items=items_a,
            cas_artifact_id=art_id_a or "sha256:none_alpha",
        )
        digest_b = NewsWorldlineDigest(
            branch_id=branch_beta_id,
            persona_name="和賀江ほむら",
            run_timestamp="",
            items=items_b,
            cas_artifact_id=art_id_b or "sha256:none_beta",
        )

        return self.compare_news_digests(
            digest_a,
            digest_b,
            lca_event_id=actual_lca_id,
            content_alpha_str=content_a_str,
            content_beta_str=content_b_str,
        )


# Alias
DiffEngine = CausalDiffEngine
