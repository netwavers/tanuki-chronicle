"""
PoC Validation Test: Multi-Stage, Multi-Agent Artifact Lineage and Tree Visualization.

Simulates an end-to-end multi-agent software engineering workflow across 4 stages
and 4 personas (天知たぬき, 和賀江ほむら, 七里ヶ浜りん, 稲村ヶ崎みぞれ) to verify deterministic
lineage extraction, tool call preservation, decision capture, and visual rendering.
"""

from pathlib import Path
import shutil
import tempfile
import unittest

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.logger import ChronicleLogger
from tanuki_chronicle.models import EventStatus, EventType
from tanuki_chronicle.storage import JsonlStorageBackend, SqliteStorageBackend, DualStorageBackend
from tanuki_chronicle.trace import TraceAnalyzer
from tanuki_chronicle.tree import ChronicleTree


class TestPoCArtifactLineage(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_poc_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.db_path = Path(self.temp_dir) / "chronicle.db"
        self.storage = DualStorageBackend(jsonl_dir=self.runs_dir, sqlite_path=self.db_path)
        self.cas = CASStore(base_dir=self.cas_dir)

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_full_poc_lifecycle_and_lineage_tracking(self):
        run_id = "run-poc-world-tree-lineage"
        logger = ChronicleLogger(run_id=run_id, storage=self.storage, cas=self.cas)

        # -------------------------------------------------------------
        # Stage 1: Planning & Requirements Definition (天知たぬき)
        # -------------------------------------------------------------
        logger.set_stage(1)
        logger.set_agent("agent-tanuki", "天知たぬき")
        logger.task_init(
            title="TANUKI Chronicle 成果物系譜PoC開発",
            description="イベントログから成果物の生成因果・ツール呼出・判断系譜を完全復元する",
        )

        a1_req, e_req = logger.record_artifact(
            name="01_requirements.md",
            content="# 要求仕様書\n成果物系譜（Artifact Lineage）の自動抽出およびツリー可視化PoCを実装する。",
            mime_type="text/markdown",
        )

        # -------------------------------------------------------------
        # Stage 2: Parallel Investigation & Specification
        # Branch A: Research (和賀江ほむら)
        # -------------------------------------------------------------
        logger.set_stage(2)
        logger.stage_transition(2, reason="要件確定につき先行調査・仕様設計へ移行")
        logger.set_agent("agent-homura", "和賀江ほむら")
        
        with logger.trace_tool("search_papers", arguments={"query": "Merkle DAG data lineage provenance"}) as ctx:
            ctx.set_result(summary="Retrieved 8 papers on deterministic content-addressable DAGs")

        with logger.trace_tool("benchmark_hash", arguments={"algorithm": "SHA-256", "block_size": 65536}) as ctx:
            ctx.set_result(summary="SHA-256 sustained >450MB/s throughput")

        a2_res, e_res = logger.record_artifact(
            name="02_research_findings.md",
            content="# 調査結果\nSHA-256 CASとMerkle DFSによる逆引きツリー構築が極めて高効率。",
            input_artifact_ids=[a1_req.artifact_id],
        )

        # Branch B: Architecture Spec (七里ヶ浜りん)
        logger.set_agent("agent-rin", "七里ヶ浜りん")
        with logger.trace_tool("schema_validator", arguments={"schema": "event_schema.json"}) as ctx:
            ctx.set_result(summary="Schema validation passed (Draft 2020-12)")

        a3_spec, e_spec = logger.record_artifact(
            name="03_system_architecture.md",
            content="# アーキテクチャ設計書\n3層モデル（Event Log, Execution Trace, Artifact Lineage）の定義。",
            input_artifact_ids=[a1_req.artifact_id],
        )

        # -------------------------------------------------------------
        # Stage 3: Multi-Agent Implementation (Fan-in) (稲村ヶ崎みぞれ)
        # -------------------------------------------------------------
        logger.set_stage(3)
        logger.stage_transition(3, reason="調査・設計完了につきコア実装へ合流")
        logger.set_agent("agent-mizore", "稲村ヶ崎みぞれ")

        with logger.trace_tool("code_generator", arguments={"module": "tanuki_chronicle.tree"}) as ctx:
            ctx.set_result(summary="Generated ChronicleTree and ArtifactLineageNode with 4 render formats")

        with logger.trace_tool("code_linter", arguments={"target": "tanuki_chronicle/"}) as ctx:
            ctx.set_result(summary="0 errors, 0 warnings (Strict Mode passed)")

        a4_code, e_code = logger.record_artifact(
            name="04_chronicle_tree.py",
            content="#!/usr/bin/env python3\nclass ChronicleTree:\n    def dump(self): pass\n",
            mime_type="text/x-python",
            input_artifact_ids=[a2_res.artifact_id, a3_spec.artifact_id],
        )

        with logger.trace_tool("test_runner", arguments={"suite": "tests/test_tree.py"}) as ctx:
            ctx.set_result(summary="Ran 25 unit tests: 25 Passed, 0 Failed (100% Success)")

        a5_test, e_test = logger.record_artifact(
            name="05_test_report.md",
            content="# テストレポート\n全単体テスト・ベンチマーク検証完了。エラー率 0.00%。",
            input_artifact_ids=[a4_code.artifact_id],
        )

        # -------------------------------------------------------------
        # Stage 4: Cross-Review & Delivery Verification (七里ヶ浜りん)
        # -------------------------------------------------------------
        logger.set_stage(4)
        logger.stage_transition(4, reason="実装・テスト完了につき最終レビュー開始")
        logger.set_agent("agent-rin", "七里ヶ浜りん")

        logger.record_review(
            target_stage_or_artifact=a4_code.artifact_id,
            approved=True,
            evaluation_notes="Auto-Approved. 全チェック項目クリア、Merkle DAGと系譜ツリーの整合性を確認。",
        )

        a6_bundle, e_bundle = logger.record_artifact(
            name="06_final_deliverable.tar.gz",
            content="MOCK_TAR_GZ_BINARY_PAYLOAD_FOR_DELIVERABLE_1234567890",
            mime_type="application/gzip",
            input_artifact_ids=[a3_spec.artifact_id, a4_code.artifact_id, a5_test.artifact_id],
        )

        logger.task_completed(
            summary="TANUKI Chronicle 成果物系譜PoCの実装と検証が正常終了しました。",
            output_artifact_ids=[a6_bundle.artifact_id],
        )

        # -------------------------------------------------------------
        # Verifications
        # -------------------------------------------------------------
        analyzer = TraceAnalyzer.from_storage(self.storage, run_id)
        self.assertTrue(analyzer.event_count >= 10)

        # 1. Merkle Lineage Backtracking from Deliverable (A6)
        lineage_events = analyzer.get_lineage_for_artifact(a6_bundle.artifact_id)
        lineage_output_arts = [
            art_id for ev in lineage_events for art_id in ev.output_artifact_ids
        ]
        # Must contain all 6 artifacts in causal order
        self.assertIn(a1_req.artifact_id, lineage_output_arts)
        self.assertIn(a2_res.artifact_id, lineage_output_arts)
        self.assertIn(a3_spec.artifact_id, lineage_output_arts)
        self.assertIn(a4_code.artifact_id, lineage_output_arts)
        self.assertIn(a5_test.artifact_id, lineage_output_arts)
        self.assertIn(a6_bundle.artifact_id, lineage_output_arts)

        # 2. Hierarchical ChronicleTree verification
        tree = ChronicleTree.from_storage(self.storage, run_id)
        terminals = tree.get_terminal_artifact_ids()
        self.assertEqual(len(terminals), 1)
        self.assertEqual(terminals[0], a6_bundle.artifact_id)

        root_node = tree.build_lineage_tree(a6_bundle.artifact_id)
        self.assertEqual(root_node.name, "06_final_deliverable.tar.gz")
        self.assertEqual(root_node.stage_id, 4)
        self.assertEqual(root_node.agent_name, "七里ヶ浜りん")

        # 3. Formatted Visual Dumps
        text_dump = tree.dump(format="text")
        print("\n=== PoC Unicode Tree Dump ===")
        print(text_dump)

        self.assertIn("06_final_deliverable.tar.gz", text_dump)
        self.assertIn("04_chronicle_tree.py", text_dump)
        self.assertIn("02_research_findings.md", text_dump)
        self.assertIn("03_system_architecture.md", text_dump)
        self.assertIn("01_requirements.md", text_dump)
        self.assertIn("Tool: search_papers", text_dump)
        self.assertIn("Tool: code_generator", text_dump)
        self.assertIn("Tool: test_runner", text_dump)

        # Markdown Report Dump
        md_dump = tree.dump(format="markdown")
        self.assertIn("# Artifact Lineage Tree:", md_dump)
        self.assertIn("**📦 06_final_deliverable.tar.gz**", md_dump)
        self.assertIn("**📦 04_chronicle_tree.py**", md_dump)

        # Mermaid Graph Dump
        mermaid_dump = tree.dump(format="mermaid")
        self.assertIn("```mermaid", mermaid_dump)
        self.assertIn("06_final_deliverable", mermaid_dump)


if __name__ == "__main__":
    unittest.main()
