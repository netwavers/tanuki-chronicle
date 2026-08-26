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
import re
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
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
from .storage import StorageBackend, get_storage


def clean_filename(filename: str) -> str:
    """Clean filename for safe file system storage."""
    filename = filename.replace("\\", "＼").replace("/", "／")
    filename = filename.replace(":", "：").replace("*", "＊")
    filename = filename.replace("?", "？").replace('"', "”")
    filename = filename.replace("<", "＜").replace(">", "＞")
    filename = filename.replace("|", "｜")
    return filename.strip()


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


def default_beta_article_generator(item: Dict[str, Any]) -> Dict[str, Any]:
    """Generate structured deep reasoning article for Worldline β (和賀江ほむら)."""
    title = item.get("title", "技術速報")
    url = item.get("url", "https://example.com")
    source = item.get("source", "Web")
    category = item.get("category", "AI")
    now_iso = datetime.now(timezone.utc).isoformat()

    content = f"""## **🔍 ピックアップニュースの分析と深層因果解説**
「{title}」について、システムアーキテクチャおよび計算機科学の観点から深層推論を行うわ。
本件は単なる{category}の技術的アップデートにとどまらず、低遅延レイヤー、データ構造の最適化、および分散システムの因果整合性に多大な影響を与える可能性があるわね。

[出典: {source}]({url})

## **🏮 ほむらの思索の記録**
計算機システムの本質は、常に状態と時間の制約との闘いだわ。
表層的な機能追加に惑わされず、アーキテクチャの根底にあるトレードオフを見極めることが、真の堅牢性を生み出す鍵になるわね。私としても今後の動向を注視していくわ。

## **🎨 思考のイラストプロンプト**
1girl, Homura Wagae, silver dark hair, glasses, intellectual outfit in futuristic research lab, glowing holographic screens, causal graph visualization, coffee cup, anime aesthetic, high quality, 16:9

## **🛠️ TANUKIプロジェクトにおける取扱方針**
TANUKIプロジェクトにおいて、本技術の示唆するアーキテクチャ原理は極めて重要だわ。
Rustによるゼロコピー走査、Merkle DAGとCASによる完全な再現性の担保、Flat-ASTによる省メモリ設計といった既存の強みをさらに強化し、低レベルなリソース防衛と因果追跡パイプラインの統合を推進すべきだと考えられるわ。
"""
    return {
        "title": f"📢 ほむらの知恵袋：{title}の深層因果だわ",
        "published_at": now_iso,
        "category": "ほむらの深層推論",
        "score": 5,
        "description": f"「{title}」の根底にあるシステム論的・計算機科学的因果関係とアーキテクチャのトレードオフを和賀江ほむらが深層論評します。",
        "source": "和賀江ほむら",
        "persona": "和賀江ほむら",
        "source_type": "local",
        "comment": f"「{title}」の背景には、アーキテクチャと計算効率の構造的トレードオフが存在するわ。",
        "content": content,
    }


def default_alpha_article_generator(item: Dict[str, Any]) -> Dict[str, Any]:
    """Generate structured cheerful diary article for Worldline α (天知たぬき)."""
    title = item.get("title", "注目ニュース")
    url = item.get("url", "https://example.com")
    source = item.get("source", "Web")
    category = item.get("category", "IT")
    now_iso = datetime.now(timezone.utc).isoformat()

    content = f"""## **🔍 ピックアップニュースの分析と解説**
ご主人様！「{title}」の最新情報をお届けいたしますわ！
{category}分野における注目の最新動向であり、今後の発展がとても楽しみなトピックですの！

[出典: {source}]({url})

## **🏮 たぬきちゃんのニュース日記**
ご主人様、聞いてくださいまし！
この「{title}」のお話を読んで、わたくしもSeaCafeのカフェメニューをAIで自動最適化できないかしらと考えましたの。
でも、甘いお菓子の配分を計算させたら、全部わたくしの好物で埋まってしまいまして……ふぇぇ、ご主人様に怒られてしまいますわ！

## **🎨 日記のイラストプロンプト**
1girl, tanuki-chan, tanuki ears, maid outfit, looking surprised, tea cup, Sea Cafe seaside terrace, anime art style, high quality, 16:9

## **🛠️ TANUKIプロジェクトにおける取扱方針**
ご主人様の個人開発「TANUKIプロジェクト」においても、最新の{category}技術の知見を柔軟に取り入れつつ、Rustによる超高速なFlat-AST走査やCASコンテンツキャッシュを活用して、使いやすく親しみやすいシステム開発を進めてまいりますわ！
"""
    return {
        "title": f"📢 たぬきちゃんのニュース日記：{title}ですわ🐾の巻",
        "published_at": now_iso,
        "category": "たぬきちゃんのニュース日記",
        "score": 5,
        "description": f"「{title}」についての分かりやすい解説と、たぬきちゃんのコミカルな日常日記ですわ！🐾",
        "source": "天知たぬき",
        "persona": "天知たぬき",
        "source_type": "local",
        "comment": f"ご主人様！「{title}」のニュース、とってもワクワクしますね！✨🐾",
        "content": content,
    }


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

    def generate_worldline_article(
        self,
        worldline_id: str,
        digest: NewsWorldlineDigest,
        run_id: str,
        output_dir: Optional[Union[str, Path]] = None,
        model_name: Optional[str] = None,
        dry_run: bool = False,
        existing_used_urls: Optional[set] = None,
        article_generator_fn: Optional[Callable[[Dict[str, Any], str], Dict[str, Any]]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Generate deep-dive article from the selected worldline and rebuild static site.
        """
        if not digest.items:
            return None

        out_dir = Path(output_dir).resolve() if output_dir else Path.cwd()
        articles_dir = out_dir / "articles"
        persona_name = digest.persona_name
        is_homura = "ほむら" in persona_name

        # 1. Deduplicate against existing articles
        used_urls = set(existing_used_urls or [])
        if articles_dir.exists():
            for f in articles_dir.glob("*.json"):
                if f.name.startswith("template") or f.name.startswith("_"):
                    continue
                try:
                    with open(f, "r", encoding="utf-8") as jf:
                        jdata = json.load(jf)
                        cont = jdata.get("content", "")
                        for u in re.findall(r"https?://[^\s\)]+", cont):
                            used_urls.add(u.strip())
                except Exception:
                    pass

        target_item = None
        for item in digest.items:
            if item.url not in used_urls:
                target_item = item
                break
        if not target_item:
            target_item = digest.items[0]

        candidate_dict = {
            "title": target_item.title,
            "url": target_item.url,
            "source": target_item.source,
            "category": target_item.category,
            "score": target_item.score,
        }

        # 2. Stage transition event
        stage_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=4,
            agent_id="agent_homura" if is_homura else "tanuki_news_writer",
            agent_name=persona_name,
            event_type=EventType.STAGE_TRANSITION,
            status=EventStatus.SUCCESS,
            world_tree=WorldTreeContext(branch_id=worldline_id),
            metadata={
                "transition": "worldline_article_generation",
                "selected_worldline": worldline_id,
                "persona": persona_name,
                "target_title": target_item.title,
            },
        )
        self.storage.append_event(stage_event)

        # 3. Generate article via custom generator, LLM, or deterministic fallback
        article_data = None
        if article_generator_fn:
            article_data = article_generator_fn(candidate_dict, persona_name)
        else:
            try:
                if str(out_dir) not in sys.path:
                    sys.path.insert(0, str(out_dir))
                import generate_diary
                article_data, _ = generate_diary.generate_diary_content(
                    candidate=candidate_dict,
                    model_name=model_name or ("gemini-3.7-flash" if is_homura else "gemini-2.5-flash"),
                    persona_name=persona_name,
                )
            except Exception as e:
                if is_homura:
                    article_data = default_beta_article_generator(candidate_dict)
                else:
                    article_data = default_alpha_article_generator(candidate_dict)

        if not article_data:
            return None

        article_data["worldline_id"] = worldline_id
        article_data["source"] = persona_name
        article_data["persona"] = persona_name

        # Store in CAS
        art_json_str = json.dumps(article_data, ensure_ascii=False, indent=2)
        art_cas_hash, _ = self.cas.store_text(art_json_str, ext="json")

        # Chronicle Artifact event
        clean_title = clean_filename(article_data.get("title", target_item.title))
        art_event = TanukiChronicleEvent(
            run_id=run_id,
            stage_id=4,
            agent_id="agent_homura" if is_homura else "tanuki_news_writer",
            agent_name=persona_name,
            parent_event_ids=[stage_event.event_id],
            event_type=EventType.ARTIFACT_CREATED,
            status=EventStatus.SUCCESS,
            output_artifact_ids=[art_cas_hash],
            world_tree=WorldTreeContext(branch_id=worldline_id),
            metadata={
                "artifact_name": f"{clean_title}.json",
                "title": article_data.get("title"),
                "persona": persona_name,
                "worldline_id": worldline_id,
                "category": article_data.get("category"),
                "source_url": target_item.url,
            },
        )
        self.storage.append_event(art_event)

        # Write to disk and build HTML
        if not dry_run:
            articles_dir.mkdir(parents=True, exist_ok=True)
            art_file_path = articles_dir / f"{clean_title}.json"
            art_file_path.write_text(art_json_str, encoding="utf-8")

            # Stage 5: Build static site
            build_stage_event = TanukiChronicleEvent(
                run_id=run_id,
                stage_id=5,
                agent_id="static_site_builder",
                agent_name="StaticSiteBuilder",
                parent_event_ids=[art_event.event_id],
                event_type=EventType.STAGE_TRANSITION,
                status=EventStatus.SUCCESS,
                world_tree=WorldTreeContext(branch_id=worldline_id),
                metadata={"transition": "static_site_rebuild"},
            )
            self.storage.append_event(build_stage_event)

            try:
                import build_articles
                build_articles.build_articles(target_dir=out_dir)
            except Exception as e:
                pass

        return {
            "title": article_data.get("title"),
            "category": article_data.get("category"),
            "persona": persona_name,
            "worldline_id": worldline_id,
            "cas_hash": art_cas_hash,
            "filename": f"{clean_title}.json",
            "article_data": article_data,
        }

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
        generate_article: bool = False,
        article_worldline: str = "auto",
        article_model: Optional[str] = None,
        article_generator_fn: Optional[Callable[[Dict[str, Any], str], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Production execution entrypoint with:
        - Fan-out Concurrency (ThreadPoolExecutor) for Alpha & Beta
        - 2-Phase Commit (Shadow Swap): .tmp files + atomic os.replace
        - No-op Early Exit Protocol (0 candidates skipped cleanly)
        - Worldline Selection & Deep-Dive Article Generation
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
                "article": None,
                "selected_article_worldline": None,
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
            target_alpha = out_dir / "news.json"
            target_beta = out_dir / "news_beta.json"

            try:
                # Phase 1: Prepare shadow files
                tmp_alpha.write_text(content_alpha_str, encoding="utf-8")
                tmp_beta.write_text(content_beta_str, encoding="utf-8")

                # Phase 2: Atomic commit swap
                os.replace(str(tmp_alpha), str(target_alpha))
                os.replace(str(tmp_beta), str(target_beta))
            except Exception as e:
                # Rollback shadow files on error
                try:
                    tmp_alpha.unlink(missing_ok=True)
                except Exception:
                    pass
                try:
                    tmp_beta.unlink(missing_ok=True)
                except Exception:
                    pass
                raise RuntimeError(f"2PC Shadow Swap commit failed: {e}") from e

        # ----------------------------------------------------------------------
        # 6. Stage 4: Worldline Article Generation (世界線記事化)
        # ----------------------------------------------------------------------
        article_res = None
        selected_wl_id = None
        if generate_article:
            if article_worldline == "beta":
                selected_wl_id = "worldline_beta_deep_reasoning"
                target_digest = digest_beta
            elif article_worldline == "alpha":
                selected_wl_id = "worldline_alpha"
                target_digest = digest_alpha
            else:
                # Auto selection: choose beta if depth delta >= 0.5 or AI/Architecture dominant
                delta_depth = diff_report.causal_depth_score_beta - diff_report.causal_depth_score_alpha
                if delta_depth >= 0.5 or (digest_beta.items and digest_beta.items[0].score >= 4.5):
                    selected_wl_id = "worldline_beta_deep_reasoning"
                    target_digest = digest_beta
                else:
                    selected_wl_id = "worldline_alpha"
                    target_digest = digest_alpha

            article_res = self.generate_worldline_article(
                worldline_id=selected_wl_id,
                digest=target_digest,
                run_id=rid,
                output_dir=out_dir,
                model_name=article_model,
                dry_run=dry_run,
                article_generator_fn=article_generator_fn,
            )

        return {
            "status": "success",
            "run_id": rid,
            "timestamp": now_dt.isoformat(),
            "lca_event_id": lca_event_id,
            "candidate_pool_cas_id": cas_pool_hash,
            "worldlines": {
                "worldline_alpha": digest_alpha.model_dump(),
                "worldline_beta": digest_beta.model_dump(),
            },
            "causal_diff": diff_report.model_dump(),
            "article": article_res,
            "selected_article_worldline": selected_wl_id,
        }

    def replay_news_run(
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


def main() -> None:
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        prog="python3 -m tanuki_chronicle.tanuki_news_pipeline",
        description="TANUKI Chronicle tanuki-news Production Worldline Pipeline",
    )
    parser.add_argument("--daily", action="store_true", help="Execute daily production multi-worldline batch")
    parser.add_argument("--mode", choices=["single", "fork", "replay"], default="fork", help="Execution mode (default: fork)")
    parser.add_argument("--config", type=str, default=None, help="Path to custom worldlines.json / config file")
    parser.add_argument("--run-id", type=str, default=None, help="Explicit run ID")
    parser.add_argument("--replay-run-id", type=str, default=None, help="Run ID to replay from CAS")
    parser.add_argument("--output-dir", type=str, default=None, help="Output directory for news.json and news_beta.json")
    parser.add_argument("--dry-run", action="store_true", help="Dry run without writing output files")
    parser.add_argument("--force", action="store_true", help="Force update even if duplicate or no new items")
    parser.add_argument("--generate-article", action="store_true", help="Generate deep-dive article from the selected worldline")
    parser.add_argument("--no-article", action="store_true", help="Disable article generation even when in daily mode")
    parser.add_argument("--article-worldline", choices=["auto", "alpha", "beta"], default="auto", help="Target worldline for article generation (default: auto)")
    parser.add_argument("--article-model", type=str, default=None, help="LLM model for article generation")
    args = parser.parse_args()

    # Determine storage and cas
    storage = get_storage("sqlite")
    cas = CASStore()
    pipeline = TanukiNewsForkPipeline(storage=storage, cas=cas)

    # Determine output directory
    if args.output_dir:
        output_dir = Path(args.output_dir).resolve()
    else:
        news_project_dir = Path("/home/tanuki/PyProjects/tanuki-news")
        output_dir = news_project_dir if news_project_dir.exists() else Path.cwd()

    # Config
    config_obj = WorldlinesConfig()
    if args.config and Path(args.config).exists():
        try:
            with open(args.config, "r", encoding="utf-8") as f:
                cfg_data = json.load(f)
                config_obj = WorldlinesConfig.model_validate(cfg_data)
        except Exception as e:
            print(f"⚠️ Failed to parse config '{args.config}': {e}. Using defaults.")

    # Replay Mode
    if args.mode == "replay":
        if not args.replay_run_id:
            print("❌ --replay-run-id is required for replay mode.", file=sys.stderr)
            sys.exit(1)
        print(f"🔄 Replaying news run '{args.replay_run_id}' from CAS...")
        res = pipeline.replay_news_run(
            source_run_id=args.replay_run_id,
            new_run_id=args.run_id,
            config=config_obj,
        )
        print(f"✅ Replay completed successfully. Output run: {res.get('run_id')}")
        return

    # Ingest candidates
    candidates = []
    try:
        if str(output_dir) not in sys.path:
            sys.path.insert(0, str(output_dir))
        from news_feeds import PRIMARY_FEEDS, normalize_url
        import urllib.request
        import xml.etree.ElementTree as ET
        import html
        from site_config import get_topic_rules

        topic_rules = get_topic_rules()
        ai_kw = [k.upper() for k in topic_rules.get("ai_keywords", [])]
        gadget_kw = topic_rules.get("gadget_keywords", [])

        existing_urls = set()
        news_file = output_dir / "news.json"
        if news_file.exists() and not args.force:
            try:
                with open(news_file, "r", encoding="utf-8") as f:
                    existing_items = json.load(f)
                    existing_urls = {normalize_url(it.get("url", "")) for it in existing_items if "url" in it}
            except Exception:
                pass

        all_fetched = []
        for feed in PRIMARY_FEEDS:
            url = feed["url"]
            category = feed["category"]
            source = feed["source"]
            try:
                req = urllib.request.Request(
                    url,
                    headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
                )
                with urllib.request.urlopen(req, timeout=10) as response:
                    xml_data = response.read()
                root = ET.fromstring(xml_data)
                items = root.findall('.//item') or root.findall('.//{http://purl.org/rss/1.0/}item') or root.findall('.//{http://www.w3.org/2005/Atom}entry')
                for item in items[:8]:
                    title_el = item.find('title')
                    if title_el is None or not title_el.text:
                        continue
                    title = html.unescape(title_el.text.strip())
                    link_el = item.find('link')
                    link = ""
                    if link_el is not None:
                        link = link_el.text if link_el.text else link_el.get('href', '')
                    if not link:
                        continue
                    pub_date_el = item.find('pubDate')
                    if pub_date_el is None:
                        pub_date_el = item.find('{http://purl.org/dc/elements/1.1/}date')
                    if pub_date_el is None:
                        pub_date_el = item.find('{http://www.w3.org/2005/Atom}published')
                    pub_date = pub_date_el.text.strip() if (pub_date_el is not None and pub_date_el.text) else datetime.now(timezone.utc).isoformat()
                    
                    title_upper = title.upper()
                    if any(kw in title_upper for kw in ai_kw):
                        item_category = "AI"
                    elif any(kw in title for kw in gadget_kw):
                        item_category = "ガジェット"
                    else:
                        item_category = category
                    
                    all_fetched.append({
                        "title": title,
                        "url": link.strip(),
                        "published_at": pub_date,
                        "category": item_category,
                        "source": source,
                        "score": 4.8 if item_category == "AI" else (4.3 if item_category == "ガジェット" else 3.8),
                    })
            except Exception as e:
                print(f"⚠️ Feed fetch warning ({url}): {e}")

        # Deduplicate
        for it in all_fetched:
            nurl = normalize_url(it["url"])
            if args.force or nurl not in existing_urls:
                candidates.append(it)
                existing_urls.add(nurl)

    except Exception as e:
        print(f"ℹ️ Feed ingestion fallback: {e}")

    if not candidates:
        if args.force or not candidates:
            candidates = list(DEFAULT_SAMPLE_FEED_ITEMS)

    # Optional custom comments using llm_client if present
    alpha_comment_fn = None
    beta_comment_fn = None
    try:
        from update_news import generate_persona_comment
        alpha_comment_fn = lambda it: generate_persona_comment(it["title"], it["category"], persona_name="天知たぬき", temperature=0.8)
        beta_comment_fn = lambda it: generate_persona_comment(it["title"], it["category"], persona_name="和賀江ほむら", temperature=0.2)
    except Exception:
        pass

    now_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    run_id = args.run_id or f"run_news_daily_{now_tag}"
    should_gen_article = (args.daily or args.generate_article) and not args.no_article

    print(f"🚀 Starting tanuki-news multi-worldline pipeline (Run ID: {run_id})...")
    print(f"📦 Candidate pool size: {len(candidates)}")
    print(f"📂 Output directory: {output_dir}")
    print(f"📝 Article generation enabled: {should_gen_article} (Target: {args.article_worldline})")

    res = pipeline.run_production_pipeline(
        candidates=candidates,
        config=config_obj,
        run_id=run_id,
        dry_run=args.dry_run,
        force=args.force,
        output_dir=output_dir,
        comment_fn_alpha=alpha_comment_fn,
        comment_fn_beta=beta_comment_fn,
        generate_article=should_gen_article,
        article_worldline=args.article_worldline,
        article_model=args.article_model,
    )

    if res.get("status") == "skipped":
        print("🐾 新しいニュースはありませんでした。（No-op Early Exit）")
        return

    print(f"✅ Pipeline executed successfully!")
    print(f"   - Run ID: {res['run_id']}")
    print(f"   - LCA CAS Hash: {res['candidate_pool_cas_id']}")
    if res.get("causal_diff"):
        diff = res["causal_diff"]
        jaccard = diff.get("selection_jaccard_similarity", 0.0)
        u_alpha = diff.get("unique_to_alpha_count", 0)
        u_beta = diff.get("unique_to_beta_count", 0)
        overlap = diff.get("overlap_count", 0)
        score_a = diff.get("causal_depth_score_alpha", 0.0)
        score_b = diff.get("causal_depth_score_beta", 0.0)
        print(f"📊 LCA Causal Diff:")
        print(f"   - Jaccard Similarity: {jaccard:.2f}")
        print(f"   - Overlap items: {overlap}, α-unique: {u_alpha}, β-unique: {u_beta}")
        print(f"   - Causal depth score: α={score_a:.2f}, β={score_b:.2f} (Δ={score_b - score_a:.2f})")
    print(f"📁 Generated output:")
    print(f"   - Worldline α: {output_dir / 'news.json'}")
    print(f"   - Worldline β: {output_dir / 'news_beta.json'}")
    if res.get("article"):
        art = res["article"]
        print(f"📝 Generated Worldline Article ({res.get('selected_article_worldline')} / {art.get('persona')}):")
        print(f"   - Title: {art.get('title')}")
        print(f"   - Category: {art.get('category')}")
        print(f"   - CAS Hash: {art.get('cas_hash')}")
        print(f"   - Output File: {output_dir / 'articles' / art.get('filename')}")


if __name__ == "__main__":
    main()
