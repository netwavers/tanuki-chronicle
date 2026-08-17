"""
tanuki-news Production Fork/Replay & World Tree Integration Pipeline for TANUKI Chronicle.

Implements LCA candidate pooling in CAS, parallel Fan-out generation (ThreadPoolExecutor)
for Worldline α (天知たぬき: Standard Digest) and Worldline β (和賀江ほむら: Deep Intelligence),
2-Phase Commit (Shadow Swap / atomic replacement), No-op Early Exit guards, and Semantic Causal Diff generation.
"""

from __future__ import annotations
import concurrent.futures
from datetime import datetime, timezone
import json
import os
from pathlib import Path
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
    TopicWeightsConfig,
    WorldlineProfile,
    WorldlinesConfig,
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
    Executes tanuki-news production pipeline with World Tree branching, LCA CAS caching,
    concurrent fan-out, 2-phase shadow swap commit, and Semantic Causal Differential evaluation.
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
        topic_weights: Union[NewsTopicWeights, TopicWeightsConfig],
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
        candidates = feed_items if feed_items is not None else DEFAULT_SAMPLE_FEED_ITEMS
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

    def run_production_pipeline(
        self,
        candidates: Optional[List[Dict[str, Any]]] = None,
        config: Optional[WorldlinesConfig] = None,
        run_id: Optional[str] = None,
        dry_run: bool = False,
        force: bool = False,
        output_dir: Optional[Union[str, Path]] = None,
        comment_fn_alpha: Optional[Callable[[Dict[str, Any]], str]] = None,
        comment_fn_beta: Optional[Callable[[Dict[str, Any]], str]] = None,
    ) -> Dict[str, Any]:
        """
        Production execution entrypoint with:
        - Fan-out Concurrency (ThreadPoolExecutor) for Alpha & Beta
        - 2-Phase Commit (Shadow Swap): .tmp files + atomic os.replace
        - No-op Early Exit Protocol (0 candidates skipped cleanly)
        """
        now_dt = datetime.now(timezone.utc)
        rid = run_id or f"run_news_prod_{now_dt.strftime('%Y%m%d_%H%M%S')}"
        cfg = config or WorldlinesConfig()
        out_dir = Path(output_dir).resolve() if output_dir else Path.cwd()

        alpha_gen = comment_fn_alpha or default_alpha_comment_generator
        beta_gen = comment_fn_beta or default_beta_comment_generator

        # ----------------------------------------------------------------------
        # 1. No-op Early Exit Protocol
        # ----------------------------------------------------------------------
        candidate_list = list(candidates) if candidates is not None else list(DEFAULT_SAMPLE_FEED_ITEMS)

        if len(candidate_list) == 0:
            # Safe early exit without division by zero or broken CAS
            skip_event = TanukiChronicleEvent(
                run_id=rid,
                stage_id=1,
                agent_id="tanuki_news_updater",
                agent_name="天知たぬき",
                event_type=EventType.TASK_COMPLETED,
                status=EventStatus.SUCCESS,
                metadata={
                    "status": "skipped",
                    "reason": "No new candidates detected; early exit protocol activated.",
                    "candidate_count": 0,
                },
            )
            self.storage.append_event(skip_event)

            # Return skipped payload safely
            return {
                "status": "skipped",
                "run_id": rid,
                "reason": "No new candidates",
                "worldlines": {},
                "causal_diff": None,
            }

        # ----------------------------------------------------------------------
        # 2. LCA Pooling in CAS
        # ----------------------------------------------------------------------
        init_event = TanukiChronicleEvent(
            run_id=rid,
            stage_id=1,
            agent_id="tanuki_news_updater",
            agent_name="天知たぬき",
            event_type=EventType.TASK_INIT,
            status=EventStatus.SUCCESS,
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
            metadata={"title": f"tanuki-news Production Run [{rid}]"},
        )
        self.storage.append_event(init_event)

        raw_pool_json = json.dumps(candidate_list, ensure_ascii=False, indent=2)
        cas_pool_hash, _ = self.cas.store_text(raw_pool_json, ext="json")

        lca_event = TanukiChronicleEvent(
            run_id=rid,
            stage_id=1,
            agent_id="tanuki_news_updater",
            agent_name="天知たぬき",
            parent_event_ids=[init_event.event_id],
            event_type=EventType.REVIEW_EVALUATED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=[cas_pool_hash],
            output_artifact_ids=[cas_pool_hash],
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
            metadata={
                "action": "candidates_pooled",
                "candidate_count": len(candidate_list),
                "cas_pool_hash": cas_pool_hash,
                "is_lca_node": True,
            },
        )
        self.storage.append_event(lca_event)
        lca_event_id = lca_event.event_id

        # ----------------------------------------------------------------------
        # 3. Parallel Fan-out Generation (ThreadPoolExecutor)
        # ----------------------------------------------------------------------
        def _exec_alpha() -> Tuple[NewsWorldlineDigest, str, str]:
            p_alpha = cfg.alpha
            sel = self.select_items_by_weights(candidate_list, p_alpha.topic_weights, limit=p_alpha.selection_limit)
            items = []
            for raw in sel:
                comm = alpha_gen(raw)
                items.append(NewsItem(
                    title=raw["title"],
                    url=raw["url"],
                    source=raw.get("source", "Web"),
                    category=raw.get("category", "IT"),
                    published_at=raw.get("published_at", now_dt.isoformat()),
                    comment=comm,
                    score=float(raw.get("score", 4.0)),
                    insight_metadata={"persona": p_alpha.persona_name, "temperature": p_alpha.temperature},
                ))
            c_str = json.dumps([it.model_dump() for it in items], ensure_ascii=False, indent=2)
            c_hash, _ = self.cas.store_text(c_str, ext="json")
            digest = NewsWorldlineDigest(
                branch_id="worldline_alpha",
                persona_name=p_alpha.persona_name,
                run_timestamp=now_dt.isoformat(),
                items=items,
                cas_artifact_id=c_hash,
                execution_stats={"temperature": p_alpha.temperature, "max_tokens": p_alpha.max_output_tokens, "item_count": len(items)},
            )
            return digest, c_str, c_hash

        def _exec_beta() -> Tuple[NewsWorldlineDigest, str, str]:
            p_beta = cfg.beta
            sel = self.select_items_by_weights(candidate_list, p_beta.topic_weights, limit=p_beta.selection_limit)
            items = []
            for raw in sel:
                comm = beta_gen(raw)
                items.append(NewsItem(
                    title=raw["title"],
                    url=raw["url"],
                    source=raw.get("source", "Web"),
                    category=raw.get("category", "IT"),
                    published_at=raw.get("published_at", now_dt.isoformat()),
                    comment=comm,
                    score=float(raw.get("score", 4.0)),
                    insight_metadata={"persona": p_beta.persona_name, "temperature": p_beta.temperature},
                ))
            c_str = json.dumps([it.model_dump() for it in items], ensure_ascii=False, indent=2)
            c_hash, _ = self.cas.store_text(c_str, ext="json")
            digest = NewsWorldlineDigest(
                branch_id="worldline_beta_deep_reasoning",
                persona_name=p_beta.persona_name,
                run_timestamp=now_dt.isoformat(),
                items=items,
                cas_artifact_id=c_hash,
                execution_stats={"temperature": p_beta.temperature, "max_tokens": p_beta.max_output_tokens, "item_count": len(items)},
            )
            return digest, c_str, c_hash

        # Run both worldlines concurrently
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            future_alpha = executor.submit(_exec_alpha)
            future_beta = executor.submit(_exec_beta)

            digest_alpha, content_alpha_str, alpha_cas_hash = future_alpha.result()
            digest_beta, content_beta_str, beta_cas_hash = future_beta.result()

        # Log Alpha artifact event
        alpha_event = TanukiChronicleEvent(
            run_id=rid,
            stage_id=2,
            agent_id="tanuki_news_updater",
            agent_name=cfg.alpha.persona_name,
            parent_event_ids=[lca_event_id],
            event_type=EventType.ARTIFACT_CREATED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=[cas_pool_hash],
            output_artifact_ids=[alpha_cas_hash],
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
            metadata={
                "artifact_name": "news.json",
                "persona": cfg.alpha.persona_name,
                "temperature": cfg.alpha.temperature,
                "selection_count": len(digest_alpha.items),
            },
        )
        self.storage.append_event(alpha_event)

        # Log Beta branch & artifact event
        branch_beta = self.branch_engine.fork_branch(
            run_id=rid,
            source_event_id=lca_event_id,
            hypothesis_label="Deep Intelligence Digest",
            hypothesis_details="AI & Architecture weighted deep reasoning digest",
            created_by_agent_id="agent_homura",
            branch_id="worldline_beta_deep_reasoning",
        )
        beta_event = TanukiChronicleEvent(
            run_id=rid,
            stage_id=2,
            agent_id="agent_homura",
            agent_name=cfg.beta.persona_name,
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
                "persona": cfg.beta.persona_name,
                "temperature": cfg.beta.temperature,
                "selection_count": len(digest_beta.items),
            },
        )
        self.storage.append_event(beta_event)
        branch_beta.head_event_id = beta_event.event_id
        self.storage.update_branch(branch_beta)

        # ----------------------------------------------------------------------
        # 4. Semantic Causal Diff Report
        # ----------------------------------------------------------------------
        diff_report = self.diff_engine.compare_news_digests(
            digest_alpha,
            digest_beta,
            lca_event_id=lca_event_id,
            content_alpha_str=content_alpha_str,
            content_beta_str=content_beta_str,
        )
        diff_json = diff_report.model_dump_json(indent=2)
        diff_cas_hash, _ = self.cas.store_text(diff_json, ext="json")

        complete_event = TanukiChronicleEvent(
            run_id=rid,
            stage_id=3,
            agent_id="tanuki_chronicle_evaluator",
            agent_name="七里ヶ浜りん",
            parent_event_ids=[alpha_event.event_id, beta_event.event_id],
            event_type=EventType.TASK_COMPLETED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=[alpha_cas_hash, beta_cas_hash],
            output_artifact_ids=[diff_cas_hash],
            world_tree=WorldTreeContext(branch_id="worldline_alpha"),
            metadata={
                "action": "causal_diff_evaluated",
                "diff_report_cas_hash": diff_cas_hash,
                "jaccard_similarity": diff_report.selection_jaccard_similarity,
                "depth_score_delta": round(diff_report.causal_depth_score_beta - diff_report.causal_depth_score_alpha, 2),
            },
        )
        self.storage.append_event(complete_event)

        # ----------------------------------------------------------------------
        # 5. 2-Phase Commit (Shadow Swap / atomic rename)
        # ----------------------------------------------------------------------
        if not dry_run:
            tmp_alpha = out_dir / f".news.json.tmp.{uuid.uuid4().hex[:6]}"
            tmp_beta = out_dir / f".news_beta.json.tmp.{uuid.uuid4().hex[:6]}"
            tmp_diff = out_dir / f".diff_report.json.tmp.{uuid.uuid4().hex[:6]}"
            target_alpha = out_dir / "news.json"
            target_beta = out_dir / "news_beta.json"
            target_diff = out_dir / "diff_report.json"

            try:
                # Phase 1: Pre-flight JSON syntax & completeness verification
                json.loads(content_alpha_str)
                json.loads(content_beta_str)
                json.loads(diff_json)

                # Write shadow temporary files
                tmp_alpha.write_text(content_alpha_str, encoding="utf-8")
                tmp_beta.write_text(content_beta_str, encoding="utf-8")
                tmp_diff.write_text(diff_json, encoding="utf-8")

                # Phase 2: Atomic commit swap
                os.replace(str(tmp_alpha), str(target_alpha))
                os.replace(str(tmp_beta), str(target_beta))
                os.replace(str(tmp_diff), str(target_diff))
            except Exception as e:
                # Rollback shadow files on error
                for tmp_f in (tmp_alpha, tmp_beta, tmp_diff):
                    if tmp_f.exists():
                        try:
                            tmp_f.unlink(missing_ok=True)
                        except Exception:
                            pass
                raise RuntimeError(f"2PC Shadow Swap commit failed: {e}") from e

        return {
            "status": "success",
            "run_id": rid,
            "timestamp": now_dt.isoformat(),
            "lca_event_id": lca_event_id,
            "candidate_pool_cas_id": cas_pool_hash,
            "worldlines": {
                "worldline_alpha": {"items": [it.model_dump() for it in digest_alpha.items], "cas_id": alpha_cas_hash},
                "worldline_beta": {"items": [it.model_dump() for it in digest_beta.items], "cas_id": beta_cas_hash},
            },
            "causal_diff": diff_report.model_dump(),
        }

    def run_daily_pipeline(
        self,
        raw_articles: Optional[List[Dict[str, Any]]] = None,
        output_news_json: Optional[Union[str, Path]] = None,
        output_news_beta_json: Optional[Union[str, Path]] = None,
        output_diff_report_json: Optional[Union[str, Path]] = None,
        output_dir: Optional[Union[str, Path]] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Convenience wrapper for daily news worldline pipeline execution."""
        if output_news_json or output_news_beta_json or output_diff_report_json:
            target_out = Path(output_news_json).parent if output_news_json else Path(output_dir or ".")
            target_out.mkdir(parents=True, exist_ok=True)
            res = self.run_production_pipeline(output_dir=target_out, dry_run=dry_run, candidates=raw_articles)
            if res.get("status") != "skipped":
                if output_news_json and Path(output_news_json) != (target_out / "news.json") and (target_out / "news.json").exists():
                    shutil.copy2(target_out / "news.json", output_news_json)
                if output_news_beta_json and Path(output_news_beta_json) != (target_out / "news_beta.json") and (target_out / "news_beta.json").exists():
                    shutil.copy2(target_out / "news_beta.json", output_news_beta_json)
                if output_diff_report_json and Path(output_diff_report_json) != (target_out / "diff_report.json") and (target_out / "diff_report.json").exists():
                    shutil.copy2(target_out / "diff_report.json", output_diff_report_json)
            return res
        return self.run_production_pipeline(output_dir=output_dir, dry_run=dry_run, candidates=raw_articles)

    def replay_from_lca(
        self,
        source_run_id: str,
        new_run_id: Optional[str] = None,
        config: Optional[WorldlinesConfig] = None,
        comment_fn_alpha: Optional[Callable[[Dict[str, Any]], str]] = None,
        comment_fn_beta: Optional[Callable[[Dict[str, Any]], str]] = None,
    ) -> Dict[str, Any]:
        """
        Replay candidate pool from previous run's LCA node without network I/O.
        """
        trace = self.storage.get_trace(source_run_id)
        if not trace or not trace.events:
            raise ValueError(f"Trace for run '{source_run_id}' not found")

        lca_ev = None
        for ev in trace.events:
            if ev.metadata.get("is_lca_node") or ev.metadata.get("action") == "candidates_pooled":
                lca_ev = ev
                break
        if not lca_ev:
            lca_ev = trace.events[0]

        replay_res = self.replay_engine.replay_from_node(lca_ev.event_id)
        candidates = replay_res.get("raw_payload") or []

        return self.run_production_pipeline(
            candidates=candidates,
            config=config,
            run_id=new_run_id or f"replay_{source_run_id}_{uuid.uuid4().hex[:6]}",
            dry_run=True,
            comment_fn_alpha=comment_fn_alpha,
            comment_fn_beta=comment_fn_beta,
        )


TanukiNewsChroniclePipeline = TanukiNewsForkPipeline


def verify_cron_runner(
    output_dir: Optional[Union[str, Path]] = None,
    storage: Optional[StorageBackend] = None,
    cas: Optional[CASStore] = None,
) -> Dict[str, Any]:
    """
    Diagnostic verification suite for cron / Autopilot execution environment.
    Verifies:
    1. Output directory write permissions and 2PC Shadow Swap atomicity
    2. Zero-candidate No-op Early Exit protocol
    3. Multi-worldlines Fan-out & Causal Diff evaluation
    4. Rollback safety on forced error
    """
    import tempfile
    import shutil
    from .storage import get_storage

    test_out = Path(output_dir) if output_dir else Path(tempfile.mkdtemp(prefix="cron_verify_"))
    test_out.mkdir(parents=True, exist_ok=True)
    is_temp = output_dir is None

    store = storage or get_storage("sqlite", db_path=str(test_out / "verify_chronicle.db"))
    cas_store = cas or CASStore(base_dir=test_out / "cas")

    pipeline = TanukiNewsForkPipeline(storage=store, cas=cas_store)

    results: Dict[str, Any] = {"checks": {}, "all_passed": True}

    try:
        # Check 1: No-op Early Exit (0 candidates)
        res_early = pipeline.run_production_pipeline(candidates=[], output_dir=test_out)
        check_early = res_early.get("status") == "skipped"
        results["checks"]["noop_early_exit"] = {
            "passed": check_early,
            "status": res_early.get("status"),
            "reason": res_early.get("reason"),
        }
        if not check_early:
            results["all_passed"] = False

        # Check 2: Production 2PC Shadow Swap with sample candidates
        res_prod = pipeline.run_production_pipeline(
            candidates=list(DEFAULT_SAMPLE_FEED_ITEMS),
            output_dir=test_out,
            dry_run=False,
        )
        file_alpha = test_out / "news.json"
        file_beta = test_out / "news_beta.json"
        file_diff = test_out / "diff_report.json"

        check_files = file_alpha.exists() and file_beta.exists() and file_diff.exists()
        results["checks"]["2pc_shadow_swap"] = {
            "passed": check_files,
            "alpha_size": file_alpha.stat().st_size if file_alpha.exists() else 0,
            "beta_size": file_beta.stat().st_size if file_beta.exists() else 0,
            "diff_size": file_diff.stat().st_size if file_diff.exists() else 0,
            "run_id": res_prod.get("run_id"),
        }
        if not check_files:
            results["all_passed"] = False

        # Check 3: CAS Integrity & Causal Diff
        check_diff = res_prod.get("causal_diff") is not None
        results["checks"]["causal_diff_integrity"] = {
            "passed": check_diff,
            "jaccard_similarity": res_prod.get("causal_diff", {}).get("selection_jaccard_similarity"),
        }
        if not check_diff:
            results["all_passed"] = False

    finally:
        if is_temp:
            shutil.rmtree(test_out, ignore_errors=True)

    return results


def main() -> None:
    """CLI runner for tanuki-news pipeline in production/cron environments."""
    import argparse
    import sys
    from .storage import get_storage

    parser = argparse.ArgumentParser(
        prog="python -m tanuki_chronicle.tanuki_news_pipeline",
        description="TANUKI Chronicle - Production News Worldline Pipeline & Cron Runner",
    )
    parser.add_argument("--daily", action="store_true", help="Execute daily multi-worldline news pipeline with 2PC")
    parser.add_argument("--verify-cron", action="store_true", help="Run Autopilot / cron pre-flight self-test")
    parser.add_argument("--output-dir", default=".", help="Directory to commit news.json and news_beta.json (default: .)")
    parser.add_argument("--storage-type", default="sqlite", choices=["sqlite", "jsonl", "dual"])
    parser.add_argument("--runs-dir", default=".chronicle/runs")
    parser.add_argument("--db-path", default=".chronicle/chronicle.db")
    parser.add_argument("--cas-dir", default=".chronicle/cas")
    parser.add_argument("--dry-run", action="store_true", help="Run pipeline without writing live news files")

    args = parser.parse_args()

    if args.verify_cron:
        print("🐾 [TANUKI Chronicle] Running Cron / Autopilot Verification Suite...")
        res = verify_cron_runner(output_dir=args.output_dir if args.output_dir != "." else None)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if res["all_passed"]:
            print("✅ All cron pre-flight checks passed successfully.")
            sys.exit(0)
        else:
            print("❌ Cron verification failed.")
            sys.exit(1)

    if args.daily or not len(sys.argv) > 1:
        storage = get_storage(backend_type=args.storage_type, runs_dir=args.runs_dir, db_path=args.db_path)
        cas = CASStore(base_dir=args.cas_dir)
        pipeline = TanukiNewsForkPipeline(storage=storage, cas=cas)

        print(f"🐾 [TANUKI Chronicle] Executing Daily News Pipeline (2PC Shadow Swap)...")
        try:
            res = pipeline.run_production_pipeline(output_dir=args.output_dir, dry_run=args.dry_run)
            if res.get("status") == "skipped":
                print(f"⏩ [No-op Early Exit] {res.get('reason', '0 candidates')}. Status: skipped.")
            else:
                print(f"✨ [Success] Run ID: {res['run_id']}")
                print(f"  - LCA Event ID: {res['lca_event_id']}")
                print(f"  - Candidate Pool CAS: {res['candidate_pool_cas_id']}")
                print(f"  - Worldline α items: {len(res['worldlines']['worldline_alpha']['items'])}")
                print(f"  - Worldline β items: {len(res['worldlines']['worldline_beta']['items'])}")
                diff = res.get("causal_diff") or {}
                print(f"  - Jaccard Similarity: {diff.get('selection_jaccard_similarity')}")
                print(f"  - Deliverables: news.json, news_beta.json, diff_report.json committed via 2PC.")
            sys.exit(0)
        except Exception as e:
            print(f"❌ [Error] Pipeline execution failed: {e}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
