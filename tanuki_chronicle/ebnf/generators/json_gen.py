"""
JSON AST and Audit Report Serializer for EBNF Grammars
"""

from __future__ import annotations
import json
from typing import Any, Dict

from ..models import EBNFGrammar, GrammarAuditReport


class JsonGenerator:
    """Serializes EBNFGrammar and GrammarAuditReport to formatted JSON strings."""

    @staticmethod
    def generate_grammar_json(grammar: EBNFGrammar, indent: int = 2) -> str:
        """Serialize an EBNFGrammar AST model to JSON."""
        return grammar.model_dump_json(indent=indent, by_alias=True, exclude_none=True)

    @staticmethod
    def generate_audit_json(report: GrammarAuditReport, indent: int = 2) -> str:
        """Serialize a GrammarAuditReport to JSON."""
        return report.model_dump_json(indent=indent, by_alias=True, exclude_none=True)
