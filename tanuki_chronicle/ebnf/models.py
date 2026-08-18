"""
EBNF Graph Visualization and Static Grammar Audit Models (v0.1)

Provides runtime data structures, Pydantic validation, and AST / IR representations
for EBNF grammar definitions, static audit diagnostics, and graph visualization models.
"""

from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Union
from pydantic import BaseModel, Field, ConfigDict


class EBNFNodeType(str, Enum):
    GRAMMAR = "Grammar"
    RULE = "Rule"
    CHOICE = "Choice"
    SEQUENCE = "Sequence"
    OPTIONAL = "Optional"
    REPETITION = "Repetition"
    GROUP = "Group"
    TERMINAL = "Terminal"
    NON_TERMINAL = "NonTerminal"
    REGEX = "Regex"
    EXCEPTION = "Exception"


class DiagnosticSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class SourceSpan(BaseModel):
    start_line: int = Field(..., description="1-based start line")
    start_col: int = Field(..., description="1-based start column")
    end_line: int = Field(..., description="1-based end line")
    end_col: int = Field(..., description="1-based end column")

    def __str__(self) -> str:
        return f"{self.start_line}:{self.start_col}-{self.end_line}:{self.end_col}"


class BaseExpression(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_type: EBNFNodeType = Field(..., alias="type")
    span: Optional[SourceSpan] = None
    nullable: Optional[bool] = None
    first_set: Optional[List[str]] = None


class TerminalExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.TERMINAL, alias="type")
    value: str
    is_regex: bool = False


class NonTerminalExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.NON_TERMINAL, alias="type")
    rule_name: str


class RegexExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.REGEX, alias="type")
    pattern: str


class SequenceExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.SEQUENCE, alias="type")
    elements: List[EBNFExpression] = Field(default_factory=list)


class ChoiceExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.CHOICE, alias="type")
    alternatives: List[EBNFExpression] = Field(default_factory=list)


class OptionalExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.OPTIONAL, alias="type")
    element: EBNFExpression


class RepetitionExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.REPETITION, alias="type")
    element: EBNFExpression
    min_occurs: int = 0
    max_occurs: Optional[int] = None


class GroupExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.GROUP, alias="type")
    element: EBNFExpression


class ExceptionExpr(BaseExpression):
    node_type: EBNFNodeType = Field(default=EBNFNodeType.EXCEPTION, alias="type")
    base: EBNFExpression
    except_expr: EBNFExpression = Field(..., alias="except")


EBNFExpression = Union[
    TerminalExpr,
    NonTerminalExpr,
    RegexExpr,
    SequenceExpr,
    ChoiceExpr,
    OptionalExpr,
    RepetitionExpr,
    GroupExpr,
    ExceptionExpr,
]

SequenceExpr.model_rebuild()
ChoiceExpr.model_rebuild()
OptionalExpr.model_rebuild()
RepetitionExpr.model_rebuild()
GroupExpr.model_rebuild()
ExceptionExpr.model_rebuild()


class EBNFRule(BaseModel):
    name: str
    expression: EBNFExpression
    annotations: List[str] = Field(default_factory=list)
    doc_comment: Optional[str] = None
    span: Optional[SourceSpan] = None
    is_entry: bool = False
    is_lexer: bool = False

    def get_referenced_symbols(self) -> Set[str]:
        """Collect all non-terminal rule names referenced in this rule's expression."""
        symbols: Set[str] = set()

        def _traverse(expr: EBNFExpression) -> None:
            if isinstance(expr, NonTerminalExpr):
                symbols.add(expr.rule_name)
            elif isinstance(expr, SequenceExpr):
                for el in expr.elements:
                    _traverse(el)
            elif isinstance(expr, ChoiceExpr):
                for alt in expr.alternatives:
                    _traverse(alt)
            elif isinstance(expr, (OptionalExpr, RepetitionExpr, GroupExpr)):
                _traverse(expr.element)
            elif isinstance(expr, ExceptionExpr):
                _traverse(expr.base)
                _traverse(expr.except_expr)

        _traverse(self.expression)
        return symbols


class EBNFGrammar(BaseModel):
    title: Optional[str] = None
    rules: Dict[str, EBNFRule] = Field(default_factory=dict)
    entry_rule: Optional[str] = None
    directives: Dict[str, Any] = Field(default_factory=dict)

    def get_entry_rule_name(self) -> Optional[str]:
        if self.entry_rule and self.entry_rule in self.rules:
            return self.entry_rule
        # Search annotations
        for name, rule in self.rules.items():
            if rule.is_entry or "@entry" in rule.annotations:
                return name
        # Default to first rule if any
        if self.rules:
            return next(iter(self.rules.keys()))
        return None


class GrammarDiagnostic(BaseModel):
    code: str
    severity: DiagnosticSeverity
    rule_name: str
    message: str
    cycle_path: Optional[List[str]] = None
    span: Optional[SourceSpan] = None
    suggested_fix: Optional[str] = None


class GrammarAuditReport(BaseModel):
    is_valid: bool
    rules_count: int
    entry_rule: Optional[str] = None
    diagnostics: List[GrammarDiagnostic] = Field(default_factory=list)
    scc_clusters: List[List[str]] = Field(default_factory=list)
    strata_layers: Dict[int, List[str]] = Field(default_factory=dict)
    dead_rules: List[str] = Field(default_factory=list)
    dangling_symbols: List[str] = Field(default_factory=list)
