"""
TANUKI Chronicle - EBNF Parser, Static Grammar Auditor & Multi-Projection Graph Generator (v0.1)

Provides:
- AST Models and IR representations for EBNF grammar definitions
- High performance lexer and parser
- 5-Pass static grammar auditor (Left-Recursion, Dead Rules, Dangling Symbols, SCC Stratification)
- Multi-projection generators (Mermaid, Graphviz DOT, Railroad SVG, JSON, Interactive HTML Workbench)
"""

from .models import (
    EBNFNodeType,
    DiagnosticSeverity,
    SourceSpan,
    BaseExpression,
    TerminalExpr,
    NonTerminalExpr,
    RegexExpr,
    SequenceExpr,
    ChoiceExpr,
    OptionalExpr,
    RepetitionExpr,
    GroupExpr,
    ExceptionExpr,
    EBNFExpression,
    EBNFRule,
    EBNFGrammar,
    GrammarDiagnostic,
    GrammarAuditReport,
)
from .parser import EBNFParser, ParseError, parse_ebnf
from .auditor import GrammarAuditor, audit_grammar
from .ir import RailroadBlock, BlockType, ast_to_railroad_block
from .generators import (
    MermaidGenerator,
    DotGenerator,
    RailroadSvgGenerator,
    RailroadSvgRenderer,
    JsonGenerator,
    HtmlViewerGenerator,
)

__all__ = [
    "EBNFNodeType",
    "DiagnosticSeverity",
    "SourceSpan",
    "BaseExpression",
    "TerminalExpr",
    "NonTerminalExpr",
    "RegexExpr",
    "SequenceExpr",
    "ChoiceExpr",
    "OptionalExpr",
    "RepetitionExpr",
    "GroupExpr",
    "ExceptionExpr",
    "EBNFExpression",
    "EBNFRule",
    "EBNFGrammar",
    "GrammarDiagnostic",
    "GrammarAuditReport",
    "EBNFParser",
    "ParseError",
    "parse_ebnf",
    "GrammarAuditor",
    "audit_grammar",
    "RailroadBlock",
    "BlockType",
    "ast_to_railroad_block",
    "MermaidGenerator",
    "DotGenerator",
    "RailroadSvgGenerator",
    "RailroadSvgRenderer",
    "JsonGenerator",
    "HtmlViewerGenerator",
]
