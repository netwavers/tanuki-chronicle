"""
Mermaid.js Generator for EBNF Grammars

Generates Mermaid.js diagrams for:
- Rule Dependency DAG (`graph TD` / `graph LR`)
- Railroad State Machine Diagram (`stateDiagram-v2`)
- Expression AST Tree (`graph TD`)
"""

from __future__ import annotations
import html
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


class MermaidGenerator:
    """Generates Mermaid.js markup for EBNF grammars."""

    @staticmethod
    def generate_dependency_dag(
        grammar: EBNFGrammar,
        audit_report: Optional[GrammarAuditReport] = None,
        direction: str = "TD",
    ) -> str:
        """Generate a Mermaid Rule Dependency DAG."""
        if audit_report is None:
            audit_report = GrammarAuditor(grammar).audit()

        # Build lookup for rank
        rule_rank: Dict[str, int] = {}
        for r, rules in audit_report.strata_layers.items():
            for name in rules:
                rule_rank[name] = r

        # Build error and dead sets
        error_rules: Set[str] = {
            d.rule_name for d in audit_report.diagnostics if d.severity == DiagnosticSeverity.ERROR
        }
        warning_rules: Set[str] = {
            d.rule_name for d in audit_report.diagnostics if d.severity == DiagnosticSeverity.WARNING
        }
        dead_set: Set[str] = set(audit_report.dead_rules)

        # SCC cluster membership
        scc_lookup: Dict[str, int] = {}
        for idx, cluster in enumerate(audit_report.scc_clusters):
            if len(cluster) > 1:
                for r_name in cluster:
                    scc_lookup[r_name] = idx

        lines: List[str] = [
            f"graph {direction}",
            "    %% Style Definitions",
            "    classDef default fill:#ffffff,stroke:#333333,stroke-width:1px;",
            "    classDef entry fill:#d1ecf1,stroke:#0c5460,stroke-width:2px;",
            "    classDef lexer fill:#e2e3e5,stroke:#383d41,stroke-width:1px;",
            "    classDef error fill:#ffcccc,stroke:#cc0000,stroke-width:2px;",
            "    classDef warning fill:#fff3cd,stroke:#856404,stroke-width:1px;",
            "    classDef scc fill:#e8f4f8,stroke:#17a2b8,stroke-dasharray: 5 5;",
            "",
        ]

        # Subgraphs for SCC clusters
        scc_groups: Dict[int, List[str]] = {}
        for r_name, c_idx in scc_lookup.items():
            scc_groups.setdefault(c_idx, []).append(r_name)

        rendered_rules: Set[str] = set()

        for c_idx, members in sorted(scc_groups.items()):
            c_rank = rule_rank.get(members[0], 0)
            lines.append(f"    subgraph Cluster_SCC_{c_idx}[\"再帰クラスタ: Group {c_idx + 1} (Rank {c_rank})\"]")
            for m in sorted(members):
                node_id = MermaidGenerator._sanitize_id(m)
                rank_str = f"Rank {rule_rank.get(m, 0)}"
                lines.append(f"        {node_id}[\"{m} ({rank_str})\"]")
                rendered_rules.add(m)
            lines.append("    end")
            lines.append("")

        # Standalone rules
        for name, rule in sorted(grammar.rules.items()):
            if name not in rendered_rules:
                node_id = MermaidGenerator._sanitize_id(name)
                rank_str = f"Rank {rule_rank.get(name, 0)}"
                tags: List[str] = []
                if rule.is_entry or name == audit_report.entry_rule:
                    tags.append("Entry")
                if rule.is_lexer:
                    tags.append("Lexer")
                if name in dead_set:
                    tags.append("Dead")

                tag_suffix = f" [{', '.join(tags)}]" if tags else ""
                lines.append(f"    {node_id}[\"{name} ({rank_str}){tag_suffix}\"]")

        lines.append("")

        # Apply class styles
        for name, rule in sorted(grammar.rules.items()):
            node_id = MermaidGenerator._sanitize_id(name)
            if name in error_rules:
                lines.append(f"    class {node_id} error;")
            elif name in dead_set or name in warning_rules:
                lines.append(f"    class {node_id} warning;")
            elif rule.is_entry or name == audit_report.entry_rule:
                lines.append(f"    class {node_id} entry;")
            elif rule.is_lexer:
                lines.append(f"    class {node_id} lexer;")

        lines.append("")

        # Dependency edges
        edge_set: Set[str] = set()
        for name, rule in sorted(grammar.rules.items()):
            u_id = MermaidGenerator._sanitize_id(name)
            for target in sorted(rule.get_referenced_symbols()):
                v_id = MermaidGenerator._sanitize_id(target)
                edge_key = f"{u_id}-->{v_id}"
                if edge_key not in edge_set:
                    edge_set.add(edge_key)
                    if target not in grammar.rules:
                        # Dangling node
                        lines.append(f"    {v_id}[\"{target} (Missing)\"]")
                        lines.append(f"    class {v_id} error;")
                    lines.append(f"    {u_id} --> {v_id}")

        return "\n".join(lines)

    @staticmethod
    def generate_railroad_state(rule: EBNFRule) -> str:
        """Generate Mermaid stateDiagram-v2 for a single EBNFRule."""
        lines: List[str] = [
            "stateDiagram-v2",
            "    direction LR",
            "    [*] --> Start",
            "    Start --> In",
        ]

        state_counter = 0

        def _gen_expr(expr: EBNFExpression, in_state: str, out_state: str) -> None:
            nonlocal state_counter
            if isinstance(expr, TerminalExpr):
                state_counter += 1
                s_name = f"Term_{state_counter}"
                val_escaped = expr.value.replace('"', "'")
                lines.append(f"    {in_state} --> {s_name}: \"{val_escaped}\"")
                lines.append(f"    {s_name} --> {out_state}")

            elif isinstance(expr, NonTerminalExpr):
                state_counter += 1
                s_name = f"Rule_{state_counter}"
                lines.append(f"    {in_state} --> {s_name}: {expr.rule_name}")
                lines.append(f"    {s_name} --> {out_state}")

            elif isinstance(expr, RegexExpr):
                state_counter += 1
                s_name = f"Regex_{state_counter}"
                pat_escaped = expr.pattern.replace('"', "'")
                lines.append(f"    {in_state} --> {s_name}: /{pat_escaped}/")
                lines.append(f"    {s_name} --> {out_state}")

            elif isinstance(expr, SequenceExpr):
                if not expr.elements:
                    lines.append(f"    {in_state} --> {out_state}")
                else:
                    curr_in = in_state
                    for i, el in enumerate(expr.elements):
                        if i == len(expr.elements) - 1:
                            curr_out = out_state
                        else:
                            state_counter += 1
                            curr_out = f"Seq_{state_counter}"
                        _gen_expr(el, curr_in, curr_out)
                        curr_in = curr_out

            elif isinstance(expr, ChoiceExpr):
                if not expr.alternatives:
                    lines.append(f"    {in_state} --> {out_state}")
                else:
                    state_counter += 1
                    fork_state = f"Fork_{state_counter}"
                    state_counter += 1
                    join_state = f"Join_{state_counter}"
                    lines.append(f"    state {fork_state} <<fork>>")
                    lines.append(f"    state {join_state} <<join>>")
                    lines.append(f"    {in_state} --> {fork_state}")
                    for alt in expr.alternatives:
                        _gen_expr(alt, fork_state, join_state)
                    lines.append(f"    {join_state} --> {out_state}")

            elif isinstance(expr, OptionalExpr):
                # Bypass edge + child
                lines.append(f"    {in_state} --> {out_state}: (skip)")
                _gen_expr(expr.element, in_state, out_state)

            elif isinstance(expr, RepetitionExpr):
                state_counter += 1
                loop_in = f"LoopIn_{state_counter}"
                state_counter += 1
                loop_out = f"LoopOut_{state_counter}"
                if expr.min_occurs == 0:
                    lines.append(f"    {in_state} --> {out_state}: (0 occurs)")
                lines.append(f"    {in_state} --> {loop_in}")
                _gen_expr(expr.element, loop_in, loop_out)
                lines.append(f"    {loop_out} --> {loop_in}: (repeat)")
                lines.append(f"    {loop_out} --> {out_state}")

            elif isinstance(expr, GroupExpr):
                _gen_expr(expr.element, in_state, out_state)

            elif isinstance(expr, ExceptionExpr):
                _gen_expr(expr.base, in_state, out_state)

        _gen_expr(rule.expression, "In", "Out")
        lines.append("    Out --> End")
        lines.append("    End --> [*]")
        return "\n".join(lines)

    @staticmethod
    def generate_expression_ast(rule: EBNFRule) -> str:
        """Generate Mermaid graph TD for expression AST."""
        lines: List[str] = [
            "graph TD",
            "    classDef op fill:#e1f5fe,stroke:#0288d1,stroke-width:1px;",
            "    classDef term fill:#e8f8f5,stroke:#26a69a,stroke-width:1px;",
            "    classDef nonterm fill:#fff8e1,stroke:#ffa000,stroke-width:1px;",
        ]
        counter = 0

        def _traverse(expr: EBNFExpression) -> str:
            nonlocal counter
            counter += 1
            node_id = f"node_{counter}"

            if isinstance(expr, TerminalExpr):
                val = expr.value.replace('"', "'")
                lines.append(f"    {node_id}[\"Terminal: '{val}'\"]:::term")
            elif isinstance(expr, NonTerminalExpr):
                lines.append(f"    {node_id}[\"NonTerminal: {expr.rule_name}\"]:::nonterm")
            elif isinstance(expr, RegexExpr):
                pat = expr.pattern.replace('"', "'")
                lines.append(f"    {node_id}[\"Regex: /{pat}/\"]:::term")
            elif isinstance(expr, SequenceExpr):
                lines.append(f"    {node_id}[\"Sequence ()\"]:::op")
                for el in expr.elements:
                    child_id = _traverse(el)
                    lines.append(f"    {node_id} --> {child_id}")
            elif isinstance(expr, ChoiceExpr):
                lines.append(f"    {node_id}[\"Choice (|)\"]:::op")
                for alt in expr.alternatives:
                    child_id = _traverse(alt)
                    lines.append(f"    {node_id} --> {child_id}")
            elif isinstance(expr, OptionalExpr):
                lines.append(f"    {node_id}[\"Optional (?)\"]:::op")
                child_id = _traverse(expr.element)
                lines.append(f"    {node_id} --> {child_id}")
            elif isinstance(expr, RepetitionExpr):
                occurs = f"min={expr.min_occurs}"
                lines.append(f"    {node_id}[\"Repetition ({{{occurs}}})\"]:::op")
                child_id = _traverse(expr.element)
                lines.append(f"    {node_id} --> {child_id}")
            elif isinstance(expr, GroupExpr):
                lines.append(f"    {node_id}[\"Group ()\"]:::op")
                child_id = _traverse(expr.element)
                lines.append(f"    {node_id} --> {child_id}")
            elif isinstance(expr, ExceptionExpr):
                lines.append(f"    {node_id}[\"Exception (-)\"]:::op")
                b_id = _traverse(expr.base)
                e_id = _traverse(expr.except_expr)
                lines.append(f"    {node_id} -->|base| {b_id}")
                lines.append(f"    {node_id} -->|except| {e_id}")

            return node_id

        root_id = f"Rule_{rule.name}"
        lines.append(f"    {root_id}[\"Rule: {rule.name}\"]")
        child_id = _traverse(rule.expression)
        lines.append(f"    {root_id} --> {child_id}")

        return "\n".join(lines)

    @staticmethod
    def _sanitize_id(name: str) -> str:
        return name.replace("-", "_").replace(".", "_").replace(" ", "_")
