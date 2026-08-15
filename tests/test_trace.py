"""
Unit tests for TraceAnalyzer, DAG analysis, and Merkle Artifact Lineage.
"""

from pathlib import Path
import shutil
import tempfile
import unittest

from tanuki_chronicle.cas import CASStore
from tanuki_chronicle.logger import ChronicleLogger
from tanuki_chronicle.models import EventStatus, EventType
from tanuki_chronicle.storage import JsonlStorageBackend
from tanuki_chronicle.trace import TraceAnalyzer


class TestTraceAnalyzer(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_trace_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.cas_dir = Path(self.temp_dir) / "cas"
        self.storage = JsonlStorageBackend(base_dir=self.runs_dir)
        self.cas = CASStore(base_dir=self.cas_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_complex_dag_and_artifact_lineage(self):
        """
        Simulate a multi-stage, multi-agent pipeline with parallel branches
        and artifact dependencies:
        
        Requirements (A1) 
             │
             ├──► Research Agent (E_res) ────► Findings (A2)
             │                                   │
             └──► Spec Agent (E_spec) ────────► Design Spec (A3)
                                                 │
                                                 ├──► Implementation Agent (E_code) ──► Final Code (A4)
                                                 │                                        │
                                                 └────────────────────────────────────────┴──► Review Agent (E_rev) ──► Report (A5)
        """
        run_id = "run-complex-pipeline"
        logger = ChronicleLogger(run_id=run_id, storage=self.storage, cas=self.cas)

        # Stage 1: Requirements
        logger.set_stage(1)
        logger.set_agent("agent-tanuki", "天知たぬき")
        a1, e_req = logger.record_artifact(
            name="requirements.md",
            content="# User Requirements\nBuild world tree system.",
        )

        # Parallel Fan-out: Branch 1 - Research
        logger.set_agent("agent-homura", "和賀江ほむら")
        a2, e_res = logger.record_artifact(
            name="research.md",
            content="# Research Findings\nMerkle DAG and CAS is best.",
            input_artifact_ids=[a1.artifact_id],
        )

        # Parallel Fan-out: Branch 2 - Specification
        logger.set_agent("agent-rin", "七里ヶ浜りん")
        a3, e_spec = logger.record_artifact(
            name="architecture_spec.md",
            content="# Architecture Spec\nModels and Schemas.",
            input_artifact_ids=[a1.artifact_id],
        )

        # Stage 2: Implementation (Fan-in consuming A2 and A3)
        logger.set_stage(2)
        logger.set_agent("agent-mizore", "稲村ヶ崎みぞれ")
        a4, e_code = logger.record_artifact(
            name="chronicle_core.py",
            content="# Python implementation\nclass ChronicleLogger...",
            input_artifact_ids=[a2.artifact_id, a3.artifact_id],
        )

        # Stage 3: Review & Evaluation (consuming A3 and A4)
        logger.set_stage(3)
        logger.set_agent("agent-rin", "七里ヶ浜りん")
        a5, e_rev = logger.record_artifact(
            name="review_report.md",
            content="# Review\nAuto-Approved. Clean Merkle DAG.",
            input_artifact_ids=[a3.artifact_id, a4.artifact_id],
        )

        analyzer = TraceAnalyzer.from_storage(self.storage, run_id)
        self.assertEqual(analyzer.event_count, 5)

        # Lineage Backtracking for Final Report (A5)
        # Should recursively discover: A5 <- [A3, A4] <- [A1, A2]
        lineage_events = analyzer.get_lineage_for_artifact(a5.artifact_id)
        lineage_event_types = [ev.event_type for ev in lineage_events]
        self.assertEqual(len(lineage_events), 5) # All 5 events contributed directly or transitively

        # Lineage Backtracking for Research Findings (A2)
        # Should only discover: A2 <- A1
        a2_lineage = analyzer.get_lineage_for_artifact(a2.artifact_id)
        self.assertEqual(len(a2_lineage), 2)
        a2_art_ids = [ev.output_artifact_ids[0] for ev in a2_lineage]
        self.assertIn(a1.artifact_id, a2_art_ids)
        self.assertIn(a2.artifact_id, a2_art_ids)

        # Verify Stage Summaries
        summaries = analyzer.get_stage_summaries()
        self.assertEqual(len(summaries), 3) # Stage 1, 2, 3

        # Verify Mermaid output
        mermaid = analyzer.to_mermaid_dag()
        self.assertTrue(mermaid.startswith("```mermaid\ngraph TD"))
        self.assertTrue(mermaid.endswith("```"))

        # Verify Markdown summary
        summary_md = analyzer.to_summary_markdown()
        self.assertIn("Chronicle Execution Trace Report", summary_md)
        self.assertIn("Total Events:", summary_md)
        self.assertIn("Stage 1", summary_md)
        self.assertIn("Stage 2", summary_md)
        self.assertIn("Stage 3", summary_md)


if __name__ == "__main__":
    unittest.main()
