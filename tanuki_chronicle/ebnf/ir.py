"""
Railroad Block Intermediate Representation (IR)

Converts EBNF AST expressions into composable algebraic layout blocks
for deterministic $O(N)$ geometry calculation and SVG / Mermaid rendering.
"""

from __future__ import annotations
from enum import Enum, auto
from typing import List, Optional, Union

from .models import (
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
)


class BlockType(Enum):
    TERMINAL = auto()
    NON_TERMINAL = auto()
    REGEX = auto()
    SEQUENCE = auto()
    CHOICE = auto()
    OPTIONAL = auto()
    LOOP = auto()
    GROUP = auto()


class RailroadBlock:
    """Algebraic block representation for railroad diagram layout."""

    def __init__(
        self,
        block_type: BlockType,
        text: str = "",
        children: Optional[List[RailroadBlock]] = None,
        is_regex: bool = False,
        min_occurs: int = 0,
    ):
        self.block_type = block_type
        self.text = text
        self.children: List[RailroadBlock] = children or []
        self.is_regex = is_regex
        self.min_occurs = min_occurs

        # Layout dimensions
        self.width: float = 0.0
        self.height: float = 0.0
        self.inlet_y: float = 0.0
        self.outlet_y: float = 0.0
        self.x: float = 0.0
        self.y: float = 0.0

        self.compute_dimensions()

    def compute_dimensions(self) -> None:
        """Compute bounding box and connection ports recursively."""
        char_w = 8.0
        box_h = 32.0
        h_pad = 20.0
        v_gap = 14.0
        track_gap = 16.0

        if self.block_type in (BlockType.TERMINAL, BlockType.NON_TERMINAL, BlockType.REGEX):
            txt_len = max(len(self.text), 1)
            self.width = max(40.0, txt_len * char_w + h_pad * 2)
            self.height = box_h
            self.inlet_y = box_h / 2.0
            self.outlet_y = box_h / 2.0

        elif self.block_type == BlockType.SEQUENCE:
            if not self.children:
                self.width = 20.0
                self.height = box_h
                self.inlet_y = box_h / 2.0
                self.outlet_y = box_h / 2.0
            else:
                total_w = 0.0
                max_h = 0.0
                for i, child in enumerate(self.children):
                    child.compute_dimensions()
                    total_w += child.width
                    if i > 0:
                        total_w += track_gap
                    max_h = max(max_h, child.height)
                self.width = total_w
                self.height = max_h
                self.inlet_y = self.children[0].inlet_y if self.children else box_h / 2.0
                self.outlet_y = self.children[-1].outlet_y if self.children else box_h / 2.0

        elif self.block_type == BlockType.CHOICE:
            if not self.children:
                self.width = 40.0
                self.height = box_h
                self.inlet_y = box_h / 2.0
                self.outlet_y = box_h / 2.0
            else:
                max_child_w = 0.0
                total_h = 0.0
                for i, child in enumerate(self.children):
                    child.compute_dimensions()
                    max_child_w = max(max_child_w, child.width)
                    total_h += child.height
                    if i > 0:
                        total_h += v_gap
                # Choice has entry/exit curves on left & right
                curve_w = 20.0
                self.width = max_child_w + curve_w * 2
                self.height = total_h
                self.inlet_y = self.children[0].inlet_y
                self.outlet_y = self.children[0].outlet_y

        elif self.block_type == BlockType.OPTIONAL:
            if self.children:
                child = self.children[0]
                child.compute_dimensions()
                curve_w = 20.0
                bypass_h = 24.0
                self.width = child.width + curve_w * 2
                self.height = child.height + bypass_h
                self.inlet_y = bypass_h / 2.0
                self.outlet_y = bypass_h / 2.0
            else:
                self.width = 40.0
                self.height = box_h
                self.inlet_y = box_h / 2.0
                self.outlet_y = box_h / 2.0

        elif self.block_type == BlockType.LOOP:
            if self.children:
                child = self.children[0]
                child.compute_dimensions()
                curve_w = 20.0
                loop_h = 20.0
                self.width = child.width + curve_w * 2
                self.height = child.height + loop_h
                self.inlet_y = child.inlet_y
                self.outlet_y = child.outlet_y
            else:
                self.width = 40.0
                self.height = box_h
                self.inlet_y = box_h / 2.0
                self.outlet_y = box_h / 2.0

        elif self.block_type == BlockType.GROUP:
            if self.children:
                child = self.children[0]
                child.compute_dimensions()
                pad = 8.0
                self.width = child.width + pad * 2
                self.height = child.height + pad * 2
                self.inlet_y = child.inlet_y + pad
                self.outlet_y = child.outlet_y + pad


def ast_to_railroad_block(expr: EBNFExpression) -> RailroadBlock:
    """Convert an EBNF AST expression into a composable RailroadBlock hierarchy."""
    if isinstance(expr, TerminalExpr):
        return RailroadBlock(BlockType.TERMINAL, text=expr.value, is_regex=expr.is_regex)

    if isinstance(expr, NonTerminalExpr):
        return RailroadBlock(BlockType.NON_TERMINAL, text=expr.rule_name)

    if isinstance(expr, RegexExpr):
        return RailroadBlock(BlockType.REGEX, text=f"/{expr.pattern}/", is_regex=True)

    if isinstance(expr, SequenceExpr):
        children = [ast_to_railroad_block(el) for el in expr.elements]
        # Flatten nested sequences
        flat_children: List[RailroadBlock] = []
        for c in children:
            if c.block_type == BlockType.SEQUENCE:
                flat_children.extend(c.children)
            else:
                flat_children.append(c)
        return RailroadBlock(BlockType.SEQUENCE, children=flat_children)

    if isinstance(expr, ChoiceExpr):
        children = [ast_to_railroad_block(alt) for alt in expr.alternatives]
        flat_children = []
        for c in children:
            if c.block_type == BlockType.CHOICE:
                flat_children.extend(c.children)
            else:
                flat_children.append(c)
        return RailroadBlock(BlockType.CHOICE, children=flat_children)

    if isinstance(expr, OptionalExpr):
        child = ast_to_railroad_block(expr.element)
        return RailroadBlock(BlockType.OPTIONAL, children=[child])

    if isinstance(expr, RepetitionExpr):
        child = ast_to_railroad_block(expr.element)
        if expr.min_occurs == 0:
            # { A } is Optional(Loop(A)) or Loop with bypass
            return RailroadBlock(BlockType.LOOP, children=[child], min_occurs=0)
        else:
            return RailroadBlock(BlockType.LOOP, children=[child], min_occurs=expr.min_occurs)

    if isinstance(expr, GroupExpr):
        child = ast_to_railroad_block(expr.element)
        return child

    if isinstance(expr, ExceptionExpr):
        base_block = ast_to_railroad_block(expr.base)
        except_block = ast_to_railroad_block(expr.except_expr)
        return RailroadBlock(
            BlockType.SEQUENCE,
            children=[
                base_block,
                RailroadBlock(BlockType.TERMINAL, text=f"-({except_block.text or '...'})"),
            ],
        )

    return RailroadBlock(BlockType.TERMINAL, text="<?>")
