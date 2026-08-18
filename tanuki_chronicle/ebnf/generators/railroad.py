"""
Standalone Pure-Python Railroad SVG Diagram Generator

Renders composable RailroadBlock IR trees into clean, modern, responsive SVG railroad diagrams
with zero external runtime dependencies.
"""

from __future__ import annotations
import html
from typing import List, Tuple, Optional

from ..models import EBNFRule, EBNFExpression, EBNFGrammar
from ..ir import RailroadBlock, BlockType, ast_to_railroad_block


class RailroadSvgRenderer:
    """Renders a RailroadBlock tree into SVG paths and elements."""

    def __init__(
        self,
        block: RailroadBlock,
        rule_name: Optional[str] = None,
        padding_x: float = 30.0,
        padding_y: float = 24.0,
        theme: str = "light",
    ):
        self.root_block = block
        self.rule_name = rule_name
        self.padding_x = padding_x
        self.padding_y = padding_y
        self.theme = theme

        self.elements: List[str] = []
        self.track_paths: List[str] = []
        self.r = 8.0  # Arc corner radius

    def render(self) -> str:
        self.elements.clear()
        self.track_paths.clear()

        # Layout coordinates
        start_x = self.padding_x + 20.0
        start_y = self.padding_y

        block_w, block_h = self._layout_block(self.root_block, start_x, start_y)

        inlet_y = start_y + self.root_block.inlet_y
        outlet_y = start_y + self.root_block.outlet_y

        # Draw Entry Marker (Line + Filled Bullet)
        entry_start_x = self.padding_x
        self.track_paths.append(f"M {entry_start_x} {inlet_y} L {start_x} {inlet_y}")
        self.elements.append(
            f'<circle cx="{entry_start_x + 4}" cy="{inlet_y}" r="4" class="bullet-marker" />'
        )

        # Draw the Block Hierarchy
        self._draw_block(self.root_block)

        # Draw Exit Marker
        exit_end_x = start_x + self.root_block.width + 20.0
        end_block_x = start_x + self.root_block.width
        self.track_paths.append(f"M {end_block_x} {outlet_y} L {exit_end_x} {outlet_y}")
        self.elements.append(
            f'<circle cx="{exit_end_x - 4}" cy="{outlet_y}" r="4" class="bullet-marker" />'
        )
        self.elements.append(
            f'<line x1="{exit_end_x}" y1="{outlet_y - 8}" x2="{exit_end_x}" y2="{outlet_y + 8}" class="track-line" stroke-width="2.5" />'
        )

        total_width = exit_end_x + self.padding_x
        total_height = start_y + self.root_block.height + self.padding_y

        header_svg = ""
        if self.rule_name:
            header_svg = f'<text x="{self.padding_x}" y="{self.padding_y - 8}" class="rule-title">{html.escape(self.rule_name)}</text>'
            total_height += 10

        css = self._get_styles()

        svg_content = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_width:.1f} {total_height:.1f}" width="{total_width:.1f}" height="{total_height:.1f}" class="railroad-diagram {self.theme}-theme">
<defs>
<style>
{css}
</style>
</defs>
{header_svg}
<g class="tracks">
<path d="{' '.join(self.track_paths)}" class="track-line" />
</g>
<g class="nodes">
{' '.join(self.elements)}
</g>
</svg>"""
        return svg_content

    def _get_styles(self) -> str:
        return """
.railroad-diagram {
    background-color: transparent;
    font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
.track-line {
    fill: none;
    stroke: #4a5568;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
}
.bullet-marker {
    fill: #4a5568;
}
.rule-title {
    font-size: 14px;
    font-weight: 700;
    fill: #2d3748;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.node-terminal rect {
    fill: #edf2f7;
    stroke: #4a5568;
    stroke-width: 1.5;
}
.node-terminal text {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    font-weight: 600;
    fill: #1a202c;
    text-anchor: middle;
    dominant-baseline: central;
}
.node-regex rect {
    fill: #fefcbf;
    stroke: #b7791f;
    stroke-width: 1.5;
}
.node-regex text {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 11px;
    font-weight: 600;
    fill: #744210;
    text-anchor: middle;
    dominant-baseline: central;
}
.node-nonterminal rect {
    fill: #ebf8ff;
    stroke: #3182ce;
    stroke-width: 1.5;
}
.node-nonterminal text {
    font-size: 12px;
    font-weight: 700;
    fill: #2b6cb0;
    text-anchor: middle;
    dominant-baseline: central;
}
.dark-theme .track-line { stroke: #a0aec0; }
.dark-theme .bullet-marker { fill: #a0aec0; }
.dark-theme .rule-title { fill: #e2e8f0; }
.dark-theme .node-terminal rect { fill: #2d3748; stroke: #718096; }
.dark-theme .node-terminal text { fill: #f7fafc; }
.dark-theme .node-nonterminal rect { fill: #2a4365; stroke: #4299e1; }
.dark-theme .node-nonterminal text { fill: #bee3f8; }
.dark-theme .node-regex rect { fill: #5f370e; stroke: #d69e2e; }
.dark-theme .node-regex text { fill: #fefcbf; }
"""

    def _layout_block(self, block: RailroadBlock, x: float, y: float) -> Tuple[float, float]:
        block.x = x
        block.y = y
        block.compute_dimensions()

        v_gap = 14.0
        track_gap = 16.0

        if block.block_type == BlockType.SEQUENCE:
            curr_x = x
            for i, child in enumerate(block.children):
                self._layout_block(child, curr_x, y)
                curr_x += child.width + track_gap

        elif block.block_type == BlockType.CHOICE:
            curve_w = 20.0
            curr_y = y
            max_w = max((c.width for c in block.children), default=0.0)
            for child in block.children:
                # Center child horizontally
                offset_x = (max_w - child.width) / 2.0
                self._layout_block(child, x + curve_w + offset_x, curr_y)
                curr_y += child.height + v_gap

        elif block.block_type == BlockType.OPTIONAL:
            if block.children:
                curve_w = 20.0
                bypass_h = 24.0
                self._layout_block(block.children[0], x + curve_w, y + bypass_h)

        elif block.block_type == BlockType.LOOP:
            if block.children:
                curve_w = 20.0
                self._layout_block(block.children[0], x + curve_w, y)

        elif block.block_type == BlockType.GROUP:
            if block.children:
                pad = 8.0
                self._layout_block(block.children[0], x + pad, y + pad)

        return block.width, block.height

    def _draw_block(self, block: RailroadBlock) -> None:
        track_gap = 16.0
        r = self.r

        if block.block_type in (BlockType.TERMINAL, BlockType.NON_TERMINAL, BlockType.REGEX):
            cx = block.x + block.width / 2.0
            cy = block.y + block.height / 2.0
            t_escaped = html.escape(block.text)

            if block.block_type == BlockType.TERMINAL:
                self.elements.append(
                    f'<g class="node-terminal"><rect x="{block.x:.1f}" y="{block.y:.1f}" width="{block.width:.1f}" height="{block.height:.1f}" rx="14" ry="14" /><text x="{cx:.1f}" y="{cy:.1f}">{t_escaped}</text></g>'
                )
            elif block.block_type == BlockType.REGEX:
                self.elements.append(
                    f'<g class="node-regex"><rect x="{block.x:.1f}" y="{block.y:.1f}" width="{block.width:.1f}" height="{block.height:.1f}" rx="4" ry="4" /><text x="{cx:.1f}" y="{cy:.1f}">{t_escaped}</text></g>'
                )
            else:
                self.elements.append(
                    f'<g class="node-nonterminal"><rect x="{block.x:.1f}" y="{block.y:.1f}" width="{block.width:.1f}" height="{block.height:.1f}" rx="4" ry="4" /><text x="{cx:.1f}" y="{cy:.1f}">{t_escaped}</text></g>'
                )

        elif block.block_type == BlockType.SEQUENCE:
            for i, child in enumerate(block.children):
                self._draw_block(child)
                if i < len(block.children) - 1:
                    nxt = block.children[i + 1]
                    x1 = child.x + child.width
                    y1 = child.y + child.outlet_y
                    x2 = nxt.x
                    y2 = nxt.y + nxt.inlet_y
                    self.track_paths.append(f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}")

        elif block.block_type == BlockType.CHOICE:
            in_x = block.x
            in_y = block.y + block.inlet_y
            out_x = block.x + block.width
            out_y = block.y + block.outlet_y

            for child in block.children:
                self._draw_block(child)
                c_in_x = child.x
                c_in_y = child.y + child.inlet_y
                c_out_x = child.x + child.width
                c_out_y = child.y + child.outlet_y

                # Left fork connection
                if abs(c_in_y - in_y) < 1.0:
                    self.track_paths.append(f"M {in_x:.1f} {in_y:.1f} L {c_in_x:.1f} {c_in_y:.1f}")
                else:
                    mid_x = (in_x + c_in_x) / 2.0
                    self.track_paths.append(
                        f"M {in_x:.1f} {in_y:.1f} C {mid_x:.1f} {in_y:.1f}, {mid_x:.1f} {c_in_y:.1f}, {c_in_x:.1f} {c_in_y:.1f}"
                    )

                # Right join connection
                if abs(c_out_y - out_y) < 1.0:
                    self.track_paths.append(f"M {c_out_x:.1f} {c_out_y:.1f} L {out_x:.1f} {out_y:.1f}")
                else:
                    mid_x = (c_out_x + out_x) / 2.0
                    self.track_paths.append(
                        f"M {c_out_x:.1f} {c_out_y:.1f} C {mid_x:.1f} {c_out_y:.1f}, {mid_x:.1f} {out_y:.1f}, {out_x:.1f} {out_y:.1f}"
                    )

        elif block.block_type == BlockType.OPTIONAL:
            if block.children:
                child = block.children[0]
                self._draw_block(child)
                in_x = block.x
                in_y = block.y + block.inlet_y
                out_x = block.x + block.width
                out_y = block.y + block.outlet_y

                c_in_x = child.x
                c_in_y = child.y + child.inlet_y
                c_out_x = child.x + child.width
                c_out_y = child.y + child.outlet_y

                # 1. Straight bypass track above
                self.track_paths.append(f"M {in_x:.1f} {in_y:.1f} L {out_x:.1f} {out_y:.1f}")

                # 2. Drop into child and rise back
                mid_in_x = (in_x + c_in_x) / 2.0
                mid_out_x = (c_out_x + out_x) / 2.0
                self.track_paths.append(
                    f"M {in_x:.1f} {in_y:.1f} C {mid_in_x:.1f} {in_y:.1f}, {mid_in_x:.1f} {c_in_y:.1f}, {c_in_x:.1f} {c_in_y:.1f}"
                )
                self.track_paths.append(
                    f"M {c_out_x:.1f} {c_out_y:.1f} C {mid_out_x:.1f} {c_out_y:.1f}, {mid_out_x:.1f} {out_y:.1f}, {out_x:.1f} {out_y:.1f}"
                )

        elif block.block_type == BlockType.LOOP:
            if block.children:
                child = block.children[0]
                self._draw_block(child)
                in_x = block.x
                in_y = block.y + block.inlet_y
                out_x = block.x + block.width
                out_y = block.y + block.outlet_y

                c_in_x = child.x
                c_in_y = child.y + child.inlet_y
                c_out_x = child.x + child.width
                c_out_y = child.y + child.outlet_y

                # Forward path
                self.track_paths.append(f"M {in_x:.1f} {in_y:.1f} L {c_in_x:.1f} {c_in_y:.1f}")
                self.track_paths.append(f"M {c_out_x:.1f} {c_out_y:.1f} L {out_x:.1f} {out_y:.1f}")

                # Return loop track below child
                loop_y = child.y + child.height + 10.0
                mid_in_x = in_x + 8.0
                mid_out_x = out_x - 8.0
                self.track_paths.append(
                    f"M {c_out_x:.1f} {c_out_y:.1f} C {mid_out_x:.1f} {c_out_y:.1f}, {mid_out_x:.1f} {loop_y:.1f}, {c_out_x:.1f} {loop_y:.1f} L {c_in_x:.1f} {loop_y:.1f} C {mid_in_x:.1f} {loop_y:.1f}, {mid_in_x:.1f} {c_in_y:.1f}, {c_in_x:.1f} {c_in_y:.1f}"
                )

        elif block.block_type == BlockType.GROUP:
            if block.children:
                self._draw_block(block.children[0])


class RailroadSvgGenerator:
    """Generates SVG Railroad diagrams for EBNF rules or grammars."""

    @staticmethod
    def generate_rule_svg(rule: EBNFRule, theme: str = "light") -> str:
        """Generate a complete SVG railroad diagram for a single rule."""
        block = ast_to_railroad_block(rule.expression)
        renderer = RailroadSvgRenderer(block, rule_name=rule.name, theme=theme)
        return renderer.render()

    @staticmethod
    def generate_grammar_svg(grammar: EBNFGrammar, theme: str = "light") -> str:
        """Generate an SVG document containing railroad diagrams for all rules in the grammar."""
        svg_parts: List[str] = []
        for name, rule in grammar.rules.items():
            svg_parts.append(RailroadSvgGenerator.generate_rule_svg(rule, theme=theme))
        return "\n\n".join(svg_parts)
