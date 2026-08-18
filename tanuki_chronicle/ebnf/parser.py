"""
EBNF Lexer and Recursive-Descent Parser

Parses ISO/IEC 14977 and W3C style EBNF grammar files into EBNFGrammar AST models
with full source span tracking and informative diagnostic error reporting.
"""

from __future__ import annotations
from enum import Enum, auto
import re
from typing import List, Optional, Tuple, Dict, Any

from .models import (
    SourceSpan,
    EBNFNodeType,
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
    EBNFRule,
    EBNFGrammar,
)


class TokenType(Enum):
    IDENTIFIER = auto()
    STRING = auto()
    REGEX = auto()
    NUMBER = auto()
    EQUALS = auto()         # =
    COLON_EQUALS = auto()   # ::=
    SEMICOLON = auto()      # ;
    DOT = auto()            # .
    PIPE = auto()           # |
    COMMA = auto()          # ,
    MINUS = auto()          # -
    QUESTION = auto()       # ?
    STAR = auto()           # *
    PLUS = auto()           # +
    LPAREN = auto()         # (
    RPAREN = auto()         # )
    LBRACKET = auto()       # [
    RBRACKET = auto()       # ]
    LBRACE = auto()         # {
    RBRACE = auto()         # }
    AT = auto()             # @
    EOF = auto()


class Token:
    __slots__ = ("type", "value", "span", "doc_comment")

    def __init__(
        self,
        token_type: TokenType,
        value: str,
        span: SourceSpan,
        doc_comment: Optional[str] = None,
    ):
        self.type = token_type
        self.value = value
        self.span = span
        self.doc_comment = doc_comment

    def __repr__(self) -> str:
        return f"Token({self.type.name}, {self.value!r}, {self.span})"


class ParseError(Exception):
    def __init__(self, message: str, span: Optional[SourceSpan] = None, filename: Optional[str] = None):
        loc = f"{filename or '<input>'}:{span.start_line}:{span.start_col}" if span else "<unknown>"
        super().__init__(f"ParseError at {loc}: {message}")
        self.message = message
        self.span = span
        self.filename = filename


class Lexer:
    """Tokenizer for EBNF grammar text."""

    def __init__(self, text: str, filename: Optional[str] = None):
        self.text = text
        self.filename = filename
        self.pos = 0
        self.line = 1
        self.col = 1
        self.length = len(text)
        self.last_doc_comment: Optional[str] = None

    def _peek(self, offset: int = 0) -> str:
        idx = self.pos + offset
        if idx < self.length:
            return self.text[idx]
        return ""

    def _advance(self) -> str:
        if self.pos >= self.length:
            return ""
        ch = self.text[self.pos]
        self.pos += 1
        if ch == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def _skip_whitespace_and_comments(self) -> Optional[str]:
        """Skip whitespace and comments. If comments precede a token, return accumulated doc comments."""
        accumulated_comments: List[str] = []
        while self.pos < self.length:
            ch = self._peek()

            if ch in " \t\r\n":
                self._advance()
                continue

            # Check (* ISO-style comment *)
            if ch == "(" and self._peek(1) == "*":
                comment = self._lex_iso_comment()
                accumulated_comments.append(comment)
                continue

            # Check /* C-style comment */
            if ch == "/" and self._peek(1) == "*":
                comment = self._lex_c_comment()
                accumulated_comments.append(comment)
                continue

            # Check // single line comment
            if ch == "/" and self._peek(1) == "/":
                comment = self._lex_line_comment("//")
                accumulated_comments.append(comment)
                continue

            # Check # single line comment
            if ch == "#":
                comment = self._lex_line_comment("#")
                accumulated_comments.append(comment)
                continue

            break

        if accumulated_comments:
            return "\n".join(accumulated_comments).strip()
        return None

    def _lex_iso_comment(self) -> str:
        start_line, start_col = self.line, self.col
        self._advance()  # (
        self._advance()  # *
        depth = 1
        comment_chars: List[str] = []
        while self.pos < self.length and depth > 0:
            if self._peek() == "(" and self._peek(1) == "*":
                self._advance()
                self._advance()
                depth += 1
                comment_chars.append("(*")
            elif self._peek() == "*" and self._peek(1) == ")":
                self._advance()
                self._advance()
                depth -= 1
                if depth > 0:
                    comment_chars.append("*)")
            else:
                comment_chars.append(self._advance())

        if depth > 0:
            raise ParseError("Unterminated (* ... *) comment", SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col), self.filename)
        return "".join(comment_chars).strip()

    def _lex_c_comment(self) -> str:
        start_line, start_col = self.line, self.col
        self._advance()  # /
        self._advance()  # *
        comment_chars: List[str] = []
        while self.pos < self.length:
            if self._peek() == "*" and self._peek(1) == "/":
                self._advance()
                self._advance()
                return "".join(comment_chars).strip()
            comment_chars.append(self._advance())
        raise ParseError("Unterminated /* ... */ comment", SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col), self.filename)

    def _lex_line_comment(self, prefix: str) -> str:
        for _ in prefix:
            self._advance()
        comment_chars: List[str] = []
        while self.pos < self.length and self._peek() != "\n":
            comment_chars.append(self._advance())
        return "".join(comment_chars).strip()

    def next_token(self) -> Token:
        doc = self._skip_whitespace_and_comments()

        if self.pos >= self.length:
            span = SourceSpan(start_line=self.line, start_col=self.col, end_line=self.line, end_col=self.col)
            return Token(TokenType.EOF, "", span, doc)

        start_line, start_col = self.line, self.col
        ch = self._peek()

        # Identifier: [a-zA-Z_][a-zA-Z0-9_-]*
        if ch.isalpha() or ch == "_":
            ident_chars: List[str] = [self._advance()]
            while self.pos < self.length:
                nxt = self._peek()
                if nxt.isalnum() or nxt in ("_", "-"):
                    # Avoid consuming '-' if it's an exception operator (e.g. `A - B`)
                    if nxt == "-" and not (self.pos + 1 < self.length and (self.text[self.pos + 1].isalnum() or self.text[self.pos + 1] == "_")):
                        break
                    ident_chars.append(self._advance())
                else:
                    break
            val = "".join(ident_chars)
            span = SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col)
            return Token(TokenType.IDENTIFIER, val, span, doc)

        # Number: [0-9]+
        if ch.isdigit():
            num_chars: List[str] = []
            while self.pos < self.length and self._peek().isdigit():
                num_chars.append(self._advance())
            val = "".join(num_chars)
            span = SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col)
            return Token(TokenType.NUMBER, val, span, doc)

        # String literal: "..." or '...'
        if ch in ('"', "'"):
            quote = self._advance()
            str_chars: List[str] = []
            while self.pos < self.length:
                curr = self._peek()
                if curr == quote:
                    self._advance()
                    span = SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col)
                    return Token(TokenType.STRING, "".join(str_chars), span, doc)
                if curr == "\\":
                    self._advance()
                    esc = self._advance()
                    if esc == "n":
                        str_chars.append("\n")
                    elif esc == "t":
                        str_chars.append("\t")
                    elif esc == "r":
                        str_chars.append("\r")
                    elif esc == "\\":
                        str_chars.append("\\")
                    elif esc == quote:
                        str_chars.append(quote)
                    else:
                        str_chars.append(esc)
                elif curr == "\n":
                    raise ParseError("Unterminated string literal on newline", SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col), self.filename)
                else:
                    str_chars.append(self._advance())
            raise ParseError("Unterminated string literal at EOF", SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col), self.filename)

        # Regex literal: /.../
        if ch == "/":
            self._advance()
            reg_chars: List[str] = []
            while self.pos < self.length:
                curr = self._peek()
                if curr == "/":
                    self._advance()
                    span = SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col)
                    return Token(TokenType.REGEX, "".join(reg_chars), span, doc)
                if curr == "\\":
                    reg_chars.append(self._advance())
                    if self.pos < self.length:
                        reg_chars.append(self._advance())
                elif curr == "\n":
                    raise ParseError("Unterminated regex literal on newline", SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col), self.filename)
                else:
                    reg_chars.append(self._advance())
            raise ParseError("Unterminated regex literal at EOF", SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col), self.filename)

        # Multi-character symbols: ::=
        if ch == ":" and self._peek(1) == ":" and self._peek(2) == "=":
            self._advance()
            self._advance()
            self._advance()
            span = SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col)
            return Token(TokenType.COLON_EQUALS, "::=", span, doc)

        # Single character symbols
        single_chars = {
            "=": TokenType.EQUALS,
            ";": TokenType.SEMICOLON,
            ".": TokenType.DOT,
            "|": TokenType.PIPE,
            ",": TokenType.COMMA,
            "-": TokenType.MINUS,
            "?": TokenType.QUESTION,
            "*": TokenType.STAR,
            "+": TokenType.PLUS,
            "(": TokenType.LPAREN,
            ")": TokenType.RPAREN,
            "[": TokenType.LBRACKET,
            "]": TokenType.RBRACKET,
            "{": TokenType.LBRACE,
            "}": TokenType.RBRACE,
            "@": TokenType.AT,
        }

        if ch in single_chars:
            val = self._advance()
            span = SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col)
            return Token(single_chars[ch], val, span, doc)

        # Unknown character
        unknown = self._advance()
        span = SourceSpan(start_line=start_line, start_col=start_col, end_line=self.line, end_col=self.col)
        raise ParseError(f"Unexpected character {unknown!r}", span, self.filename)


class EBNFParser:
    """Recursive-descent parser constructing an EBNFGrammar AST."""

    def __init__(self, text: str, filename: Optional[str] = None):
        self.lexer = Lexer(text, filename)
        self.filename = filename
        self.current_token: Token = self.lexer.next_token()

    def _peek_type(self) -> TokenType:
        return self.current_token.type

    def _consume(self, expected_type: Optional[TokenType] = None) -> Token:
        tok = self.current_token
        if expected_type and tok.type != expected_type:
            raise ParseError(
                f"Expected token {expected_type.name}, got {tok.type.name} ({tok.value!r})",
                tok.span,
                self.filename,
            )
        self.current_token = self.lexer.next_token()
        return tok

    def parse_grammar(self) -> EBNFGrammar:
        grammar = EBNFGrammar()
        pending_annotations: List[str] = []

        while self._peek_type() != TokenType.EOF:
            if self._peek_type() == TokenType.AT:
                at_tok = self._consume(TokenType.AT)
                ident_tok = self._consume(TokenType.IDENTIFIER)
                dir_name = ident_tok.value
                args: List[str] = []

                if self._peek_type() == TokenType.LPAREN:
                    self._consume(TokenType.LPAREN)
                    while self._peek_type() != TokenType.RPAREN and self._peek_type() != TokenType.EOF:
                        arg_tok = self._consume()
                        args.append(arg_tok.value)
                        if self._peek_type() == TokenType.COMMA:
                            self._consume(TokenType.COMMA)
                    self._consume(TokenType.RPAREN)

                if self._peek_type() == TokenType.SEMICOLON:
                    # Top-level directive: @title("..."); or @entry;
                    self._consume(TokenType.SEMICOLON)
                    val = args[0] if len(args) == 1 else (args if args else True)
                    grammar.directives[dir_name] = val
                    if dir_name == "title" and args:
                        grammar.title = args[0]
                    elif dir_name == "entry" and args:
                        grammar.entry_rule = args[0]
                    elif dir_name == "entry" and not args:
                        # @entry; alone can apply to next rule
                        pending_annotations.append("@entry")
                    continue
                else:
                    # Rule annotation e.g. `@entry` or `@lexer` preceding rule
                    ann_str = f"@{dir_name}" + (f"({','.join(args)})" if args else "")
                    pending_annotations.append(ann_str)
                    continue

            elif self._peek_type() == TokenType.IDENTIFIER:
                rule = self._parse_rule(annotations=pending_annotations)
                pending_annotations = []
                grammar.rules[rule.name] = rule
            elif self._peek_type() in (TokenType.SEMICOLON, TokenType.DOT):
                self._consume()
            else:
                raise ParseError(
                    f"Unexpected token at top level: {self.current_token.type.name} ({self.current_token.value!r})",
                    self.current_token.span,
                    self.filename,
                )

        if "title" in grammar.directives and not grammar.title:
            grammar.title = str(grammar.directives["title"])
        if "entry" in grammar.directives and not grammar.entry_rule:
            grammar.entry_rule = str(grammar.directives["entry"])

        return grammar

    def _parse_rule(self, annotations: Optional[List[str]] = None) -> EBNFRule:
        annotations = annotations or []
        doc_comment = self.current_token.doc_comment
        ident_tok = self._consume(TokenType.IDENTIFIER)
        rule_name = ident_tok.value
        start_span = ident_tok.span

        # Expect '=' or '::='
        if self._peek_type() in (TokenType.EQUALS, TokenType.COLON_EQUALS):
            self._consume()
        else:
            raise ParseError(
                f"Expected '=' or '::=' in rule definition of '{rule_name}', got {self.current_token.value!r}",
                self.current_token.span,
                self.filename,
            )

        expr = self._parse_expression()

        # Optional terminator: ';' or '.'
        end_span = expr.span or start_span
        if self._peek_type() in (TokenType.SEMICOLON, TokenType.DOT):
            term_tok = self._consume()
            end_span = term_tok.span

        rule_span = SourceSpan(
            start_line=start_span.start_line,
            start_col=start_span.start_col,
            end_line=end_span.end_line,
            end_col=end_span.end_col,
        )

        is_entry = any(a.startswith("@entry") for a in annotations)
        is_lexer = any(a.startswith("@lexer") for a in annotations) or (rule_name.isupper() and not is_entry)

        return EBNFRule(
            name=rule_name,
            expression=expr,
            annotations=annotations,
            doc_comment=doc_comment,
            span=rule_span,
            is_entry=is_entry,
            is_lexer=is_lexer,
        )

    def _parse_expression(self) -> EBNFExpression:
        return self._parse_choice()

    def _parse_choice(self) -> EBNFExpression:
        start_span = self.current_token.span
        seq = self._parse_sequence()

        if self._peek_type() != TokenType.PIPE:
            return seq

        alternatives: List[EBNFExpression] = [seq]
        while self._peek_type() == TokenType.PIPE:
            self._consume(TokenType.PIPE)
            alternatives.append(self._parse_sequence())

        end_span = alternatives[-1].span or start_span
        span = SourceSpan(
            start_line=start_span.start_line,
            start_col=start_span.start_col,
            end_line=end_span.end_line,
            end_col=end_span.end_col,
        )
        return ChoiceExpr(type=EBNFNodeType.CHOICE, alternatives=alternatives, span=span)

    def _parse_sequence(self) -> EBNFExpression:
        start_span = self.current_token.span
        elements: List[EBNFExpression] = [self._parse_factor()]

        while True:
            # Explicit comma separator
            if self._peek_type() == TokenType.COMMA:
                self._consume(TokenType.COMMA)
                elements.append(self._parse_factor())
                continue

            # Implicit sequence (next token starts a new factor)
            if self._can_start_factor():
                elements.append(self._parse_factor())
                continue

            break

        if len(elements) == 1:
            return elements[0]

        end_span = elements[-1].span or start_span
        span = SourceSpan(
            start_line=start_span.start_line,
            start_col=start_span.start_col,
            end_line=end_span.end_line,
            end_col=end_span.end_col,
        )
        return SequenceExpr(type=EBNFNodeType.SEQUENCE, elements=elements, span=span)

    def _can_start_factor(self) -> bool:
        return self._peek_type() in (
            TokenType.IDENTIFIER,
            TokenType.STRING,
            TokenType.REGEX,
            TokenType.NUMBER,
            TokenType.LPAREN,
            TokenType.LBRACKET,
            TokenType.LBRACE,
        )

    def _parse_factor(self) -> EBNFExpression:
        start_span = self.current_token.span

        # Repetition prefix: Number * Primary
        prefix_count: Optional[int] = None
        if self._peek_type() == TokenType.NUMBER:
            num_tok = self._consume(TokenType.NUMBER)
            prefix_count = int(num_tok.value)
            self._consume(TokenType.STAR)

        primary = self._parse_primary()

        # Repetition suffix: ?, *, +
        while self._peek_type() in (TokenType.QUESTION, TokenType.STAR, TokenType.PLUS):
            suffix_tok = self._consume()
            s_span = SourceSpan(
                start_line=start_span.start_line,
                start_col=start_span.start_col,
                end_line=suffix_tok.span.end_line,
                end_col=suffix_tok.span.end_col,
            )
            if suffix_tok.type == TokenType.QUESTION:
                primary = OptionalExpr(type=EBNFNodeType.OPTIONAL, element=primary, span=s_span)
            elif suffix_tok.type == TokenType.STAR:
                primary = RepetitionExpr(type=EBNFNodeType.REPETITION, element=primary, min_occurs=0, span=s_span)
            elif suffix_tok.type == TokenType.PLUS:
                primary = RepetitionExpr(type=EBNFNodeType.REPETITION, element=primary, min_occurs=1, span=s_span)

        # Prefix wrapping
        if prefix_count is not None:
            span = SourceSpan(
                start_line=start_span.start_line,
                start_col=start_span.start_col,
                end_line=primary.span.end_line if primary.span else start_span.end_line,
                end_col=primary.span.end_col if primary.span else start_span.end_col,
            )
            primary = RepetitionExpr(
                type=EBNFNodeType.REPETITION,
                element=primary,
                min_occurs=prefix_count,
                max_occurs=prefix_count,
                span=span,
            )

        # Exception / Difference: `Factor - Primary`
        if self._peek_type() == TokenType.MINUS:
            minus_tok = self._consume(TokenType.MINUS)
            except_target = self._parse_primary()
            span = SourceSpan(
                start_line=start_span.start_line,
                start_col=start_span.start_col,
                end_line=except_target.span.end_line if except_target.span else minus_tok.span.end_line,
                end_col=except_target.span.end_col if except_target.span else minus_tok.span.end_col,
            )
            primary = ExceptionExpr(
                type=EBNFNodeType.EXCEPTION,
                base=primary,
                except_expr=except_target,
                span=span,
            )

        return primary

    def _parse_primary(self) -> EBNFExpression:
        tok = self.current_token

        if tok.type == TokenType.IDENTIFIER:
            self._consume(TokenType.IDENTIFIER)
            return NonTerminalExpr(
                type=EBNFNodeType.NON_TERMINAL,
                rule_name=tok.value,
                span=tok.span,
            )

        if tok.type == TokenType.STRING:
            self._consume(TokenType.STRING)
            return TerminalExpr(
                type=EBNFNodeType.TERMINAL,
                value=tok.value,
                is_regex=False,
                span=tok.span,
            )

        if tok.type == TokenType.REGEX:
            self._consume(TokenType.REGEX)
            return RegexExpr(
                type=EBNFNodeType.REGEX,
                pattern=tok.value,
                span=tok.span,
            )

        # Optional: [ ... ]
        if tok.type == TokenType.LBRACKET:
            start_span = tok.span
            self._consume(TokenType.LBRACKET)
            inner = self._parse_expression()
            r_tok = self._consume(TokenType.RBRACKET)
            span = SourceSpan(
                start_line=start_span.start_line,
                start_col=start_span.start_col,
                end_line=r_tok.span.end_line,
                end_col=r_tok.span.end_col,
            )
            return OptionalExpr(type=EBNFNodeType.OPTIONAL, element=inner, span=span)

        # Repetition: { ... }
        if tok.type == TokenType.LBRACE:
            start_span = tok.span
            self._consume(TokenType.LBRACE)
            inner = self._parse_expression()
            r_tok = self._consume(TokenType.RBRACE)
            span = SourceSpan(
                start_line=start_span.start_line,
                start_col=start_span.start_col,
                end_line=r_tok.span.end_line,
                end_col=r_tok.span.end_col,
            )
            return RepetitionExpr(
                type=EBNFNodeType.REPETITION,
                element=inner,
                min_occurs=0,
                span=span,
            )

        # Group: ( ... )
        if tok.type == TokenType.LPAREN:
            start_span = tok.span
            self._consume(TokenType.LPAREN)
            inner = self._parse_expression()
            r_tok = self._consume(TokenType.RPAREN)
            span = SourceSpan(
                start_line=start_span.start_line,
                start_col=start_span.start_col,
                end_line=r_tok.span.end_line,
                end_col=r_tok.span.end_col,
            )
            return GroupExpr(type=EBNFNodeType.GROUP, element=inner, span=span)

        raise ParseError(
            f"Expected primary expression (identifier, string, regex, '(', '[', or '{{'), got {tok.type.name} ({tok.value!r})",
            tok.span,
            self.filename,
        )


def parse_ebnf(text: str, filename: Optional[str] = None) -> EBNFGrammar:
    """Parse EBNF grammar text into an EBNFGrammar AST model."""
    parser = EBNFParser(text, filename)
    return parser.parse_grammar()
