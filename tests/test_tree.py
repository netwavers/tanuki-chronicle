"""
Unit tests for ChronicleTree, Artifact Lineage Extraction, and Tree Visualizers.
"""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.logger import ChronicleLogger
from tanuki_chronicle.models import ArtifactLineageNode, EventStatus, EventType
from tanuki_chronicle.storage import JsonlStorageBackend
from tanuki_chronicle.trace import TraceAnalyzer
from tanuki_chronicle.tree import ChronicleTree


class TestChronicleTree(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_tree_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.storage = JsonlStorageBackend(base_dir=self.runs_dir)
        self.cas = CASStore(base_dir=self.cas_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_sample_pipeline(self) -> str:
        """
        Creates a realistic multi-stage, multi-agent pipeline:
        
        Stage 1 (Planning): 天知たぬき -> requirements.md (A1)
        Stage 1 (Research): 和賀江ほむら (with web_search tool) -> research.md (A2, inputs: [A1])
        Stage 1 (Architecture): 七里ヶ浜りん -> spec.md (A3, inputs: [A1])
        Stage 2 (Implementation): 稲村ヶ崎みぞれ (with code_gen tool) -> core.py (A4, inputs: [A2, A3])
        Stage 3 (Review): 七里ヶ浜りん (Review evaluation) -> review.md (A5, inputs: [A3, A4])
        """
        run_id = "run-tree-sample"
        logger = ChronicleLogger(run_id=run_id, storage=self.storage, cas=self.cas)

        # Stage 1: Planning
        logger.set_stage(1)
        logger.set_agent("agent-tanuki", "天知たぬき")
        logger.task_init(title="世界樹システム開発タスク")
        a1, e1 = logger.record_artifact(
            name="requirements.md",
            content="# 要件定義書\n世界樹データプレーンを設計する。",
        )

        # Stage 1: Research with tool call
        logger.set_agent("agent-homura", "和賀江ほむら")
        with logger.trace_tool("web_search", arguments={"query": "Merkle DAG and CAS"}) as ctx:
            ctx.set_result(summary="Found 5 relevant papers on Merkle DAG lineage")
        a2, e2 = logger.record_artifact(
            name="research.md",
            content="# 調査レポート\nSHA-256 CASによるMerkle Lineageが最適。",
            input_artifact_ids=[a1.artifact_id],
        )

        # Stage 1: Architecture Spec
        logger.set_agent("agent-rin", "七里ヶ浜りん")
        a3, e3 = logger.record_artifact(
            name="spec.md",
            content="# アーキテクチャ設計仕様書\n3層モデル構造。",
            input_artifact_ids=[a1.artifact_id],
        )

        # Stage 2: Implementation with tool call
        logger.set_stage(2)
        logger.set_agent("agent-mizore", "稲村ヶ崎みぞれ")
        logger.stage_transition(2, reason="設計完了につき実装へ移行")
        with logger.trace_tool("code_generator", arguments={"target": "chronicle_core.py"}) as ctx:
            ctx.set_result(summary="Generated 350 lines of Python code")
        a4, e4 = logger.record_artifact(
            name="chronicle_core.py",
            content="# Python Core Implementation\nclass ChronicleTree...",
            input_artifact_ids=[a2.artifact_id, a3.artifact_id],
            mime_type="text/x-python",
        )

        # Stage 3: Review & Evaluation
        logger.set_stage(3)
        logger.set_agent("agent-rin", "七里ヶ浜りん")
        logger.stage_transition(3, reason="実装完了につきレビュー開始")
        logger.record_review(
            target_stage_or_artifact=a4.artifact_id,
            approved=True,
            evaluation_notes="Auto-Approved. Clean Merkle DAG and lineage integrity verified.",
        )
        a5, e5 = logger.record_artifact(
            name="review_report.md",
            content="# レビューレポート\n全自動テスト合格・マージ承認。",
            input_artifact_ids=[a3.artifact_id, a4.artifact_id],
        )
        logger.task_completed(summary="タスク完了", output_artifact_ids=[a5.artifact_id])

        return run_id

    def test_lineage_tree_extraction(self):
        run_id = self._create_sample_pipeline()
        tree = ChronicleTree.from_storage(self.storage, run_id)

        all_artifacts = tree.get_all_output_artifact_ids()
        self.assertEqual(len(all_artifacts), 5)

        terminals = tree.get_terminal_artifact_ids()
        self.assertEqual(len(terminals), 1)
        root_art_id = terminals[0]

        lineage_node = tree.build_lineage_tree(root_art_id)
        self.assertIsInstance(lineage_node, ArtifactLineageNode)
        self.assertEqual(lineage_node.name, "review_report.md")
        self.assertEqual(lineage_node.stage_id, 3)
        self.assertEqual(lineage_node.agent_name, "七里ヶ浜りん")
        
        # Check parents of review_report (spec.md and chronicle_core.py)
        parent_names = [p.name for p in lineage_node.parents]
        self.assertIn("spec.md", parent_names)
        self.assertIn("chronicle_core.py", parent_names)

        # Check sub-parent of chronicle_core.py (research.md and spec.md)
        core_node = next(p for p in lineage_node.parents if p.name == "chronicle_core.py")
        core_parent_names = [p.name for p in core_node.parents]
        self.assertIn("research.md", core_parent_names)
        self.assertIn("spec.md", core_parent_names)

        # Check tool call capture
        self.assertTrue(len(core_node.tool_calls) > 0)
        self.assertEqual(core_node.tool_calls[0].tool_name, "code_generator")

    def test_render_text(self):
        run_id = self._create_sample_pipeline()
        tree = ChronicleTree.from_storage(self.storage, run_id)

        text_out = tree.render_text(unicode_box=True)
        self.assertIn("review_report.md", text_out)
        self.assertIn("chronicle_core.py", text_out)
        self.assertIn("research.md", text_out)
        self.assertIn("spec.md", text_out)
        self.assertIn("requirements.md", text_out)
        self.assertIn("Tool: code_generator", text_out)
        self.assertIn("Tool: web_search", text_out)
        self.assertIn("Stage 3 | 七里ヶ浜りん", text_out)
        self.assertIn("Stage 2 | 稲村ヶ崎みぞれ", text_out)

        # Test ASCII format
        ascii_out = tree.render_text(unicode_box=False)
        self.assertIn("+--", ascii_out)

    def test_render_markdown(self):
        run_id = self._create_sample_pipeline()
        tree = ChronicleTree.from_storage(self.storage, run_id)

        md_out = tree.render_markdown()
        self.assertIn("# Artifact Lineage Tree:", md_out)
        self.assertIn("## Lineage Hierarchy", md_out)
        self.assertIn("**📦 review_report.md**", md_out)
        self.assertIn("**📦 chronicle_core.py**", md_out)
        self.assertIn("Tool Call:** `code_generator`", md_out)

    def test_render_mermaid(self):
        run_id = self._create_sample_pipeline()
        tree = ChronicleTree.from_storage(self.storage, run_id)

        mermaid_out = tree.render_mermaid()
        self.assertTrue(mermaid_out.startswith("```mermaid\ngraph TD"))
        self.assertTrue(mermaid_out.endswith("```"))
        self.assertIn("review_report.md", mermaid_out)
        self.assertIn("chronicle_core.py", mermaid_out)

    def test_render_json(self):
        run_id = self._create_sample_pipeline()
        tree = ChronicleTree.from_storage(self.storage, run_id)

        json_out = tree.render_json()
        data = json.loads(json_out)
        self.assertEqual(data["name"], "review_report.md")
        self.assertIn("parents", data)
        self.assertTrue(len(data["parents"]) >= 2)

    def test_dump_dispatch_and_classmethod(self):
        run_id = self._create_sample_pipeline()
        tree = ChronicleTree.from_storage(self.storage, run_id)
        terminals = tree.get_terminal_artifact_ids()
        art_id = terminals[0]

        # Test instance dump dispatcher
        text = tree.dump(art_id, format="text")
        md = tree.dump(art_id, format="markdown")
        mermaid = tree.dump(art_id, format="mermaid")
        json_str = tree.dump(art_id, format="json")

        self.assertIn("review_report.md", text)
        self.assertIn("Artifact Lineage Tree", md)
        self.assertIn("```mermaid", mermaid)
        self.assertIn('"name": "review_report.md"', json_str)

        # Test classmethod ChronicleTree.dump_artifact
        dump_via_class = ChronicleTree.dump_artifact(
            artifact_id=art_id,
            storage=self.storage,
            run_id=run_id,
            format="text",
        )
        self.assertEqual(dump_via_class, text)

        # Test TraceAnalyzer integration
        analyzer = TraceAnalyzer.from_storage(self.storage, run_id)
        analyzer_tree_dump = analyzer.dump_lineage_tree(art_id)
        self.assertEqual(analyzer_tree_dump, text)


if __name__ == "__main__":
    unittest.main()
