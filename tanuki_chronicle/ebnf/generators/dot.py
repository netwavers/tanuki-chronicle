"""
Graphviz (DOT) Generator for EBNF Grammars

Generates Graphviz DOT source code for:
- Rule Dependency DAG with SCC subgraph clustering, Stratification ranks, and Error highlights
- Expression AST Operator Trees
"""

from __future__ import annotations
from typing import Dict, List, Optional, Set

from ..models import (
    EBNFGrammar,
    EBNFRule,
    GrammarAuditReport,
    DiagnosticSeverity,
    EBNFExpression,
    TerminalExpr,
    NonTerminalExpr,
    RegexExpr,
    SequenceExpr,
    ChoiceExpr,
    OptionalExpr,
    RepetitionExpr,
    GroupExpr,
    ExceptionExpr,
)
from ..auditor import GrammarAuditor


class DotGenerator:
    """Generates Graphviz DOT markup for EBNF grammars."""

    @staticmethod
    def generate_dependency_dag(
        grammar: EBNFGrammar,
        audit_report: Optional[GrammarAuditReport] = None,
        rankdir: str = "LR",
    ) -> str:
        """Generate a Graphviz DOT representation of the Rule Dependency DAG."""
        if audit_report is None:
            audit_report = GrammarAuditor(grammar).audit()

        # Build rank lookup
        rule_rank: Dict[str, int] = {}
        for r, rules in audit_report.strata_layers.items():
            for name in rules:
                rule_rank[name] = r

        error_rules: Set[str] = {
            d.rule_name for d in audit_report.diagnostics if d.severity == DiagnosticSeverity.ERROR
        }
        warning_rules: Set[str] = {
            d.rule_name for d in audit_report.diagnostics if d.severity == DiagnosticSeverity.WARNING
        }
        dead_set: Set[str] = set(audit_report.dead_rules)

        scc_lookup: Dict[str, int] = {}
        for idx, cluster in enumerate(audit_report.scc_clusters):
            if len(cluster) > 1:
                for r_name in cluster:
                    scc_lookup[r_name] = idx

        lines: List[str] = [
            "digraph EBNF_Dependency_DAG {",
            f"    rankdir={rankdir};",
            "    node [shape=box, style=\"rounded,filled\", fontname=\"Helvetica,Arial,sans-serif\", fillcolor=\"#ffffff\", color=\"#333333\", fontsize=11];",
            "    edge [color=\"#555555\", arrowsize=0.8, fontname=\"Helvetica,Arial,sans-serif\", fontsize=9];",
            "",
        ]

        # Group rules by SCC
        scc_groups: Dict[int, List[str]] = {}
        for r_name, c_idx in scc_lookup.items():
            scc_groups.setdefault(c_idx, []).append(r_name)

        rendered_rules: Set[str] = set()

        # Emit SCC Clusters
        for c_idx, members in sorted(scc_groups.items()):
            c_rank = rule_rank.get(members[0], 0)
            lines.append(f"    // SCC Cluster {c_idx}")
            lines.append(f"    subgraph cluster_scc_{c_idx} {{")
            lines.append(f"        label = \"SCC Recursive Cluster {c_idx + 1} (Rank {c_rank})\";")
            lines.append("        style = \"dashed,filled\";")
            lines.append("        color = \"#17a2b8\";")
            lines.append("        bgcolor = \"#f8fbfd\";")
            for m in sorted(members):
                rule = grammar.rules.get(m)
                node_stmt = DotGenerator._format_node(m, rule, rule_rank.get(m, 0), audit_report, error_rules, warning_rules, dead_set)
                lines.append(f"        {node_stmt}")
                rendered_rules.add(m)
            lines.append("    }")
            lines.append("")

        # Emit Standalone Nodes
        lines.append("    // Standalone Rule Nodes")
        for name, rule in sorted(grammar.rules.items()):
            if name not in rendered_rules:
                node_stmt = DotGenerator._format_node(name, rule, rule_rank.get(name, 0), audit_report, error_rules, warning_rules, dead_set)
                lines.append(f"    {node_stmt}")

        # Missing / Dangling Nodes
        for sym in audit_report.dangling_symbols:
            lines.append(f"    \"{sym}\" [label=\"{sym}\\n(Undefined)\", fillcolor=\"#ffcccc\", color=\"#cc0000\", style=\"dashed,filled\"];")

        lines.append("")
        lines.append("    // Dependency Edges")

        edge_set: Set[str] = set()
        for name, rule in sorted(grammar.rules.items()):
            for target in sorted(rule.get_referenced_symbols()):
                edge_key = f"{name}->{target}"
                if edge_key not in edge_set:
                    edge_set.add(edge_key)
                    # Check if target is part of an SCC cycle back to name
                    is_rec = name in scc_lookup and target in scc_lookup and scc_lookup[name] == scc_lookup[target]
                    edge_attrs = " [color=\"#cc0000\", penwidth=1.5, label=\"recursive\"]" if is_rec else ""
                    lines.append(f"    \"{name}\" -> \"{target}\"{edge_attrs};")

        lines.append("}")
        return "\n".join(lines)

    @staticmethod
    def _format_node(
        name: str,
        rule: Optional[EBNFRule],
        rank: int,
        audit_report: GrammarAuditReport,
        error_rules: Set[str],
        warning_rules: Set[str],
        dead_set: Set[str],
    ) -> str:
        tags: List[str] = [f"Rank {rank}"]
        is_entry = (rule and rule.is_entry) or name == audit_report.entry_rule
        is_lexer = rule and rule.is_lexer
        is_dead = name in dead_set
        is_error = name in error_rules

        if is_entry:
            tags.insert(0, "Entry")
        if is_lexer:
            tags.append("Lexer")
        if is_dead:
            tags.append("Dead")

        label = f"{name}\\n({', '.join(tags)})"

        if is_error:
            return f"\"{name}\" [label=\"{label}\", fillcolor=\"#ffcccc\", color=\"#cc0000\", penwidth=2];"
        if is_dead or (name in warning_rules):
            return f"\"{name}\" [label=\"{label}\", fillcolor=\"#fff3cd\", color=\"#856404\", style=\"dashed,filled\"];"
        if is_entry:
            return f"\"{name}\" [label=\"{label}\", fillcolor=\"#d1ecf1\", color=\"#0c5460\", penwidth=2];"
        if is_lexer:
            return f"\"{name}\" [label=\"{label}\", fillcolor=\"#e2e3e5\", color=\"#383d41\"];"
        return f"\"{name}\" [label=\"{label}\", fillcolor=\"#ffffff\", color=\"#333333\"];"

    @staticmethod
    def generate_expression_ast(rule: EBNFRule) -> str:
        """Generate Graphviz DOT for an Expression AST tree."""
        lines: List[str] = [
            f"digraph AST_{rule.name} {{",
            "    rankdir=TD;",
            "    node [shape=box, style=\"rounded,filled\", fontname=\"Helvetica,Arial,sans-serif\", fontsize=10];",
            "    edge [color=\"#555555\", arrowsize=0.7];",
            "",
        ]

        counter = 0

        def _traverse(expr: EBNFExpression) -> str:
            nonlocal counter
            counter += 1
            node_id = f"node_{counter}"

            if isinstance(expr, TerminalExpr):
                val = expr.value.replace('"', '\\"')
                lines.append(f"    {node_id} [label=\"Terminal\\n'{val}'\", fillcolor=\"#e8f8f5\", color=\"#26a69a\"];")
            elif isinstance(expr, NonTerminalExpr):
                lines.append(f"    {node_id} [label=\"NonTerminal\\n{expr.rule_name}\", fillcolor=\"#fff8e1\", color=\"#ffa000\"];")
            elif isinstance(expr, RegexExpr):
                pat = expr.pattern.replace('"', '\\"')
                lines.append(f"    {node_id} [label=\"Regex\\n/{pat}/\", fillcolor=\"#e8f8f5\", color=\"#26a69a\"];")
            elif isinstance(expr, SequenceExpr):
                lines.append(f"    {node_id} [label=\"Sequence (,)\", fillcolor=\"#e1f5fe\", color=\"#0288d1\"];")
                for el in expr.elements:
                    cid = _traverse(el)
                    lines.append(f"    {node_id} -> {cid};")
            elif isinstance(expr, ChoiceExpr):
                lines.append(f"    {node_id} [label=\"Choice (|)\", fillcolor=\"#e1f5fe\", color=\"#0288d1\"];")
                for alt in expr.alternatives:
                    cid = _traverse(alt)
                    lines.append(f"    {node_id} -> {cid};")
            elif isinstance(expr, OptionalExpr):
                lines.append(f"    {node_id} [label=\"Optional (?)\", fillcolor=\"#e1f5fe\", color=\"#0288d1\"];")
                cid = _traverse(expr.element)
                lines.append(f"    {node_id} -> {cid};")
            elif isinstance(expr, RepetitionExpr):
                lines.append(f"    {node_id} [label=\"Repetition (*)\", fillcolor=\"#e1f5fe\", color=\"#0288d1\"];")
                cid = _traverse(expr.element)
                lines.append(f"    {node_id} -> {cid};")
            elif isinstance(expr, GroupExpr):
                lines.append(f"    {node_id} [label=\"Group ()\", fillcolor=\"#e1f5fe\", color=\"#0288d1\"];")
                cid = _traverse(expr.element)
                lines.append(f"    {node_id} -> {cid};")
            elif isinstance(expr, ExceptionExpr):
                lines.append(f"    {node_id} [label=\"Exception (-)\", fillcolor=\"#e1f5fe\", color=\"#0288d1\"];")
                bid = _traverse(expr.base)
                eid = _traverse(expr.except_expr)
                lines.append(f"    {node_id} -> {bid} [label=\"base\"];")
                lines.append(f"    {node_id} -> {eid} [label=\"except\"];")

            return node_id

        root_id = f"Rule_{rule.name}"
        lines.append(f"    {root_id} [label=\"Rule: {rule.name}\", fillcolor=\"#d1ecf1\", color=\"#0c5460\", penwidth=2];")
        child_id = _traverse(rule.expression)
        lines.append(f"    {root_id} -> {child_id};")
        lines.append("}")
        return "\n".join(lines)
