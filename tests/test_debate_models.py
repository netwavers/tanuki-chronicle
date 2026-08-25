"""
Unit tests for TANUKI Chronicle Phase 3 Multi-Agent Debate World Tree Models.
"""

import unittest
from datetime import datetime, timezone
from tanuki_chronicle.schemas.debate_models import (
    DebateNodeType,
    DebateNodeStatus,
    DebateEdgeRelation,
    NodeMetrics,
    DebatePersona,
    DebateNode,
    DebateEdge,
    ConsensusState,
    DebateWorldTree,
)


class TestDebateModels(unittest.TestCase):

    def setUp(self):
        self.persona_homura = DebatePersona(
            persona_id="persona_homura",
            name="和賀江ほむら",
            role="世界樹コアアーキテクト",
            epistemic_stance="形式文法厳格主義・ゼロコピーDAG最適化",
            temperature=0.2,
        )
        self.persona_tanuki = DebatePersona(
            persona_id="persona_tanuki",
            name="天知たぬき",
            role="看板娘・要件定義",
            epistemic_stance="直感・ユーザー利便性優先",
            temperature=0.7,
        )
        self.persona_rin = DebatePersona(
            persona_id="persona_rin",
            name="七里ヶ浜りん",
            role="最高品質保証",
            epistemic_stance="CAS不変性・決定論的Replay厳格監査",
            temperature=0.1,
        )

    def test_debate_node_creation_and_merkle_hash(self):
        node1 = DebateNode(
            node_id="node_hypo_01",
            tree_id="tree_001",
            node_type=DebateNodeType.HYPOTHESIS,
            author_persona_id="persona_tanuki",
            epoch=0,
            parent_node_ids=[],
            claim_summary="EBNF毎時パース方式を提案する",
            cas_payload_hash="sha256:1111111111111111111111111111111111111111111111111111111111111111",
            merkle_hash="sha256:2222222222222222222222222222222222222222222222222222222222222222",
            status=DebateNodeStatus.PROPOSED,
            metrics=NodeMetrics(logical_soundness=0.8, empirical_evidence_score=0.7, novelty_score=0.9),
        )
        computed_hash = node1.compute_merkle_hash([])
        self.assertTrue(computed_hash.startswith("sha256:"))
        self.assertEqual(len(computed_hash), 71)

        # Counter argument node with parent
        node2 = DebateNode(
            node_id="node_counter_01",
            tree_id="tree_001",
            node_type=DebateNodeType.COUNTER_ARGUMENT,
            author_persona_id="persona_homura",
            epoch=1,
            parent_node_ids=["node_hypo_01"],
            claim_summary="10k件で毎時パースはレイテンシ悪化。FlatAST走査に劣る",
            cas_payload_hash="sha256:3333333333333333333333333333333333333333333333333333333333333333",
            merkle_hash="sha256:4444444444444444444444444444444444444444444444444444444444444444",
            status=DebateNodeStatus.UNDER_DEBATE,
        )
        computed_hash_2 = node2.compute_merkle_hash([computed_hash])
        self.assertTrue(computed_hash_2.startswith("sha256:"))
        self.assertNotEqual(computed_hash, computed_hash_2)

    def test_debate_tree_acyclic_and_epoch_validation(self):
        node1 = DebateNode(
            node_id="node_hypo_01",
            tree_id="tree_001",
            node_type=DebateNodeType.HYPOTHESIS,
            author_persona_id="persona_tanuki",
            epoch=0,
            parent_node_ids=[],
            claim_summary="仮説A",
            cas_payload_hash="sha256:1111111111111111111111111111111111111111111111111111111111111111",
            merkle_hash="sha256:1111111111111111111111111111111111111111111111111111111111111111",
            status=DebateNodeStatus.PROPOSED,
        )
        node2 = DebateNode(
            node_id="node_counter_01",
            tree_id="tree_001",
            node_type=DebateNodeType.COUNTER_ARGUMENT,
            author_persona_id="persona_homura",
            epoch=1,
            parent_node_ids=["node_hypo_01"],
            claim_summary="反論B",
            cas_payload_hash="sha256:2222222222222222222222222222222222222222222222222222222222222222",
            merkle_hash="sha256:2222222222222222222222222222222222222222222222222222222222222222",
            status=DebateNodeStatus.ACCEPTED,
        )
        node3 = DebateNode(
            node_id="node_consensus_01",
            tree_id="tree_001",
            node_type=DebateNodeType.CONSENSUS,
            author_persona_id="persona_rin",
            epoch=2,
            parent_node_ids=["node_counter_01"],
            claim_summary="合意C",
            cas_payload_hash="sha256:3333333333333333333333333333333333333333333333333333333333333333",
            merkle_hash="sha256:3333333333333333333333333333333333333333333333333333333333333333",
            status=DebateNodeStatus.ACCEPTED,
        )

        tree = DebateWorldTree(
            tree_id="tree_001",
            topic="テストディベート",
            root_context_event_id="ev_001",
            participants=[self.persona_homura, self.persona_tanuki, self.persona_rin],
            nodes=[node1, node2, node3],
            edges=[
                DebateEdge(edge_id="e1", source_node_id="node_hypo_01", target_node_id="node_counter_01", relation=DebateEdgeRelation.REFUTES),
                DebateEdge(edge_id="e2", source_node_id="node_counter_01", target_node_id="node_consensus_01", relation=DebateEdgeRelation.RESOLVES),
            ],
            consensus_state=ConsensusState(is_resolved=True, winning_node_id="node_consensus_01", agreement_score=1.0),
        )

        # Validation should succeed
        tree.validate_acyclicity_and_epochs()
        self.assertEqual(tree.get_node("node_counter_01").author_persona_id, "persona_homura")

    def test_epoch_violation_raises_error(self):
        node1 = DebateNode(
            node_id="node_hypo_01",
            tree_id="tree_001",
            node_type=DebateNodeType.HYPOTHESIS,
            author_persona_id="persona_tanuki",
            epoch=2,
            parent_node_ids=[],
            claim_summary="仮説A",
            cas_payload_hash="sha256:1111111111111111111111111111111111111111111111111111111111111111",
            merkle_hash="sha256:1111111111111111111111111111111111111111111111111111111111111111",
        )
        # Invalid node with epoch <= parent's epoch (epoch 1 referencing epoch 2)
        node2 = DebateNode(
            node_id="node_counter_01",
            tree_id="tree_001",
            node_type=DebateNodeType.COUNTER_ARGUMENT,
            author_persona_id="persona_homura",
            epoch=1,
            parent_node_ids=["node_hypo_01"],
            claim_summary="反論B",
            cas_payload_hash="sha256:2222222222222222222222222222222222222222222222222222222222222222",
            merkle_hash="sha256:2222222222222222222222222222222222222222222222222222222222222222",
        )

        tree = DebateWorldTree(
            tree_id="tree_001",
            topic="テストディベート",
            root_context_event_id="ev_001",
            participants=[self.persona_homura, self.persona_tanuki],
            nodes=[node1, node2],
        )

        with self.assertRaises(ValueError) as ctx:
            tree.validate_acyclicity_and_epochs()
        self.assertIn("Epoch violation", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
