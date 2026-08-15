"""
Unit tests for TANUKI Chronicle Documents Vault synchronizer.
"""

from __future__ import annotations
import datetime
import json
from pathlib import Path
import tempfile
import unittest

from tanuki_chronicle.logger import ChronicleLogger
from tanuki_chronicle.models import EventStatus, EventType
from tanuki_chronicle.storage import JsonlStorageBackend
from tanuki_chronicle.trace import TraceAnalyzer
from tanuki_chronicle.vault import VaultExporter, generate_tanuki_hash


class TestVaultExporter(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        
        self.runs_dir = self.root / "runs"
        self.vault_dir = self.root / "Documents"
        self.devlog_dir = self.vault_dir / "Archive" / "Devlog"
        self.telemetry_dir = self.vault_dir / "Archive" / "Telemetry"
        
        self.devlog_dir.mkdir(parents=True, exist_ok=True)
        self.telemetry_dir.mkdir(parents=True, exist_ok=True)

        # Create mock Devlog_Index.md
        self.index_file = self.devlog_dir / "Devlog_Index.md"
        self.index_file.write_text(
            "# 🐾 開発日誌インデックス\n\n## 🚀 最近の記録\n\n### 📂 08月\n",
            encoding="utf-8"
        )

        self.storage = JsonlStorageBackend(base_dir=str(self.runs_dir))
        self.run_id = "test-vault-run-001"
        self.logger = ChronicleLogger(
            run_id=self.run_id,
            stage_id=1,
            agent_id="agent-shiori",
            agent_name="真名瀬しおり",
            storage=self.storage,
        )

    def tearDown(self):
        self.storage.close()
        self.temp_dir.cleanup()

    def _create_sample_trace(self) -> TraceAnalyzer:
        self.logger.task_init(title="書庫同期テストタスク")
        with self.logger.trace_tool("test_compiler", arguments={"target": "spec.md"}) as ctx:
            ctx.set_result(summary="コンパイル成功")
        
        self.logger.record_artifact(
            name="test_output.md",
            content="# Test Output\nContent",
            mime_type="text/markdown",
        )
        self.logger.stage_transition(new_stage_id=2, reason="次ステージへ移行")
        self.logger.task_completed(summary="全検証完了")
        
        return TraceAnalyzer.from_storage(self.storage, self.run_id)

    def test_tanuki_hash_generation(self):
        content = "# 🐾 開発日誌_20260815_テスト\n\n## 🌟 概要\nテスト概要\n"
        h1 = generate_tanuki_hash(content)
        h2 = generate_tanuki_hash(content + "  \n")  # stripped
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)

    def test_format_devlog_content(self):
        analyzer = self._create_sample_trace()
        exporter = VaultExporter(
            vault_dir=self.vault_dir,
            devlog_dir=self.devlog_dir,
            telemetry_dir=self.telemetry_dir,
        )

        fixed_date = datetime.date(2026, 8, 15)
        content, h = exporter.format_devlog_content(
            trace_or_analyzer=analyzer,
            title="書庫同期検証",
            summary="Chronicle ログの同期検証を実施。",
            changes=["VaultExporter 実装", "Format v2 Devlog 出力対応"],
            verify="ユニットテスト全件通過",
            decisions="書庫への同期は疎結合アダプタとして提供",
            next_steps=["実運用検証", "ドキュメント整備"],
            record_date=fixed_date,
        )

        self.assertIn("# 🐾 開発日誌_20260815_書庫同期検証", content)
        self.assertIn("Chronicle Run ID: `test-vault-run-001`", content)
        self.assertIn("## 📅 メタ", content)
        self.assertIn("## 🌟 概要", content)
        self.assertIn("## 🛠 変更", content)
        self.assertIn("- VaultExporter 実装", content)
        self.assertIn("## ✅ 検証", content)
        self.assertIn("ユニットテスト全件通過", content)
        self.assertIn("## ⚠️ 決定・制約", content)
        self.assertIn("## 🚀 次回", content)
        self.assertIn(f"<!-- Tanuki-Hash: {h} -->", content)

    def test_export_devlog_and_update_index(self):
        analyzer = self._create_sample_trace()
        exporter = VaultExporter(
            vault_dir=self.vault_dir,
            devlog_dir=self.devlog_dir,
            telemetry_dir=self.telemetry_dir,
        )

        fixed_date = datetime.date(2026, 8, 15)
        devlog_path = exporter.export_devlog(
            trace_or_analyzer=analyzer,
            title="書庫同期検証",
            summary="自動エクスポートテスト",
            record_date=fixed_date,
            update_index=True,
            run_compiler=False,
        )

        self.assertTrue(devlog_path.exists())
        self.assertEqual(devlog_path.name, "開発日誌_20260815_書庫同期検証.md")
        self.assertIn("2026/08", str(devlog_path))

        # Verify Devlog_Index.md
        index_content = self.index_file.read_text(encoding="utf-8")
        expected_link = "[[2026/08/開発日誌_20260815_書庫同期検証.md|開発日誌_20260815_書庫同期検証]]"
        self.assertIn(expected_link, index_content)

    def test_export_telemetry_json(self):
        analyzer = self._create_sample_trace()
        exporter = VaultExporter(
            vault_dir=self.vault_dir,
            devlog_dir=self.devlog_dir,
            telemetry_dir=self.telemetry_dir,
        )

        telemetry_path = exporter.export_telemetry(analyzer)
        self.assertTrue(telemetry_path.exists())
        self.assertTrue(telemetry_path.name.startswith("telemetry_"))
        self.assertTrue(telemetry_path.name.endswith(".json"))

        with open(telemetry_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertEqual(data["run_id"], self.run_id)
        self.assertEqual(data["total_events"], analyzer.event_count)
        self.assertEqual(data["status"], "success")
        self.assertIn("test_compiler", data["tool_call_counts"])
        self.assertEqual(data["tool_call_counts"]["test_compiler"], 1)
        self.assertIn("stage_summaries", data)
        self.assertEqual(len(data["stage_summaries"]), 2)


if __name__ == "__main__":
    unittest.main()
