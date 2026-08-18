"""
Static Grammar Auditor Engine

Implements comprehensive static analysis passes:
- Pass 1: Nullability & FIRST Set fixed-point iteration
- Pass 2: Left Recursion detection (Direct, Nullable-hidden, and Indirect SCC cycles)
- Pass 3: Reachability & Dead Rules detection
- Pass 4: Symbol Resolution & Dangling References detection
- Pass 5: Tarjan Strongly Connected Components (SCC) & Bottom-Up Stratification Leveling
"""

from __future__ import annotations
from collections import defaultdict, deque
import re
from typing import Dict, List, Set, Tuple, Optional, Any

from .models import (
    DiagnosticSeverity,
    EBNFExpression,
    EBNFGrammar,
    EBNFRule,
    EBNFNodeType,
    TerminalExpr,
    NonTerminalExpr,
    RegexExpr,
    SequenceExpr,
    ChoiceExpr,
    OptionalExpr,
    RepetitionExpr,
    GroupExpr,
    ExceptionExpr,
    GrammarDiagnostic,
    GrammarAuditReport,
    SourceSpan,
)


class GrammarAuditor:
    """Audits an EBNFGrammar AST model for structural and semantic validity."""

    def __init__(self, grammar: EBNFGrammar):
        self.grammar = grammar
        self.diagnostics: List[GrammarDiagnostic] = []
        self.nullability_map: Dict[str, bool] = {}
        self.leading_nonterminals_map: Dict[str, Set[str]] = {}
        self.pure_leading_nonterminals_map: Dict[str, Set[str]] = {}
        self.dependency_graph: Dict[str, Set[str]] = defaultdict(set)
        self.first_graph: Dict[str, Set[str]] = defaultdict(set)
        self.scc_clusters: List[List[str]] = []
        self.strata_layers: Dict[int, List[str]] = defaultdict(list)
        self.dead_rules: List[str] = []
        self.dangling_symbols: List[str] = []
        self.entry_rule: Optional[str] = grammar.get_entry_rule_name()

    def audit(self) -> GrammarAuditReport:
        self.diagnostics.clear()
        self.dead_rules.clear()
        self.dangling_symbols.clear()
        self.scc_clusters.clear()
        self.strata_layers.clear()

        # Pass 4 first (detect dangling symbols early)
        self._pass4_symbol_resolution()

        # Pass 1: Nullability computation
        self._pass1_nullability_and_first()

        # Pass 2: Left recursion analysis
        self._pass2_left_recursion_analysis()

        # Pass 3: Reachability & Dead Rules
        self._pass3_reachability_analysis()

        # Pass 5: SCC & Stratification
        self._pass5_scc_and_stratification()

        is_valid = not any(d.severity == DiagnosticSeverity.ERROR for d in self.diagnostics)

        # Convert strata layers to regular dict sorted by key
        sorted_strata = {k: sorted(v) for k, v in sorted(self.strata_layers.items())}

        return GrammarAuditReport(
            is_valid=is_valid,
            rules_count=len(self.grammar.rules),
            entry_rule=self.entry_rule,
            diagnostics=list(self.diagnostics),
            scc_clusters=[sorted(c) for c in self.scc_clusters],
            strata_layers=sorted_strata,
            dead_rules=sorted(self.dead_rules),
            dangling_symbols=sorted(self.dangling_symbols),
        )

    # -------------------------------------------------------------------------
    # Pass 4: Symbol Resolution & Dangling References
    # -------------------------------------------------------------------------
    def _pass4_symbol_resolution(self) -> None:
        defined_rules = set(self.grammar.rules.keys())
        dangling_set: Set[str] = set()

        for rule_name, rule in self.grammar.rules.items():
            referenced = rule.get_referenced_symbols()
            self.dependency_graph[rule_name] = set(referenced)
            for sym in referenced:
                if sym not in defined_rules:
                    dangling_set.add(sym)
                    self.diagnostics.append(
                        GrammarDiagnostic(
                            code="E004_DANGLING_SYMBOL",
                            severity=DiagnosticSeverity.ERROR,
                            rule_name=rule_name,
                            message=f"Undefined rule reference '{sym}' in rule '{rule_name}'",
                            span=rule.span,
                            suggested_fix=f"Define rule '{sym} = ...;' or verify spelling.",
                        )
                    )
        self.dangling_symbols = sorted(dangling_set)

    # -------------------------------------------------------------------------
    # Pass 1: Nullability & FIRST Set Computation
    # -------------------------------------------------------------------------
    def _pass1_nullability_and_first(self) -> None:
        # Fixed point iteration for nullability
        self.nullability_map = {name: False for name in self.grammar.rules}

        changed = True
        max_iter = max(len(self.grammar.rules) * 2, 100)
        iteration = 0

        while changed and iteration < max_iter:
            changed = False
            iteration += 1
            for name, rule in self.grammar.rules.items():
                new_null = self._eval_expr_nullable(rule.expression, self.nullability_map)
                if new_null != self.nullability_map[name]:
                    self.nullability_map[name] = new_null
                    changed = True

        # Compute leading nonterminals for each rule
        for name, rule in self.grammar.rules.items():
            leads, pure_leads = self._eval_leading_nonterminals(rule.expression, self.nullability_map)
            self.leading_nonterminals_map[name] = leads
            self.pure_leading_nonterminals_map[name] = pure_leads
            self.first_graph[name] = set(leads)

            # Annotate rule expression
            self._annotate_nullability(rule.expression, self.nullability_map)

    def _eval_expr_nullable(self, expr: EBNFExpression, null_map: Dict[str, bool]) -> bool:
        if isinstance(expr, TerminalExpr):
            return len(expr.value) == 0
        if isinstance(expr, RegexExpr):
            try:
                return bool(re.match(expr.pattern, ""))
            except Exception:
                return False
        if isinstance(expr, NonTerminalExpr):
            return null_map.get(expr.rule_name, False)
        if isinstance(expr, SequenceExpr):
            return all(self._eval_expr_nullable(el, null_map) for el in expr.elements)
        if isinstance(expr, ChoiceExpr):
            return any(self._eval_expr_nullable(alt, null_map) for alt in expr.alternatives)
        if isinstance(expr, OptionalExpr):
            return True
        if isinstance(expr, RepetitionExpr):
            return expr.min_occurs == 0 or self._eval_expr_nullable(expr.element, null_map)
        if isinstance(expr, GroupExpr):
            return self._eval_expr_nullable(expr.element, null_map)
        if isinstance(expr, ExceptionExpr):
            return self._eval_expr_nullable(expr.base, null_map)
        return False

    def _annotate_nullability(self, expr: EBNFExpression, null_map: Dict[str, bool]) -> bool:
        null_val = self._eval_expr_nullable(expr, null_map)
        expr.nullable = null_val
        if isinstance(expr, SequenceExpr):
            for el in expr.elements:
                self._annotate_nullability(el, null_map)
        elif isinstance(expr, ChoiceExpr):
            for alt in expr.alternatives:
                self._annotate_nullability(alt, null_map)
        elif isinstance(expr, (OptionalExpr, RepetitionExpr, GroupExpr)):
            self._annotate_nullability(expr.element, null_map)
        elif isinstance(expr, ExceptionExpr):
            self._annotate_nullability(expr.base, null_map)
            self._annotate_nullability(expr.except_expr, null_map)
        return null_val

    def _eval_leading_nonterminals(
        self,
        expr: EBNFExpression,
        null_map: Dict[str, bool],
    ) -> Tuple[Set[str], Set[str]]:
        """Returns (all_leading_nonterminals_accounting_for_nullables, pure_direct_leading_nonterminals)."""
        if isinstance(expr, NonTerminalExpr):
            return {expr.rule_name}, {expr.rule_name}

        if isinstance(expr, (TerminalExpr, RegexExpr)):
            return set(), set()

        if isinstance(expr, SequenceExpr):
            leads: Set[str] = set()
            pure_leads: Set[str] = set()
            if expr.elements:
                first_leads, first_pure = self._eval_leading_nonterminals(expr.elements[0], null_map)
                pure_leads.update(first_pure)
                leads.update(first_leads)
                # Nullable propagation for subsequent elements
                for el in expr.elements:
                    el_leads, _ = self._eval_leading_nonterminals(el, null_map)
                    leads.update(el_leads)
                    if not self._eval_expr_nullable(el, null_map):
                        break
            return leads, pure_leads

        if isinstance(expr, ChoiceExpr):
            leads = set()
            pure_leads = set()
            for alt in expr.alternatives:
                a_leads, a_pure = self._eval_leading_nonterminals(alt, null_map)
                leads.update(a_leads)
                pure_leads.update(a_pure)
            return leads, pure_leads

        if isinstance(expr, (OptionalExpr, RepetitionExpr, GroupExpr)):
            return self._eval_leading_nonterminals(expr.element, null_map)

        if isinstance(expr, ExceptionExpr):
            return self._eval_leading_nonterminals(expr.base, null_map)

        return set(), set()

    # -------------------------------------------------------------------------
    # Pass 2: Left Recursion Analysis
    # -------------------------------------------------------------------------
    def _pass2_left_recursion_analysis(self) -> None:
        # Check Direct Left Recursion
        for rule_name, rule in self.grammar.rules.items():
            leads = self.leading_nonterminals_map.get(rule_name, set())
            pure_leads = self.pure_leading_nonterminals_map.get(rule_name, set())

            if rule_name in pure_leads:
                self.diagnostics.append(
                    GrammarDiagnostic(
                        code="E001_DIRECT_LEFT_RECURSION",
                        severity=DiagnosticSeverity.ERROR,
                        rule_name=rule_name,
                        message=f"Direct left recursion detected in rule '{rule_name}'",
                        cycle_path=[rule_name, rule_name],
                        span=rule.span,
                        suggested_fix="Refactor into iteration: A = B { op B } or rewrite to right recursion.",
                    )
                )
            elif rule_name in leads:
                self.diagnostics.append(
                    GrammarDiagnostic(
                        code="E002_NULLABLE_LEFT_RECURSION",
                        severity=DiagnosticSeverity.ERROR,
                        rule_name=rule_name,
                        message=f"Nullable-hidden direct left recursion detected in rule '{rule_name}' via nullable prefix",
                        cycle_path=[rule_name, rule_name],
                        span=rule.span,
                        suggested_fix="Eliminate nullable prefix before recursive non-terminal.",
                    )
                )

        # Check Indirect Left Recursion Cycles (Cycles of length >= 2 in G_FIRST)
        cycles = self._find_elementary_cycles(self.first_graph)
        reported_cycles: Set[Tuple[str, ...]] = set()

        for cycle in cycles:
            if len(cycle) < 2:
                continue  # Direct recursion already handled
            # Canonical cycle representation
            min_idx = cycle.index(min(cycle))
            normalized = tuple(cycle[min_idx:] + cycle[:min_idx])
            if normalized in reported_cycles:
                continue
            reported_cycles.add(normalized)

            cycle_path = list(cycle) + [cycle[0]]
            path_str = " -> ".join(cycle_path)
            head_rule = cycle[0]
            span = self.grammar.rules[head_rule].span if head_rule in self.grammar.rules else None

            self.diagnostics.append(
                GrammarDiagnostic(
                    code="E003_INDIRECT_LEFT_RECURSION",
                    severity=DiagnosticSeverity.ERROR,
                    rule_name=head_rule,
                    message=f"Indirect left recursion cycle detected: {path_str}",
                    cycle_path=cycle_path,
                    span=span,
                    suggested_fix=f"Eliminate mutual left-recursion across cycle ({path_str}).",
                )
            )

    def _find_elementary_cycles(self, graph: Dict[str, Set[str]]) -> List[List[str]]:
        """Find elementary cycles of length >= 2 by exploring non-trivial SCCs iteratively."""
        all_cycles: List[List[str]] = []
        nodes = sorted(graph.keys())
        first_sccs = self._tarjan_scc(graph, nodes)

        for comp in first_sccs:
            if len(comp) < 2:
                continue
            comp_set = set(comp)
            subgraph = {u: sorted(graph.get(u, set()) & comp_set) for u in comp}
            comp_nodes = sorted(comp)

            for start_node in comp_nodes:
                stack = [(start_node, [start_node], iter(subgraph.get(start_node, [])))]
                visited_set = {start_node}

                while stack:
                    curr, path, children = stack[-1]
                    try:
                        nxt = next(children)
                        if nxt == start_node:
                            if len(path) >= 2:
                                all_cycles.append(list(path))
                        elif nxt not in visited_set and nxt > start_node:
                            visited_set.add(nxt)
                            stack.append((nxt, path + [nxt], iter(subgraph.get(nxt, []))))
                    except StopIteration:
                        stack.pop()
                        visited_set.discard(curr)
        return all_cycles

    # -------------------------------------------------------------------------
    # Pass 3: Reachability & Dead Rules
    # -------------------------------------------------------------------------
    def _pass3_reachability_analysis(self) -> None:
        if not self.grammar.rules:
            return

        entry = self.entry_rule
        if not entry or entry not in self.grammar.rules:
            return

        reachable: Set[str] = set()
        queue: deque[str] = deque([entry])
        reachable.add(entry)

        while queue:
            curr = queue.popleft()
            for neighbor in self.dependency_graph.get(curr, set()):
                if neighbor in self.grammar.rules and neighbor not in reachable:
                    reachable.add(neighbor)
                    queue.append(neighbor)

        for rule_name, rule in self.grammar.rules.items():
            if rule_name not in reachable:
                self.dead_rules.append(rule_name)
                self.diagnostics.append(
                    GrammarDiagnostic(
                        code="W001_DEAD_RULE",
                        severity=DiagnosticSeverity.WARNING,
                        rule_name=rule_name,
                        message=f"Rule '{rule_name}' is unreachable from entry point '{entry}'",
                        span=rule.span,
                        suggested_fix=f"Connect '{rule_name}' to the entry grammar or remove it if unused.",
                    )
                )

    # -------------------------------------------------------------------------
    # Pass 5: Strongly Connected Components (SCC) & Stratification
    # -------------------------------------------------------------------------
    def _tarjan_scc(self, graph: Dict[str, Set[str]], all_nodes: List[str]) -> List[List[str]]:
        """Iterative Tarjan SCC algorithm supporting arbitrarily deep call trees."""
        idx = 0
        indices: Dict[str, int] = {}
        lowlinks: Dict[str, int] = {}
        on_stack: Dict[str, bool] = defaultdict(bool)
        stack: List[str] = []
        sccs: List[List[str]] = []

        for root in all_nodes:
            if root in indices:
                continue

            call_stack = [(root, iter(sorted(graph.get(root, set()))))]
            indices[root] = idx
            lowlinks[root] = idx
            idx += 1
            stack.append(root)
            on_stack[root] = True

            while call_stack:
                v, children = call_stack[-1]
                try:
                    w = next(children)
                    if w not in graph:
                        continue
                    if w not in indices:
                        indices[w] = idx
                        lowlinks[w] = idx
                        idx += 1
                        stack.append(w)
                        on_stack[w] = True
                        call_stack.append((w, iter(sorted(graph.get(w, set())))))
                    elif on_stack[w]:
                        lowlinks[v] = min(lowlinks[v], indices[w])
                except StopIteration:
                    call_stack.pop()
                    if call_stack:
                        parent, _ = call_stack[-1]
                        lowlinks[parent] = min(lowlinks[parent], lowlinks[v])
                    if lowlinks[v] == indices[v]:
                        comp = []
                        while True:
                            node = stack.pop()
                            on_stack[node] = False
                            comp.append(node)
                            if node == v:
                                break
                        sccs.append(comp)
        return sccs

    def _pass5_scc_and_stratification(self) -> None:
        nodes = list(self.grammar.rules.keys())
        valid_dep_graph = {
            u: {v for v in self.dependency_graph.get(u, set()) if v in self.grammar.rules}
            for u in nodes
        }
        sccs = self._tarjan_scc(valid_dep_graph, nodes)

        # Record SCC clusters: components with size > 1 or self-referencing size == 1
        for comp in sccs:
            if len(comp) > 1:
                self.scc_clusters.append(comp)
            elif len(comp) == 1:
                single = comp[0]
                if single in self.dependency_graph.get(single, set()):
                    self.scc_clusters.append(comp)

        # Build Condensation DAG between SCC components
        node_to_comp: Dict[str, int] = {}
        for c_idx, comp in enumerate(sccs):
            for n in comp:
                node_to_comp[n] = c_idx

        comp_edges: Dict[int, Set[int]] = defaultdict(set)
        for u in nodes:
            u_comp = node_to_comp[u]
            for v in self.dependency_graph.get(u, set()):
                if v in node_to_comp:
                    v_comp = node_to_comp[v]
                    if u_comp != v_comp:
                        comp_edges[u_comp].add(v_comp)

        # Compute bottom-up stratum rank for each SCC component using topological queue
        # Leaves (comp with no outgoing edges to other comps) get rank 0
        comp_count = len(sccs)
        rev_edges: Dict[int, Set[int]] = defaultdict(set)
        out_degree: Dict[int, int] = {}

        for u in range(comp_count):
            children = comp_edges.get(u, set())
            out_degree[u] = len(children)
            for v in children:
                rev_edges[v].add(u)

        comp_rank: Dict[int, int] = {u: 0 for u in range(comp_count)}
        queue = deque([u for u in range(comp_count) if out_degree[u] == 0])

        while queue:
            curr = queue.popleft()
            curr_r = comp_rank[curr]
            for parent in rev_edges.get(curr, set()):
                comp_rank[parent] = max(comp_rank[parent], curr_r + 1)
                out_degree[parent] -= 1
                if out_degree[parent] == 0:
                    queue.append(parent)

        # Group rules by stratum rank
        for c_idx, comp in enumerate(sccs):
            r = comp_rank.get(c_idx, 0)
            for rule_name in comp:
                self.strata_layers[r].append(rule_name)


def audit_grammar(grammar: EBNFGrammar) -> GrammarAuditReport:
    """Convenience function to audit an EBNFGrammar and return a GrammarAuditReport."""
    auditor = GrammarAuditor(grammar)
    return auditor.audit()
