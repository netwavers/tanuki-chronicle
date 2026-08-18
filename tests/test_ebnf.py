"""
Comprehensive Unit & Integration Test Suite for EBNF Parser, Auditor & Graph Generators
"""

import os
import unittest
import tempfile

from tanuki_chronicle.ebnf import (
    parse_ebnf,
    audit_grammar,
    EBNFParser,
    ParseError,
    DiagnosticSeverity,
    EBNFNodeType,
    MermaidGenerator,
    DotGenerator,
    RailroadSvgGenerator,
    JsonGenerator,
    HtmlViewerGenerator,
)


class TestEBNFLexerAndParser(unittest.TestCase):
    """Test Lexer tokenization and Parser AST generation."""

    def test_basic_rule_parsing(self):
        ebnf = """
        (* Comment *)
        RuleA = 'hello' , RuleB ;
        RuleB ::= "world" | /[0-9]+/ ;
        """
        grammar = parse_ebnf(ebnf)
        self.assertIn("RuleA", grammar.rules)
        self.assertIn("RuleB", grammar.rules)
        self.assertEqual(len(grammar.rules), 2)

        rule_a = grammar.rules["RuleA"]
        self.assertEqual(rule_a.name, "RuleA")
        self.assertEqual(rule_a.expression.node_type, EBNFNodeType.SEQUENCE)

        rule_b = grammar.rules["RuleB"]
        self.assertEqual(rule_b.expression.node_type, EBNFNodeType.CHOICE)

    def test_repetition_and_optionals(self):
        ebnf = """
        Complex = [ Opt ] , { Rep } , ( Group ) , 3 * Exact , Suffix? , Star* , Plus+ ;
        """
        grammar = parse_ebnf(ebnf)
        rule = grammar.rules["Complex"]
        seq = rule.expression
        self.assertEqual(seq.node_type, EBNFNodeType.SEQUENCE)
        self.assertEqual(len(seq.elements), 7)
        self.assertEqual(seq.elements[0].node_type, EBNFNodeType.OPTIONAL)
        self.assertEqual(seq.elements[1].node_type, EBNFNodeType.REPETITION)
        self.assertEqual(seq.elements[2].node_type, EBNFNodeType.GROUP)
        self.assertEqual(seq.elements[3].node_type, EBNFNodeType.REPETITION)
        self.assertEqual(seq.elements[3].min_occurs, 3)
        self.assertEqual(seq.elements[4].node_type, EBNFNodeType.OPTIONAL)
        self.assertEqual(seq.elements[5].node_type, EBNFNodeType.REPETITION)
        self.assertEqual(seq.elements[6].node_type, EBNFNodeType.REPETITION)
        self.assertEqual(seq.elements[6].min_occurs, 1)

    def test_exception_difference_parsing(self):
        ebnf = """
        Block = { Any - "-->" } ;
        """
        grammar = parse_ebnf(ebnf)
        rule = grammar.rules["Block"]
        rep = rule.expression
        self.assertEqual(rep.node_type, EBNFNodeType.REPETITION)
        exc = rep.element
        self.assertEqual(exc.node_type, EBNFNodeType.EXCEPTION)
        self.assertEqual(exc.base.node_type, EBNFNodeType.NON_TERMINAL)
        self.assertEqual(exc.except_expr.node_type, EBNFNodeType.TERMINAL)

    def test_nested_iso_comments(self):
        ebnf = """
        (* outer (* inner 1 (* deepest *) inner 2 *) rest *)
        Rule = "ok" ;
        """
        grammar = parse_ebnf(ebnf)
        self.assertIn("Rule", grammar.rules)

    def test_syntax_error_reporting(self):
        ebnf = """
        InvalidRule = ;
        """
        with self.assertRaises(ParseError) as ctx:
            parse_ebnf(ebnf)
        self.assertIn("ParseError", str(ctx.exception))


class TestStaticGrammarAuditor(unittest.TestCase):
    """Test 5-pass Static Grammar Auditor."""

    def test_tc01_direct_left_recursion(self):
        """TC-01: Direct left recursion in arithmetic grammar."""
        ebnf = """
        Expr ::= Expr "+" Term | Term ;
        Term ::= Term "*" Factor | Factor ;
        Factor ::= /[0-9]+/ | "(" Expr ")" ;
        """
        grammar = parse_ebnf(ebnf)
        report = audit_grammar(grammar)

        self.assertFalse(report.is_valid)
        codes = [d.code for d in report.diagnostics]
        self.assertIn("E001_DIRECT_LEFT_RECURSION", codes)

        expr_diag = next(d for d in report.diagnostics if d.rule_name == "Expr")
        self.assertEqual(expr_diag.code, "E001_DIRECT_LEFT_RECURSION")
        self.assertEqual(expr_diag.cycle_path, ["Expr", "Expr"])

        term_diag = next(d for d in report.diagnostics if d.rule_name == "Term")
        self.assertEqual(term_diag.code, "E001_DIRECT_LEFT_RECURSION")

    def test_tc02_nullable_hidden_left_recursion(self):
        """TC-02: Direct left recursion hidden behind a nullable element."""
        ebnf = """
        A ::= [B] A ;
        B ::= "x" ;
        """
        grammar = parse_ebnf(ebnf)
        report = audit_grammar(grammar)

        self.assertFalse(report.is_valid)
        codes = [d.code for d in report.diagnostics]
        self.assertIn("E002_NULLABLE_LEFT_RECURSION", codes)

        a_diag = next(d for d in report.diagnostics if d.rule_name == "A")
        self.assertEqual(a_diag.code, "E002_NULLABLE_LEFT_RECURSION")

    def test_tc03_mutual_indirect_left_recursion(self):
        """TC-03: Mutual indirect left recursion cycle (A -> B -> C -> A)."""
        ebnf = """
        A ::= B | "end_a" ;
        B ::= C | "end_b" ;
        C ::= A | "end_c" ;
        """
        grammar = parse_ebnf(ebnf)
        report = audit_grammar(grammar)

        self.assertFalse(report.is_valid)
        codes = [d.code for d in report.diagnostics]
        self.assertIn("E003_INDIRECT_LEFT_RECURSION", codes)

        ind_diag = next(d for d in report.diagnostics if d.code == "E003_INDIRECT_LEFT_RECURSION")
        self.assertIsNotNone(ind_diag.cycle_path)
        self.assertEqual(len(ind_diag.cycle_path), 4)
        self.assertEqual(ind_diag.cycle_path[0], ind_diag.cycle_path[-1])

        # SCC cluster should group A, B, C
        self.assertEqual(len(report.scc_clusters), 1)
        self.assertEqual(sorted(report.scc_clusters[0]), ["A", "B", "C"])

    def test_tc04_dead_and_dangling(self):
        """TC-04: Dead rules (unreachable) and Dangling symbols (undefined)."""
        ebnf = """
        @entry
        Program ::= Statement ";" ;
        Statement ::= Number ;
        DeadRule ::= "unreachable" ;
        Number ::= MissingToken ;
        """
        grammar = parse_ebnf(ebnf)
        report = audit_grammar(grammar)

        self.assertFalse(report.is_valid)
        self.assertIn("DeadRule", report.dead_rules)
        self.assertIn("MissingToken", report.dangling_symbols)

        codes = [d.code for d in report.diagnostics]
        self.assertIn("W001_DEAD_RULE", codes)
        self.assertIn("E004_DANGLING_SYMBOL", codes)

    def test_tc05_valid_json_grammar(self):
        """TC-05: Complete valid JSON grammar passes all audit checks with stratification."""
        ebnf = """
        @entry JSON ::= Value ;
        Value ::= Object | Array | String | Number | "true" | "false" | "null" ;
        Object ::= "{" [ Member { "," Member } ] "}" ;
        Member ::= String ":" Value ;
        Array ::= "[" [ Value { "," Value } ] "]" ;
        @lexer String ::= /"[^"]*"/ ;
        @lexer Number ::= /[0-9]+/ ;
        """
        grammar = parse_ebnf(ebnf)
        report = audit_grammar(grammar)

        self.assertTrue(report.is_valid)
        self.assertEqual(len(report.dead_rules), 0)
        self.assertEqual(len(report.dangling_symbols), 0)

        # Stratification: Lexer tokens (String, Number) should be Rank 0
        self.assertIn("String", report.strata_layers[0])
        self.assertIn("Number", report.strata_layers[0])

        # Mutual recursion between Value, Object, Member, Array should form SCC
        scc_rules = [r for c in report.scc_clusters for r in c]
        self.assertIn("Value", scc_rules)
        self.assertIn("Object", scc_rules)
        self.assertIn("Array", scc_rules)


class TestVisualGenerators(unittest.TestCase):
    """Test Mermaid, DOT, Railroad SVG, JSON and HTML visual generators."""

    def setUp(self):
        self.ebnf = r"""
        @entry Document ::= Header { Section } ;
        Header ::= Title [ Author ] ;
        Title ::= "Title:" Text ;
        Author ::= "Author:" Text ;
        Section ::= "Section:" Text ;
        @lexer Text ::= /[^\r\n]+/ ;
        """
        self.grammar = parse_ebnf(self.ebnf)
        self.report = audit_grammar(self.grammar)

    def test_mermaid_dependency_dag(self):
        dag = MermaidGenerator.generate_dependency_dag(self.grammar, self.report)
        self.assertTrue(dag.startswith("graph TD"))
        self.assertIn("Document --> Header", dag)
        self.assertIn("classDef entry", dag)

    def test_mermaid_railroad_state(self):
        state_diag = MermaidGenerator.generate_railroad_state(self.grammar.rules["Header"])
        self.assertTrue(state_diag.startswith("stateDiagram-v2"))
        self.assertIn("Title", state_diag)
        self.assertIn("Author", state_diag)

    def test_mermaid_expression_ast(self):
        ast_dag = MermaidGenerator.generate_expression_ast(self.grammar.rules["Header"])
        self.assertTrue(ast_dag.startswith("graph TD"))
        self.assertIn("Sequence", ast_dag)
        self.assertIn("Optional", ast_dag)

    def test_dot_dependency_dag(self):
        dot = DotGenerator.generate_dependency_dag(self.grammar, self.report)
        self.assertTrue(dot.startswith("digraph EBNF_Dependency_DAG"))
        self.assertIn('"Document" -> "Header";', dot)

    def test_dot_expression_ast(self):
        dot_ast = DotGenerator.generate_expression_ast(self.grammar.rules["Header"])
        self.assertTrue(dot_ast.startswith("digraph AST_Header"))
        self.assertIn("Sequence", dot_ast)

    def test_railroad_svg_generation(self):
        svg_header = RailroadSvgGenerator.generate_rule_svg(self.grammar.rules["Header"])
        self.assertIn("<svg", svg_header)
        self.assertIn("</svg>", svg_header)
        self.assertIn("Title", svg_header)
        self.assertIn("Author", svg_header)
        self.assertIn('class="track-line"', svg_header)

        svg_title = RailroadSvgGenerator.generate_rule_svg(self.grammar.rules["Title"])
        self.assertIn("Title:", svg_title)
        self.assertIn("Text", svg_title)

    def test_json_generator(self):
        g_json = JsonGenerator.generate_grammar_json(self.grammar)
        self.assertIn('"Document"', g_json)
        a_json = JsonGenerator.generate_audit_json(self.report)
        self.assertIn('"is_valid": true', a_json)

    def test_html_viewer_generation(self):
        html_out = HtmlViewerGenerator.generate_html(self.grammar, self.report, self.ebnf)
        self.assertIn("<!DOCTYPE html>", html_out)
        self.assertIn("TANUKI Chronicle EBNF Visualizer", html_out)
        self.assertIn("mermaid.initialize", html_out)
        self.assertIn("Document", html_out)


class TestGrammarFiles(unittest.TestCase):
    """Test all provided sample grammar files."""

    def test_sample_grammars_exist_and_parse(self):
        grammars_dir = os.path.join(os.path.dirname(__file__), "..", "grammars")
        for fname in ["arithmetic.ebnf", "nullable_lr.ebnf", "mutual_lr.ebnf", "dead_and_dangling.ebnf", "json.ebnf", "lyrics.ebnf", "challenge.ebnf"]:
            fpath = os.path.join(grammars_dir, fname)
            self.assertTrue(os.path.exists(fpath), f"File {fpath} must exist")
            with open(fpath, "r", encoding="utf-8") as f:
                content = f.read()
            g = parse_ebnf(content, filename=fname)
            self.assertGreater(len(g.rules), 0)
            rep = audit_grammar(g)
            self.assertIsNotNone(rep)


class TestScaleAndEdgeCases(unittest.TestCase):
    """Test large scale grammars (1,000 rules), deep DAG chains, and edge cases."""

    def test_large_scale_grammar_performance(self):
        rules = []
        for i in range(1000):
            if i == 0:
                rules.append(f'@entry Rule_{i} ::= Rule_{i+1} ;')
            elif i < 999:
                rules.append(f'Rule_{i} ::= Rule_{i+1} | "val_{i}" ;')
            else:
                rules.append(f'Rule_{i} ::= "end" ;')
        large_ebnf = "\n".join(rules)

        g = parse_ebnf(large_ebnf)
        self.assertEqual(len(g.rules), 1000)

        rep = audit_grammar(g)
        self.assertTrue(rep.is_valid)
        self.assertEqual(len(rep.dead_rules), 0)
        self.assertEqual(len(rep.dangling_symbols), 0)
        self.assertEqual(max(rep.strata_layers.keys()), 999)

    def test_multi_nested_nullable_left_recursion(self):
        ebnf = """
        A ::= B C A ;
        B ::= [D] ;
        C ::= [E] ;
        D ::= 'd' ;
        E ::= 'e' ;
        """
        g = parse_ebnf(ebnf)
        rep = audit_grammar(g)
        self.assertFalse(rep.is_valid)
        codes = [d.code for d in rep.diagnostics]
        self.assertIn("E002_NULLABLE_LEFT_RECURSION", codes)

    def test_isolated_dead_recursive_island(self):
        ebnf = """
        @entry Main ::= 'entry' ;
        IslandA ::= IslandB ;
        IslandB ::= IslandA | 'dead' ;
        """
        g = parse_ebnf(ebnf)
        rep = audit_grammar(g)
        self.assertIn("IslandA", rep.dead_rules)
        self.assertIn("IslandB", rep.dead_rules)
        self.assertEqual(len(rep.scc_clusters), 1)
        self.assertEqual(sorted(rep.scc_clusters[0]), ["IslandA", "IslandB"])


if __name__ == "__main__":
    unittest.main()
