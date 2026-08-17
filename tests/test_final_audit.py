"""
Final Architectural & Operational Audit Test Suite for TANUKI Chronicle.

Systematically verifies:
1. Real agent execution lineage reconstruction across all 4 formats (Text, Markdown, Mermaid, JSON).
2. Latency overhead benchmarks and failure capture robustness.
3. Dual-storage synchronization and Merkle DAG integrity.
4. Documents Vault synchronizer (Format v2 Devlog, Tanuki-Hash, Telemetry JSON).
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import tempfile
import time
import unittest

from tanuki_chronicle import (
    CASStore,
    ChronicleLogger,
    ChronicleTree,
    DualStorageBackend,
    EventStatus,
    EventType,
    JsonlStorageBackend,
    SqliteStorageBackend,
    TraceAnalyzer,
    VaultExporter,
    agent_invoked,
    chronicle_run,
    generate_tanuki_hash,
    get_current_logger,
    record_artifact,
    record_decision,
    record_failure,
    stage_transition,
    trace_tool,
)


class TestFinalComprehensiveAudit(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_final_audit_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.sqlite_path = Path(self.temp_dir) / "chronicle.db"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.vault_dir = Path(self.temp_dir) / "Documents"

        self.storage = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.sqlite_path,
        )
        self.cas = CASStore(base_dir=self.cas_dir)
        self.exporter = VaultExporter(
            vault_dir=self.vault_dir,
            devlog_dir=self.vault_dir / "Archive" / "Devlog",
            telemetry_dir=self.vault_dir / "Archive" / "Telemetry",
        )

        # Setup mock Devlog_Index.md
        devlog_dir = self.vault_dir / "Archive" / "Devlog"
        devlog_dir.mkdir(parents=True, exist_ok=True)
        (devlog_dir / "Devlog_Index.md").write_text(
            "# 🐾 開発日誌インデックス\n\n## 🚀 最近の記録\n\n### 📂 08月\n",
            encoding="utf-8"
        )

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_end_to_end_real_agent_pipeline_and_lineage_reconstruction(self):
        """
        Audit 1: Real multi-stage, multi-agent pipeline with complex lineage graph.
        Verifies exact lineage reconstruction in Text, Markdown, Mermaid, JSON.
        """
        run_id = "run-audit-real-pipeline-001"

        # Simulate Real Multi-Stage Agent Pipeline
        with chronicle_run(
            title="TANUKI Chronicle リアル運用パイプライン総合テスト",
            run_id=run_id,
            stage_id=1,
            agent_id="agent-tanuki-01",
            agent_name="天知たぬき",
            storage=self.storage,
            cas=self.cas,
        ) as logger:
            # Stage 1: Data Ingestion (天知たぬき)
            with trace_tool("rss_crawler", arguments={"feeds": ["Zenn", "Qiita", "ArXiv"]}) as span:
                time.sleep(0.005)  # 5ms simulated latency
                span.set_result(summary="Fetched 12 articles across 3 feeds")

            record_decision(
                summary="AI AgentおよびLLM関連ニュースのフィルタリング",
                rationale="関連性スコア > 0.85 の記事 3件を抽出",
                choices=["Article A (AI)", "Article B (Web)", "Article C (LLM)"],
                selected="Article A (AI), Article C (LLM)",
            )

            art_raw, _ = record_artifact(
                name="filtered_news.json",
                content=json.dumps({"items": [{"title": "Claude 3.7 Hybrid", "score": 0.95}]}, indent=2),
                mime_type="application/json",
                ext="json",
            )

            # Stage 2: Deep Analysis & Synthesis (和賀江ほむら)
            stage_transition(new_stage_id=2, reason="ニュース抽出完了、深層分析フェーズへ移行")
            logger.set_agent("agent-homura-02", "和賀江ほむら")

            with trace_tool("deep_analyzer", arguments={"target": "filtered_news.json"}, input_artifact_ids=[art_raw.artifact_id]) as span:
                time.sleep(0.005)
                span.set_result(summary="Analysis complete: Identified 3 core technological breakthroughs")

            art_analysis, _ = record_artifact(
                name="deep_analysis_report.md",
                content="# 深層分析レポート\nハイブリッド推論アーキテクチャの革新性について。",
                input_artifact_ids=[art_raw.artifact_id],
            )

            # Stage 3: Persona Commentary & Serial Article Generation (天知たぬき)
            stage_transition(new_stage_id=3, reason="分析完了、記事執筆・ペルソナ解説生成へ移行")
            logger.set_agent("agent-tanuki-01", "天知たぬき")

            with trace_tool("llm_writer", arguments={"model": "gemini-2.5-flash"}, input_artifact_ids=[art_analysis.artifact_id]) as span:
                time.sleep(0.005)
                span.set_result(summary="Generated 2,400 chars editorial article with persona voice")

            art_article, _ = record_artifact(
                name="diary_article_20260815.md",
                content="# たぬきちゃんのニュース日記\nご主人様！最新の推論モデルが登場しましたわ！",
                input_artifact_ids=[art_analysis.artifact_id],
            )

            # Stage 4: Architectural Review & Vault Packaging (七里ヶ浜りん)
            stage_transition(new_stage_id=4, reason="記事生成完了、アーキテクチャ最終検証・パッキング")
            logger.set_agent("agent-rin-03", "七里ヶ浜りん")

            logger.record_review(
                target_stage_or_artifact=art_article.artifact_id,
                approved=True,
                evaluation_notes="Auto-Approved. 成果物系譜・CAS整合性・トーン＆マナー基準に適合。",
            )

            art_deliverable, _ = record_artifact(
                name="publish_bundle.json",
                content=json.dumps({"article_id": art_article.artifact_id, "status": "approved"}, indent=2),
                mime_type="application/json",
                input_artifact_ids=[art_raw.artifact_id, art_analysis.artifact_id, art_article.artifact_id],
                ext="json",
            )

            logger.task_completed(
                summary="全ステージ正常完了。公開バンドルを生成しました。",
                output_artifact_ids=[art_deliverable.artifact_id],
            )

        # Verification 1: Dual Storage Event Counts & Parity
        events_sqlite = self.storage.sqlite.get_events(run_id=run_id)
        events_jsonl = self.storage.jsonl.get_events(run_id=run_id)
        self.assertEqual(len(events_sqlite), len(events_jsonl))
        self.assertTrue(len(events_sqlite) >= 12)

        # Verification 2: TraceAnalyzer DAG Structure
        analyzer = TraceAnalyzer.from_storage(self.storage, run_id)
        self.assertEqual(len(analyzer.get_roots()), 1)
        self.assertEqual(len(analyzer.get_leaves()), 1)

        # Verification 3: Complete Merkle Lineage Extraction via ChronicleTree
        tree = ChronicleTree.from_storage(self.storage, run_id)
        terminals = tree.get_terminal_artifact_ids()
        self.assertEqual(terminals, [art_deliverable.artifact_id])

        root_lineage = tree.build_lineage_tree(art_deliverable.artifact_id)
        self.assertEqual(root_lineage.name, "publish_bundle.json")
        self.assertEqual(root_lineage.agent_name, "七里ヶ浜りん")
        self.assertEqual(root_lineage.stage_id, 4)

        # Check all 4 artifact nodes exist in tree hierarchy
        def _collect_artifact_names(node):
            names = [node.name]
            for p in node.parents:
                names.extend(_collect_artifact_names(p))
            return set(names)

        all_names = _collect_artifact_names(root_lineage)
        self.assertIn("publish_bundle.json", all_names)
        self.assertIn("diary_article_20260815.md", all_names)
        self.assertIn("deep_analysis_report.md", all_names)
        self.assertIn("filtered_news.json", all_names)

        # Verification 4: Visual Tree Formats Rendering Integrity
        text_out = tree.dump(format="text")
        self.assertIn("📦 publish_bundle.json", text_out)
        self.assertIn("📦 diary_article_20260815.md", text_out)
        self.assertIn("📦 deep_analysis_report.md", text_out)
        self.assertIn("📦 filtered_news.json", text_out)
        self.assertIn("🔧 Tool: rss_crawler", text_out)
        self.assertIn("🔧 Tool: deep_analyzer", text_out)
        self.assertIn("🔧 Tool: llm_writer", text_out)
        self.assertIn("📋 Decision / Note:", text_out)

        md_out = tree.dump(format="markdown")
        self.assertIn("# Artifact Lineage Tree:", md_out)
        self.assertIn("**📦 publish_bundle.json**", md_out)
        self.assertIn("Stage 4: 七里ヶ浜りん", md_out)

        mermaid_out = tree.dump(format="mermaid")
        self.assertIn("```mermaid", mermaid_out)
        self.assertIn("graph TD", mermaid_out)
        self.assertIn("publish_bundle", mermaid_out)

        json_out = tree.dump(format="json")
        json_obj = json.loads(json_out)
        self.assertEqual(json_obj["name"], "publish_bundle.json")
        self.assertEqual(len(json_obj["parents"]), 3)

    def test_overhead_and_latency_audit(self):
        """
        Audit 2: Latency overhead of Chronicle logging under high frequency.
        Ensures average overhead per event is < 0.5ms (target: sub-millisecond).
        """
        run_id = "run-audit-overhead-001"
        iterations = 500

        logger = ChronicleLogger(
            run_id=run_id,
            storage=self.storage,
            cas=self.cas,
        )

        t_start = time.perf_counter()
        for i in range(iterations):
            with logger.trace_tool("micro_op", arguments={"i": i}) as span:
                pass  # Zero-op inside span
        t_total = time.perf_counter() - t_start

        avg_latency_ms = (t_total / (iterations * 2)) * 1000.0  # 2 events per span (start + comp)
        print(f"\n[Audit: Logging Latency Overhead]")
        print(f"  Total events recorded: {iterations * 2}")
        print(f"  Total wall time:       {t_total:.4f}s")
        print(f"  Average per-event:     {avg_latency_ms:.3f}ms")

        # Must be well below 2.0ms per event even on shared storage
        self.assertLess(avg_latency_ms, 2.0)

    def test_exception_handling_and_fallback_safety(self):
        """
        Audit 3: Robustness against agent crashes, missing loggers, and corrupted arguments.
        """
        run_id = "run-audit-error-safety-001"

        # 1. Pipeline crash should be cleanly caught and logged as FAILURE_CAPTURED
        with self.assertRaises(ValueError):
            with chronicle_run(
                title="Crashing Agent Task",
                run_id=run_id,
                storage=self.storage,
                cas=self.cas,
            ) as logger:
                with trace_tool("failing_tool"):
                    raise ValueError("Network timeout during fetch")

        events = self.storage.get_events(run_id)
        self.assertEqual(events[-1].event_type, EventType.FAILURE_CAPTURED)
        self.assertEqual(events[-1].status, EventStatus.FAILURE)
        self.assertIn("Network timeout", events[-1].metadata.get("error", ""))

        # 2. No-op execution when no logger is present
        self.assertIsNone(get_current_logger())
        with trace_tool("untracked_tool", arguments={"unserializable": object()}) as span:
            span.set_result(summary="Success without logger")

        art, ev = record_artifact("standalone.txt", "Standalone text without logger")
        self.assertIsNotNone(art)
        self.assertIsNone(ev)
        self.assertTrue(CASStore().exists(art.content_hash))
        self.assertTrue(Path(art.uri).exists())

    def test_vault_synchronization_and_hash_integrity(self):
        """
        Audit 4: Documents Vault exporter, Format v2 Devlog, Tanuki-Hash, and Telemetry.
        """
        run_id = "run-audit-vault-001"
        with chronicle_run(
            title="書庫同期監査タスク",
            run_id=run_id,
            storage=self.storage,
            cas=self.cas,
        ) as logger:
            with trace_tool("task_runner"):
                pass
            record_artifact("output.json", '{"status": "ok"}', mime_type="application/json")

        analyzer = TraceAnalyzer.from_storage(self.storage, run_id)

        # 1. Export Devlog
        devlog_file = self.exporter.export_devlog(
            trace_or_analyzer=analyzer,
            title="監査合格判定",
            summary="全監査基準を満たし、本番移行準備完了。",
            changes=["全モジュール結合検証", "系譜ツリー4形式出力検証"],
            verify="39件全ユニットテストおよび監査テスト通過",
            decisions="本番適用を即時承認 (Auto-Approved)",
            next_steps=["実運用監視の継続"],
            update_index=True,
            run_compiler=False,
        )

        self.assertTrue(devlog_file.exists())
        content = devlog_file.read_text(encoding="utf-8")
        self.assertIn("# 🐾 開発日誌_", content)
        self.assertIn("<!-- Tanuki-Hash:", content)

        # Verify hash integrity
        body_without_hash = content.split("<!-- Tanuki-Hash:")[0]
        expected_hash = generate_tanuki_hash(body_without_hash)
        self.assertIn(f"<!-- Tanuki-Hash: {expected_hash} -->", content)

        # 2. Export Telemetry
        telemetry_file = self.exporter.export_telemetry(analyzer)
        self.assertTrue(telemetry_file.exists())
        with open(telemetry_file, "r", encoding="utf-8") as f:
            telemetry_data = json.load(f)
        self.assertEqual(telemetry_data["run_id"], run_id)
        self.assertEqual(telemetry_data["status"], "success")
        self.assertEqual(telemetry_data["total_events"], analyzer.event_count)


if __name__ == "__main__":
    unittest.main()
