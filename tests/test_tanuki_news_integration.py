"""
End-to-end integration test of tanuki-news pipeline with TANUKI Chronicle logger.
"""

from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import json

from tanuki_chronicle import (
    DualStorageBackend,
    CASStore,
    TraceAnalyzer,
    EventType,
    EventStatus,
    get_current_logger,
)


class TestTanukiNewsChronicleIntegration(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_news_chronicle_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.sqlite_path = Path(self.temp_dir) / "chronicle.db"
        self.cas_dir = Path(self.temp_dir) / "cas"

        self.storage = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.sqlite_path,
        )
        self.cas = CASStore(base_dir=self.cas_dir)

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_update_news_workflow_logging(self):
        """Test tanuki-news update_news pipeline logging with Chronicle."""
        import sys
        sys.path.insert(0, "/home/tanuki/PyProjects/tanuki-news")
        import update_news

        sample_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
            <channel>
                <title>Tech Feed</title>
                <item>
                    <title>Anthropic releases Claude 3.7 Sonnet with Hybrid Reasoning</title>
                    <link>https://example.com/claude-37</link>
                    <pubDate>Sat, 15 Aug 2026 10:00:00 GMT</pubDate>
                </item>
            </channel>
        </rss>
        """

        mock_resp = MagicMock()
        mock_resp.read.return_value = sample_xml
        mock_resp.__enter__.return_value = mock_resp

        with patch("urllib.request.urlopen", return_value=mock_resp), \
             patch("update_news.llm_chat", return_value="ご主人様！Claude 3.7のニュースですわ！"):
            # Run within Chronicle context
            with update_news.chronicle_run(
                title="tanuki-news: 日次ニュース更新 (Test)",
                run_id="run-news-test-01",
                stage_id=1,
                agent_id="tanuki-news-test-agent",
                agent_name="天知たぬき",
                storage=self.storage,
                cas=self.cas,
            ) as logger:
                # 1. Fetch news
                feed_info = {"url": "https://example.com/rss", "category": "AI", "source": "SampleTech"}
                items = update_news.fetch_news_from_rss(feed_info)
                self.assertEqual(len(items), 1)

                # 2. Record Decision
                update_news.record_decision(
                    summary="新規ニュース抽出および重複排除",
                    rationale="1件の新規AI記事を検出",
                    selected=items[0]["title"],
                )

                # 3. Generate Comment
                comment = update_news.generate_persona_comment(items[0]["title"], items[0]["category"])
                self.assertTrue(len(comment) > 0)
                items[0]["comment"] = comment

                # 4. Record Artifact
                art_node, art_ev = update_news.record_artifact(
                    name="news.json",
                    content=json.dumps(items, ensure_ascii=False, indent=2),
                    mime_type="application/json",
                    ext="json",
                )
                self.assertIsNotNone(art_node)

        # Verify logs in both SQLite and JSONL
        events_sqlite = self.storage.sqlite.get_events(run_id="run-news-test-01")
        events_jsonl = self.storage.jsonl.get_events(run_id="run-news-test-01")

        self.assertEqual(len(events_sqlite), len(events_jsonl))
        # Expected sequence:
        # TASK_INIT -> TOOL(fetch_rss start) -> TOOL(fetch_rss comp) -> REVIEW(decision) -> TOOL(comment start) -> TOOL(comment comp) -> ARTIFACT_CREATED -> TASK_COMPLETED
        self.assertEqual(len(events_sqlite), 8)

        event_types = [e.event_type for e in events_sqlite]
        self.assertEqual(
            event_types,
            [
                EventType.TASK_INIT,
                EventType.TOOL_CALL_STARTED,
                EventType.TOOL_CALL_COMPLETED,
                EventType.REVIEW_EVALUATED,
                EventType.TOOL_CALL_STARTED,
                EventType.TOOL_CALL_COMPLETED,
                EventType.ARTIFACT_CREATED,
                EventType.TASK_COMPLETED,
            ],
        )

        # Verify CAS storage of artifact
        self.assertTrue(self.cas.exists(art_node.content_hash))
        saved_text = self.cas.retrieve_text(art_node.content_hash)
        self.assertIn("Anthropic releases Claude 3.7", saved_text)

        # Trace and DAG analysis
        analyzer = TraceAnalyzer.from_storage(self.storage, "run-news-test-01")
        self.assertEqual(analyzer.event_count, 8)
        mermaid = analyzer.to_mermaid_dag()
        self.assertIn("graph TD", mermaid)

    def test_generate_diary_workflow_logging(self):
        """Test tanuki-news generate_diary pipeline logging with Chronicle."""
        import sys
        sys.path.insert(0, "/home/tanuki/PyProjects/tanuki-news")
        import generate_diary

        mock_article_json = {
            "title": "📢 注目ニュース：Claude 3.7のハイブリッド推論が登場ですわ！",
            "published_at": "2026-08-15T10:00:00Z",
            "category": "たぬきちゃんのニュース日記",
            "score": 5,
            "description": "ハイブリッド推論モデルについての解説と日記",
            "source_type": "local",
            "comment": "ご主人様！推論モデルの進化が止まりませんわ！",
            "content": "## **🔍 ピックアップニュースの分析と解説**\n内容...",
        }

        with patch("generate_diary.llm_chat", return_value=json.dumps(mock_article_json)):
            with generate_diary.chronicle_run(
                title="tanuki-news: ニュース日記・連載記事自動生成 (Test)",
                run_id="run-diary-test-01",
                stage_id=1,
                agent_id="tanuki-news-writer",
                agent_name="天知たぬき",
                storage=self.storage,
                cas=self.cas,
            ) as logger:
                candidate = {
                    "title": "Anthropic releases Claude 3.7 Sonnet",
                    "url": "https://example.com/claude37",
                    "source": "Anthropic",
                    "category": "AI",
                }

                # Decision
                generate_diary.record_decision(
                    summary="記事対象ニュースの選定",
                    rationale="最重要AIニュースとして選定",
                    selected=candidate["title"],
                )

                # Tool Call: Generate diary content
                article_data, _ = generate_diary.generate_diary_content(candidate, "gemini-2.5-flash")
                self.assertEqual(article_data["score"], 5)

                # Record Artifact
                art_node, art_ev = generate_diary.record_artifact(
                    name="claude37_article.json",
                    content=json.dumps(article_data, ensure_ascii=False, indent=2),
                    mime_type="application/json",
                    ext="json",
                )

                # Stage transition & agent invocation
                generate_diary.stage_transition(new_stage_id=2, reason="記事生成完了、HTMLビルド工程へ遷移")
                generate_diary.agent_invoked(
                    target_agent_id="build_articles",
                    target_agent_name="StaticSiteBuilder",
                    prompt_or_task="build_articles()",
                )

        # Validate dual storage and event counts
        events = self.storage.sqlite.get_events(run_id="run-diary-test-01")
        # TASK_INIT + REVIEW(decision) + TOOL_START + TOOL_COMP + ARTIFACT + STAGE_TRANSITION + AGENT_INVOKED + TASK_COMPLETED = 8
        self.assertEqual(len(events), 8)

        event_types = [e.event_type for e in events]
        self.assertEqual(
            event_types,
            [
                EventType.TASK_INIT,
                EventType.REVIEW_EVALUATED,
                EventType.TOOL_CALL_STARTED,
                EventType.TOOL_CALL_COMPLETED,
                EventType.ARTIFACT_CREATED,
                EventType.STAGE_TRANSITION,
                EventType.AGENT_INVOKED,
                EventType.TASK_COMPLETED,
            ],
        )

        # Check lineage for artifact
        analyzer = TraceAnalyzer.from_storage(self.storage, "run-diary-test-01")
        lineage = analyzer.get_lineage_for_artifact(art_node.artifact_id)
        self.assertEqual(len(lineage), 1)
        self.assertEqual(lineage[0].output_artifact_ids, [art_node.artifact_id])


if __name__ == "__main__":
    unittest.main()
