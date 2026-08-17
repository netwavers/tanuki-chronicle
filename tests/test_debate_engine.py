"""
Comprehensive Unit & Integration Test Suite for Multi-Agent Hypothesis Debate World Tree Engine.
Tests:
- Creation of debate sessions and personas
- Hypothesis forking, argument, counter-argument, synthesis, and consensus resolution
- Monotonic Logical Clock (Epoch) enforcement & DAG cycle prevention
- Merkle DAG cumulative hash computation
- Autonomous step simulation
- Semantic causal diff & LCA calculation
- Zero-I/O Virtual Deterministic Replay from CAS
"""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tanuki_chronicle import (
    CASStore,
    ConsensusState,
    CyclicDebateCausalityException,
    DebateDiffReport,
    DebateEdgeRelation,
    DebateEngine,
    DebateNode,
    DebateNodeNotFoundException,
    DebateNodeStatus,
    DebateNodeType,
    DebatePersona,
    DebateTreeNotFoundException,
    DebateWorldTree,
    DualStorageBackend,
    NodeMetrics,
)


class TestDebateEngine(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_debate_engine_")
        self.runs_dir = Path(self.temp_dir) / "runs"
        self.sqlite_path = Path(self.temp_dir) / "chronicle.db"
        self.cas_dir = Path(self.temp_dir) / "cas"

        self.storage = DualStorageBackend(
            jsonl_dir=self.runs_dir,
            sqlite_path=self.sqlite_path,
        )
        self.cas = CASStore(base_dir=self.cas_dir)
        self.engine = DebateEngine(storage=self.storage, cas=self.cas)

    def tearDown(self):
        self.storage.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_create_debate_tree_and_defaults(self):
        tree = self.engine.create_debate_tree(
            topic="FlatAST走査とEBNFパーサの最適結合比率",
            root_context_event_id="ev_lca_test_001",
            max_rounds=4,
        )
        self.assertIsNotNone(tree)
        self.assertTrue(tree.tree_id.startswith("tree_deb_"))
        self.assertEqual(tree.topic, "FlatAST走査とEBNFパーサの最適結合比率")
        self.assertEqual(tree.max_rounds, 4)
        self.assertEqual(len(tree.participants), 4)  # Homura, Tanuki, Rin, Mizore
        self.assertFalse(tree.consensus_state.is_resolved)

        # Retrieve
        loaded = self.engine.get_debate_tree(tree.tree_id)
        self.assertEqual(loaded.tree_id, tree.tree_id)
        self.assertEqual(len(self.engine.list_debate_trees()), 1)

    def test_hypothesis_fork_and_merkle_calculation(self):
        tree = self.engine.create_debate_tree(
            topic="AST走査速度の最適化",
            root_context_event_id="ev_lca_001",
        )

        # Root Hypothesis
        hypo1 = self.engine.fork_debate_hypothesis(
            tree_id=tree.tree_id,
            source_node_id=None,
            author_persona_id="persona_tanuki",
            claim_summary="動的EBNFパーサを毎時実行する",
            detailed_argument="柔軟性と動的スキーマ適応性を最大化するための完全動的パース方式。",
        )
        self.assertEqual(hypo1.epoch, 0)
        self.assertEqual(hypo1.node_type, DebateNodeType.HYPOTHESIS)
        self.assertTrue(hypo1.merkle_hash.startswith("sha256:"))
        self.assertTrue(self.cas.exists(hypo1.cas_payload_hash))

        # Child Fork Hypothesis
        hypo2 = self.engine.fork_debate_hypothesis(
            tree_id=tree.tree_id,
            source_node_id=hypo1.node_id,
            author_persona_id="persona_homura",
            claim_summary="ゼロコピーFlatAST直接走査方式への分岐",
            detailed_argument="10,000ノードでO(N)走査を達成するゼロコピー構造共有方式。",
            reason="計算量ボトルネックの解消",
        )
        self.assertEqual(hypo2.epoch, 1)
        self.assertIn(hypo1.node_id, hypo2.parent_node_ids)
        self.assertNotEqual(hypo1.merkle_hash, hypo2.merkle_hash)

        # Verify edge
        self.assertEqual(len(tree.edges), 1)
        self.assertEqual(tree.edges[0].relation, DebateEdgeRelation.PROPOSES)

    def test_full_debate_cycle_to_consensus(self):
        tree = self.engine.create_debate_tree(
            topic="分散CASとMerkle DAGにおける並列性アーキテクチャ",
            root_context_event_id="ev_lca_002",
        )

        # 1. Thesis (Hypothesis)
        h = self.engine.fork_debate_hypothesis(
            tree_id=tree.tree_id,
            source_node_id=None,
            author_persona_id="persona_tanuki",
            claim_summary="全ノード同期CAS書き込み",
            detailed_argument="即時整合性を重視した完全同期書き込みモデル。",
        )

        # 2. Argument (Supporting)
        a = self.engine.add_argument(
            tree_id=tree.tree_id,
            author_persona_id="persona_tanuki",
            parent_node_ids=[h.node_id],
            claim_summary="整合性エラーの完全排除",
            detailed_argument="同期書き込みにより競合状態を原理的にゼロ化。",
        )
        self.assertEqual(a.epoch, 1)

        # 3. Antithesis (CounterArgument)
        c = self.engine.add_counter_argument(
            tree_id=tree.tree_id,
            author_persona_id="persona_homura",
            parent_node_ids=[h.node_id, a.node_id],
            claim_summary="レイテンシ爆発と並列性阻害の反証",
            detailed_argument="10kイベントでI/Oレイテンシが300msを超過し並行スループットが激減。",
        )
        self.assertEqual(c.epoch, 2)
        self.assertEqual(c.node_type, DebateNodeType.COUNTER_ARGUMENT)

        # 4. Aufheben (Synthesis)
        s = self.engine.add_synthesis(
            tree_id=tree.tree_id,
            author_persona_id="persona_mizore",
            parent_node_ids=[a.node_id, c.node_id],
            claim_summary="2フェーズ・シャドウスワップ＋CAS非同期バッチングの統合",
            detailed_argument="メモリ内一時ステージングとアトミックリネームによる低遅延・高整合性ハイブリッド。",
        )
        self.assertEqual(s.epoch, 3)
        self.assertEqual(s.node_type, DebateNodeType.SYNTHESIS)

        # 5. Consensus
        con_node, con_state = self.engine.resolve_consensus(
            tree_id=tree.tree_id,
            winning_node_id=s.node_id,
            author_persona_id="persona_rin",
            resolution_summary="全会一致採択: 2PCシャドウスワップ＋非同期CASバッチングを採用。",
            agreement_score=1.0,
        )
        self.assertEqual(con_node.epoch, 4)
        self.assertEqual(con_node.node_type, DebateNodeType.CONSENSUS)
        self.assertTrue(con_state.is_resolved)
        self.assertEqual(con_state.winning_node_id, con_node.node_id)
        self.assertEqual(con_state.agreement_score, 1.0)
        self.assertEqual(s.status, DebateNodeStatus.ACCEPTED)

    def test_falsification_and_rejection(self):
        tree = self.engine.create_debate_tree(topic="メモリ無制限キャッシュ方式の妥当性", root_context_event_id="ev_01")
        h = self.engine.fork_debate_hypothesis(
            tree_id=tree.tree_id,
            source_node_id=None,
            author_persona_id="persona_tanuki",
            claim_summary="無制限インメモリキャッシュ",
            detailed_argument="すべてのイベントをプロセス内RAMに保持する。",
        )

        rej_node, _ = self.engine.falsify_and_reject(
            tree_id=tree.tree_id,
            rejected_node_id=h.node_id,
            author_persona_id="persona_rin",
            rejection_reason="OOMクラッシュの危険性により棄却。",
        )
        self.assertEqual(rej_node.node_type, DebateNodeType.REJECTION)
        self.assertEqual(h.status, DebateNodeStatus.FALSIFIED)
        self.assertEqual(rej_node.epoch, 1)

    def test_monotonic_epoch_and_cycle_prevention(self):
        tree = self.engine.create_debate_tree(topic="因果循環テスト", root_context_event_id="ev_01")
        h = self.engine.fork_debate_hypothesis(
            tree_id=tree.tree_id,
            source_node_id=None,
            author_persona_id="persona_tanuki",
            claim_summary="Base Hypothesis",
            detailed_argument="Base",
        )
        a = self.engine.add_argument(
            tree_id=tree.tree_id,
            author_persona_id="persona_homura",
            parent_node_ids=[h.node_id],
            claim_summary="Arg 1",
            detailed_argument="Arg 1",
        )

        # Attempt to manually insert a node with epoch <= parent.epoch
        with self.assertRaises(CyclicDebateCausalityException):
            node_invalid = DebateNode(
                node_id="node_invalid",
                tree_id=tree.tree_id,
                node_type=DebateNodeType.ARGUMENT,
                author_persona_id="persona_rin",
                epoch=1,  # Should be > 1
                parent_node_ids=[a.node_id],
                claim_summary="Invalid Epoch Node",
                cas_payload_hash="sha256:dummy",
                merkle_hash="sha256:dummy",
            )
            tree.nodes.append(node_invalid)
            self.engine._validate_node_insertion(tree, [a.node_id], 1, "node_invalid")

    def test_autonomous_debate_simulation(self):
        tree = self.engine.create_debate_tree(topic="マルチモーダルASTの推論プロトコル", root_context_event_id="ev_auto_01")

        # Step 0 -> Proposes Hypothesis
        n0 = self.engine.run_autonomous_step(tree.tree_id)
        self.assertEqual(n0.node_type, DebateNodeType.HYPOTHESIS)

        # Step 1 -> Proposes CounterArgument
        n1 = self.engine.run_autonomous_step(tree.tree_id)
        self.assertEqual(n1.node_type, DebateNodeType.COUNTER_ARGUMENT)

        # Step 2 -> Proposes Synthesis
        n2 = self.engine.run_autonomous_step(tree.tree_id)
        self.assertEqual(n2.node_type, DebateNodeType.SYNTHESIS)

        # Step 3 -> Resolves Consensus
        n3 = self.engine.run_autonomous_step(tree.tree_id)
        self.assertEqual(n3.node_type, DebateNodeType.CONSENSUS)
        self.assertTrue(tree.consensus_state.is_resolved)

    def test_semantic_causal_diff_and_lca(self):
        tree = self.engine.create_debate_tree(topic="比較テスト", root_context_event_id="ev_01")
        h1 = self.engine.fork_debate_hypothesis(
            tree_id=tree.tree_id,
            source_node_id=None,
            author_persona_id="persona_tanuki",
            claim_summary="案A: 高速性優先",
            detailed_argument="Arg A",
        )
        h2 = self.engine.fork_debate_hypothesis(
            tree_id=tree.tree_id,
            source_node_id=h1.node_id,
            author_persona_id="persona_homura",
            claim_summary="案B: 厳密性優先",
            detailed_argument="Arg B",
        )

        diff = self.engine.compute_debate_diff(tree.tree_id, h1.node_id, h2.node_id)
        self.assertEqual(diff.node_a_id, h1.node_id)
        self.assertEqual(diff.node_b_id, h2.node_id)
        self.assertGreater(diff.semantic_distance, 0.0)
        self.assertIn("対立点", diff.tension_summary)

    def test_zero_io_deterministic_replay(self):
        tree = self.engine.create_debate_tree(topic="Replay完全性テスト", root_context_event_id="ev_01")
        h = self.engine.fork_debate_hypothesis(
            tree_id=tree.tree_id,
            source_node_id=None,
            author_persona_id="persona_tanuki",
            claim_summary="Hypothesis",
            detailed_argument="Payload 1",
        )
        c = self.engine.add_counter_argument(
            tree_id=tree.tree_id,
            author_persona_id="persona_homura",
            parent_node_ids=[h.node_id],
            claim_summary="Counter",
            detailed_argument="Payload 2",
        )

        replay_report = self.engine.replay_debate_tree(tree.tree_id)
        self.assertEqual(replay_report["status"], "success")
        self.assertEqual(replay_report["verified_nodes_count"], 2)
        self.assertEqual(replay_report["hash_mismatch_count"], 0)
        self.assertTrue(replay_report["zero_io_confirmed"])
        self.assertEqual(replay_report["root_merkle_hash"], c.merkle_hash)


if __name__ == "__main__":
    unittest.main()
