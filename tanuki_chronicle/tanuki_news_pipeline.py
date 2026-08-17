"""
tanuki-news Fork/Replay & World Tree Integration Pipeline for TANUKI Chronicle.

Implements LCA candidate caching in CAS, Worldline α (Standard Digest) execution,
Worldline β (Deep Intelligence) branching & zero-I/O replay, and Semantic Causal Diff generation.
"""

from __future__ import annotations
from datetime import datetime, timezone
import json
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from .branch import BranchEngine, BranchManager
from .cas import CASStore
from .diff_engine import CausalDiffEngine, DiffEngine
from .models import (
    BranchStatus,
    CausalDiffRecord,
    EventStatus,
    EventType,
    ExecutionTrace,
    HypothesisBranch,
    NewsItem,
    NewsPersona,
    NewsTopicWeights,
    NewsWorldlineDigest,
    SemanticCausalDiffReport,
    TanukiChronicleEvent,
    TanukiNewsCausalDiff,
    ToolCallPayload,
    WorldTreeContext,
)
from .replay import ReplayEngine
from .storage import StorageBackend


DEFAULT_SAMPLE_FEED_ITEMS = [
    {
        "title": "Anthropic releases Claude 3.7 Sonnet with Hybrid Reasoning",
        "url": "https://example.com/ai/claude-37-hybrid-reasoning",
        "source": "AI Daily",
        "category": "AI",
        "published_at": "2026-08-17T10:00:00Z",
        "score": 4.8,
    },
    {
        "title": "NVIDIA Blackwell B200 NVLink 5 Architecture Deep Dive",
        "url": "https://example.com/hardware/blackwell-b200-nvlink5",
        "source": "AnandTech",
        "category": "ガジェット",
        "published_at": "2026-08-17T09:30:00Z",
        "score": 4.5,
    },
    {
        "title": "Deterministic Replay & Merkle DAG Lineage in Multi-Agent Systems",
        "url": "https://example.com/systems/merkle-dag-lineage",
        "source": "ACM Distributed Systems",
        "category": "アーキテクチャ",
        "published_at": "2026-08-17T08:00:00Z",
        "score": 4.9,
    },
    {
        "title": "New Mechanical Keyboard Switch Mechanism announced for 2026",
        "url": "https://example.com/gadget/mechanical-keyboard-switch-2026",
        "source": "Gizmodo",
        "category": "ガジェット",
        "published_at": "2026-08-17T07:45:00Z",
        "score": 3.8,
    },
    {
        "title": "Google DeepMind reveals AlphaGenome for Non-Coding Variant Analysis",
        "url": "https://example.com/ai/alphagenome-deepmind",
        "source": "Nature Biotechnology",
        "category": "AI",
        "published_at": "2026-08-17T06:15:00Z",
        "score": 4.7,
    },
    {
        "title": "Global Tech Conference 2026 Registration Opens",
        "url": "https://example.com/general/tech-conf-2026-registration",
        "source": "TechCrunch",
        "category": "一般",
        "published_at": "2026-08-17T05:00:00Z",
        "score": 3.5,
    },
    {
        "title": "Kernel Memory Isolation and Zero-Copy IPC Optimization on Linux 6.18",
        "url": "https://example.com/systems/linux-kernel-zero-copy-ipc",
        "source": "LWN.net",
        "category": "アーキテクチャ",
        "published_at": "2026-08-17T04:20:00Z",
        "score": 4.6,
    },
    {
        "title": "Foldable Smartphone Gen 6 hands-on review",
        "url": "https://example.com/gadget/foldable-smartphone-gen6-review",
        "source": "The Verge",
        "category": "ガジェット",
        "published_at": "2026-08-17T03:10:00Z",
        "score": 3.9,
    },
]


def default_alpha_comment_generator(item: Dict[str, Any]) -> str:
    """Generate friendly, cheerful comment for Worldline α (天知たぬき)."""
    title = item.get("title", "")
    category = item.get("category", "")
    return f"ご主人様！「{title}」の{category}速報ですわ！最新の動向にワクワクしますね！✨🐾"


def default_beta_comment_generator(item: Dict[str, Any]) -> str:
    """Generate deep structural/causal comment for Worldline β (和賀江ほむら)."""
    title = item.get("title", "")
    category = item.get("category", "")
    return (
        f"「{title}」の根底には、分散システムの因果関係と計算機アーキテクチャのトレードオフが潜んでいるわ。"
        f"単なる{category}の表層的進化にとどまらず、低遅延レイヤーとデータ構造の最適化による構造的パラダイムシフトが期待されるわね。"
    )


class TanukiNewsForkPipeline:
    """
    Executes tanuki-news pipeline with World Tree branching, LCA CAS caching,
    deterministic replay, and Semantic Causal Differential evaluation.
    """

    def __init__(
        self,
        storage: StorageBackend,
        cas: CASStore,
        branch_engine: Optional[BranchEngine] = None,
        replay_engine: Optional[ReplayEngine] = None,
        diff_engine: Optional[DiffEngine] = None,
    ):
        self.storage = storage
        self.cas = cas
        self.branch_engine = branch_engine or BranchEngine(storage, cas)
        self.replay_engine = replay_engine or ReplayEngine(storage, cas, self.branch_engine)
        self.diff_engine = diff_engine or DiffEngine(storage, cas)

    def select_items_by_weights(
        self,
        candidate_items: Any,
        topic_weights: NewsTopicWeights,
        limit: int,
    ) -> List[Dict[str, Any]]:
        """
        Rank and select items based on topic weights multiplied by base score.
        """
        if isinstance(candidate_items, str):
            try:
                candidate_items = json.loads(candidate_items)
            except Exception:
                candidate_items = []

        if not isinstance(candidate_items, list):
            candidate_items = [candidate_items]

        scored_items = []
        for raw in candidate_items:
            item = json.loads(raw) if isinstance(raw, str) else raw
            if not isinstance(item, dict):
                continue
            cat = (item.get("category") or "").lower()
            weight = 1.0
            if "ai" in cat:
                weight = topic_weights.ai
            elif "ガジェット" in cat or "gadget" in cat:
                weight = topic_weights.gadget
            elif "アーキテクチャ" in cat or "architecture" in cat or "システム" in cat:
                weight = topic_weights.architecture
            else:
                weight = topic_weights.general

            base_score = float(item.get("score", 4.0))
            final_score = base_score * weight
            scored_items.append((final_score, item))

        # Sort descending by final score
        scored_items.sort(key=lambda x: x[0], reverse=True)
        return [item.copy() for _, item in scored_items[:limit]]

    def run_fork_replay_experiment(
        self,
        run_id: str,
        feed_items: Optional[List[Dict[str, Any]]] = None,
        alpha_comment_fn: Optional[Callable[[Dict[str, Any]], str]] = None,
        beta_comment_fn: Optional[Callable[[Dict[str, Any]], str]] = None,
        causal_diff: Optional[TanukiNewsCausalDiff] = None,
    ) -> Tuple[NewsWorldlineDigest, NewsWorldlineDigest, SemanticCausalDiffReport, ExecutionTrace]:
        """
        Execute full E2E workflow:
        1. Ingest RSS / candidate pool, store raw JSON in CAS, log LCA decision point.
        2. Execute Worldline α (天知たぬき: Standard Digest, Temp=0.8, Top 5).
        3. Fork & Deterministic Replay Worldline β (和賀江ほむら: Deep Intelligence, Temp=0.2, Top 3) with zero network I/O.
        4. Calculate LCA Semantic Causal Diff Report and verify invariants.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        candidates = feed_items or DEFAULT_SAMPLE_FEED_ITEMS
        alpha_comment_gen = alpha_comment_fn or default_alpha_comment_generator
        beta_comment_gen = beta_comment_fn or default_beta_comment_generator

        # ----------------------------------------------------------------------
        # Stage 1: LCA Node - Ingest RSS & Pool Candidates into CAS
        # ----------------------------------------------------------------------
        init_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=1,
            agent_id="tanuki_news_updater",
            agent_name="天知たぬき",
            event_type=EventType.TASK_INIT,
            status=EventStatus.SUCCESS,
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
            metadata={"title": "tanuki-news: 日次ニュース世界線Fork/Replay実証実験"},
        )
        self.storage.append_event(init_event)

        # Store raw candidate pool into CAS
        raw_pool_json = json.dumps(candidates, ensure_ascii=False, indent=2)
        cas_pool_hash, _ = self.cas.store_text(raw_pool_json, ext="json")

        # Fetch RSS tool call completed
        rss_tool_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=1,
            agent_id="tanuki_news_updater",
            agent_name="天知たぬき",
            parent_event_ids=[init_event.event_id],
            event_type=EventType.TOOL_CALL_COMPLETED,
            status=EventStatus.SUCCESS,
            tool_call=ToolCallPayload(
                tool_name="fetch_rss",
                arguments={"feed_count": len(candidates)},
                result_summary=f"Ingested {len(candidates)} news candidates",
                duration_ms=12.5,
            ),
            output_artifact_ids=[cas_pool_hash],
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
        )
        self.storage.append_event(rss_tool_event)

        # LCA Node: Candidate pool reviewed & frozen
        lca_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=1,
            agent_id="tanuki_news_updater",
            agent_name="天知たぬき",
            parent_event_ids=[rss_tool_event.event_id],
            event_type=EventType.REVIEW_EVALUATED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=[cas_pool_hash],
            output_artifact_ids=[cas_pool_hash],
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
            metadata={
                "action": "candidates_pooled",
                "candidate_count": len(candidates),
                "cas_pool_hash": cas_pool_hash,
                "is_lca_node": True,
            },
        )
        self.storage.append_event(lca_event)
        lca_event_id = lca_event.event_id

        # ----------------------------------------------------------------------
        # Stage 2: Worldline α Execution (天知たぬき / Standard Digest)
        # ----------------------------------------------------------------------
        alpha_weights = NewsTopicWeights(gadget=1.2, ai=1.0, architecture=1.0, general=1.0)
        selected_alpha_raw = self.select_items_by_weights(candidates, alpha_weights, limit=5)

        items_alpha: List[NewsItem] = []
        for raw in selected_alpha_raw:
            comment = alpha_comment_gen(raw)
            item = NewsItem(
                title=raw["title"],
                url=raw["url"],
                source=raw.get("source", "Web"),
                category=raw.get("category", "IT"),
                published_at=raw.get("published_at", now_iso),
                comment=comment,
                score=float(raw.get("score", 4.0)),
                insight_metadata={"persona": "天知たぬき", "temperature": 0.8},
            )
            items_alpha.append(item)

        content_alpha_str = json.dumps([it.model_dump() for it in items_alpha], ensure_ascii=False, indent=2)
        alpha_cas_hash, _ = self.cas.store_text(content_alpha_str, ext="json")

        alpha_artifact_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=2,
            agent_id="tanuki_news_updater",
            agent_name="天知たぬき",
            parent_event_ids=[lca_event_id],
            event_type=EventType.ARTIFACT_CREATED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=[cas_pool_hash],
            output_artifact_ids=[alpha_cas_hash],
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
            metadata={
                "artifact_name": "news_alpha.json",
                "persona": "天知たぬき",
                "temperature": 0.8,
                "selection_count": len(items_alpha),
            },
        )
        self.storage.append_event(alpha_artifact_event)

        digest_alpha = NewsWorldlineDigest(
            branch_id="worldline_alpha",
            persona_name="天知たぬき",
            run_timestamp=now_iso,
            items=items_alpha,
            cas_artifact_id=alpha_cas_hash,
            execution_stats={"temperature": 0.8, "max_tokens": 200, "item_count": len(items_alpha)},
        )

        # ----------------------------------------------------------------------
        # Stage 3: Worldline β Fork & Deterministic Replay (和賀江ほむら)
        # ----------------------------------------------------------------------
        if causal_diff is None:
            causal_diff = TanukiNewsCausalDiff(
                modified_params={
                    "persona": "和賀江ほむら",
                    "temperature": 0.2,
                    "max_tokens": 500,
                    "topic_weights": {"ai": 2.0, "architecture": 1.8, "gadget": 0.8, "general": 1.0},
                    "selection_limit": 3,
                },
                injected_artifact_ids=[cas_pool_hash],
                reason="技術の根底にある因果関係、アーキテクチャへの影響、将来仮説を論理的・静謐に解説",
            )

        branch_beta = self.branch_engine.fork_branch(
            run_id=run_id,
            source_event_id=lca_event_id,
            hypothesis_label="Deep Intelligence Digest",
            hypothesis_details="AIおよびアーキテクチャ領域に重みを置き、低サンプリング温度で因果深層を論評",
            causal_diff=causal_diff.model_dump(),
            created_by_agent_id="agent_homura",
            branch_id="worldline_beta_deep_reasoning",
        )

        # Zero-I/O Replay: Read candidate pool directly from LCA node CAS cache
        replay_result = self.replay_engine.replay_from_node(lca_event_id)
        replayed_candidates = replay_result.get("raw_payload") or candidates

        beta_weights = NewsTopicWeights(ai=2.0, architecture=1.8, gadget=0.8, general=1.0)
        selected_beta_raw = self.select_items_by_weights(replayed_candidates, beta_weights, limit=3)

        items_beta: List[NewsItem] = []
        for raw in selected_beta_raw:
            comment = beta_comment_gen(raw)
            item = NewsItem(
                title=raw["title"],
                url=raw["url"],
                source=raw.get("source", "Web"),
                category=raw.get("category", "IT"),
                published_at=raw.get("published_at", now_iso),
                comment=comment,
                score=float(raw.get("score", 4.0)),
                insight_metadata={"persona": "和賀江ほむら", "temperature": 0.2},
            )
            items_beta.append(item)

        content_beta_str = json.dumps([it.model_dump() for it in items_beta], ensure_ascii=False, indent=2)
        beta_cas_hash, _ = self.cas.store_text(content_beta_str, ext="json")

        beta_artifact_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=2,
            agent_id="agent_homura",
            agent_name="和賀江ほむら",
            parent_event_ids=[branch_beta.head_event_id or lca_event_id],
            event_type=EventType.ARTIFACT_CREATED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=[cas_pool_hash],
            output_artifact_ids=[beta_cas_hash],
            world_tree=WorldTreeContext(
                branch_id="worldline_beta_deep_reasoning",
                hypothesis_id="worldline_beta_deep_reasoning",
            ),
            metadata={
                "artifact_name": "news_beta.json",
                "persona": "和賀江ほむら",
                "temperature": 0.2,
                "selection_count": len(items_beta),
            },
        )
        self.storage.append_event(beta_artifact_event)
        branch_beta.head_event_id = beta_artifact_event.event_id
        self.storage.update_branch(branch_beta)

        digest_beta = NewsWorldlineDigest(
            branch_id="worldline_beta_deep_reasoning",
            persona_name="和賀江ほむら",
            run_timestamp=now_iso,
            items=items_beta,
            cas_artifact_id=beta_cas_hash,
            execution_stats={"temperature": 0.2, "max_tokens": 500, "item_count": len(items_beta)},
        )

        # ----------------------------------------------------------------------
        # Stage 4: LCA Semantic Causal Diff Evaluation
        # ----------------------------------------------------------------------
        diff_report = self.diff_engine.compare_news_digests(
            digest_alpha,
            digest_beta,
            lca_event_id=lca_event_id,
            content_alpha_str=content_alpha_str,
            content_beta_str=content_beta_str,
        )

        diff_report_json = diff_report.model_dump_json(indent=2)
        diff_report_cas_hash, _ = self.cas.store_text(diff_report_json, ext="json")

        # Log completion event
        complete_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=3,
            agent_id="tanuki_chronicle_evaluator",
            agent_name="七里ヶ浜りん",
            parent_event_ids=[alpha_artifact_event.event_id, beta_artifact_event.event_id],
            event_type=EventType.TASK_COMPLETED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=[alpha_cas_hash, beta_cas_hash],
            output_artifact_ids=[diff_report_cas_hash],
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
            metadata={
                "action": "causal_diff_evaluated",
                "diff_report_cas_hash": diff_report_cas_hash,
                "jaccard_similarity": diff_report.selection_jaccard_similarity,
                "depth_score_delta": round(diff_report.causal_depth_score_beta - diff_report.causal_depth_score_alpha, 2),
            },
        )
        self.storage.append_event(complete_event)

        trace = self.storage.get_trace(run_id)
        return digest_alpha, digest_beta, diff_report, trace
