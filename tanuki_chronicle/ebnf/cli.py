"""
Command-Line Interface for TANUKI EBNF Parser & Graph Generator
"""

from __future__ import annotations
import argparse
import json
import os
import sys
import http.server
import socketserver
import webbrowser
from typing import Optional

from .parser import parse_ebnf, ParseError
from .auditor import audit_grammar
from .models import DiagnosticSeverity
from .generators import (
    MermaidGenerator,
    DotGenerator,
    RailroadSvgGenerator,
    JsonGenerator,
    HtmlViewerGenerator,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="tanuki-ebnf",
        description="TANUKI Chronicle - EBNF Parser, Static Grammar Auditor & Multi-Projection Graph Generator",
    )
    subparsers = parser.add_subparsers(dest="command", help="EBNF sub-commands")

    # parse command
    parse_cmd = subparsers.add_parser("parse", help="Parse EBNF file and print summary / AST")
    parse_cmd.add_argument("file", help="Path to .ebnf file")
    parse_cmd.add_argument("--json", action="store_true", help="Output raw JSON AST")

    # audit command
    audit_cmd = subparsers.add_parser("audit", help="Run static grammar audit (Left-Recursion, Dead Rules, Dangling Symbols, SCC)")
    audit_cmd.add_argument("file", help="Path to .ebnf file")
    audit_cmd.add_argument("--json", action="store_true", help="Output audit report as JSON")

    # generate command
    gen_cmd = subparsers.add_parser("generate", help="Generate multi-format visual output")
    gen_cmd.add_argument("file", help="Path to .ebnf file")
    gen_cmd.add_argument(
        "--format",
        choices=["mermaid-dag", "mermaid-state", "mermaid-ast", "dot", "svg", "json", "html"],
        default="mermaid-dag",
        help="Target output format (default: mermaid-dag)",
    )
    gen_cmd.add_argument("--rule", help="Specific rule name (required for mermaid-state, mermaid-ast, or single rule svg)")
    gen_cmd.add_argument("--output", "-o", help="Output file path (prints to stdout if omitted)")

    # view command
    view_cmd = subparsers.add_parser("view", help="Generate interactive HTML workbench and preview")
    view_cmd.add_argument("file", help="Path to .ebnf file")
    view_cmd.add_argument("--output", "-o", default="ebnf_preview.html", help="HTML output path (default: ebnf_preview.html)")
    view_cmd.add_argument("--serve", action="store_true", help="Start local web server to preview")
    view_cmd.add_argument("--port", type=int, default=8080, help="Web server port (default: 8080)")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    if not os.path.exists(args.file):
        print(f"Error: File not found '{args.file}'", file=sys.stderr)
        sys.exit(1)

    try:
        with open(args.file, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        print(f"Error reading file '{args.file}': {e}", file=sys.stderr)
        sys.exit(1)

    try:
        grammar = parse_ebnf(content, filename=args.file)
    except ParseError as pe:
        print(f"\033[91mGrammar Parse Error:\033[0m {pe}", file=sys.stderr)
        sys.exit(1)

    # Handle commands
    if args.command == "parse":
        if args.json:
            print(JsonGenerator.generate_grammar_json(grammar))
        else:
            entry = grammar.get_entry_rule_name()
            print(f"=== EBNF Grammar Summary: {args.file} ===")
            print(f"Title:        {grammar.title or 'N/A'}")
            print(f"Rules Count:  {len(grammar.rules)}")
            print(f"Entry Rule:   {entry or 'N/A'}")
            print("\nRules defined:")
            for name, rule in grammar.rules.items():
                tags = []
                if rule.is_entry or name == entry:
                    tags.append("Entry")
                if rule.is_lexer:
                    tags.append("Lexer")
                tag_str = f" [{', '.join(tags)}]" if tags else ""
                ref_count = len(rule.get_referenced_symbols())
                print(f"  - {name:<24}{tag_str} (References {ref_count} rules)")

    elif args.command == "audit":
        report = audit_grammar(grammar)
        if args.json:
            print(JsonGenerator.generate_audit_json(report))
        else:
            print(f"=== EBNF Static Grammar Audit: {args.file} ===")
            status_str = "\033[92mVALID (PASS)\033[0m" if report.is_valid else "\033[91mFAILED (ERRORS DETECTED)\033[0m"
            print(f"Audit Status:    {status_str}")
            print(f"Rules Audited:   {report.rules_count}")
            print(f"Entry Point:     {report.entry_rule or 'None'}")
            print(f"SCC Clusters:    {len(report.scc_clusters)}")
            print(f"Dead Rules:      {len(report.dead_rules)} {report.dead_rules if report.dead_rules else ''}")
            print(f"Dangling Syms:   {len(report.dangling_symbols)} {report.dangling_symbols if report.dangling_symbols else ''}")
            print(f"Stratum Layers:  {len(report.strata_layers)} levels")

            if report.diagnostics:
                print(f"\nDiagnostics ({len(report.diagnostics)}):")
                for d in report.diagnostics:
                    color = "\033[91m" if d.severity == DiagnosticSeverity.ERROR else "\033[93m"
                    reset = "\033[0m"
                    cycle_str = f" (Cycle: {' -> '.join(d.cycle_path)})" if d.cycle_path else ""
                    print(f"  {color}[{d.severity.value.upper()}]{reset} {d.code} in '{d.rule_name}': {d.message}{cycle_str}")
                    if d.suggested_fix:
                        print(f"    Suggested Fix: {d.suggested_fix}")
            else:
                print("\n\033[92m✨ Zero diagnostics issues found!\033[0m")

            if not report.is_valid:
                sys.exit(1)

    elif args.command == "generate":
        report = audit_grammar(grammar)
        output_str = ""

        if args.format == "mermaid-dag":
            output_str = MermaidGenerator.generate_dependency_dag(grammar, report)
        elif args.format == "mermaid-state":
            target_rule_name = args.rule or report.entry_rule or next(iter(grammar.rules.keys()))
            if target_rule_name not in grammar.rules:
                print(f"Error: Rule '{target_rule_name}' not found in grammar.", file=sys.stderr)
                sys.exit(1)
            output_str = MermaidGenerator.generate_railroad_state(grammar.rules[target_rule_name])
        elif args.format == "mermaid-ast":
            target_rule_name = args.rule or report.entry_rule or next(iter(grammar.rules.keys()))
            if target_rule_name not in grammar.rules:
                print(f"Error: Rule '{target_rule_name}' not found in grammar.", file=sys.stderr)
                sys.exit(1)
            output_str = MermaidGenerator.generate_expression_ast(grammar.rules[target_rule_name])
        elif args.format == "dot":
            output_str = DotGenerator.generate_dependency_dag(grammar, report)
        elif args.format == "svg":
            if args.rule:
                if args.rule not in grammar.rules:
                    print(f"Error: Rule '{args.rule}' not found in grammar.", file=sys.stderr)
                    sys.exit(1)
                output_str = RailroadSvgGenerator.generate_rule_svg(grammar.rules[args.rule])
            else:
                output_str = RailroadSvgGenerator.generate_grammar_svg(grammar)
        elif args.format == "json":
            output_str = JsonGenerator.generate_grammar_json(grammar)
        elif args.format == "html":
            output_str = HtmlViewerGenerator.generate_html(grammar, report, source_text=content)

        if args.output:
            with open(args.output, "w", encoding="utf-8") as out_f:
                out_f.write(output_str)
            print(f"Generated {args.format} output written to: {args.output}")
        else:
            print(output_str)

    elif args.command == "view":
        report = audit_grammar(grammar)
        html_content = HtmlViewerGenerator.generate_html(grammar, report, source_text=content)

        with open(args.output, "w", encoding="utf-8") as out_f:
            out_f.write(html_content)
        print(f"Generated standalone HTML workbench: {args.output}")

        if args.serve:
            port = args.port
            print(f"Starting preview server at http://localhost:{port}/ (Ctrl+C to stop)...")
            os.chdir(os.path.dirname(os.path.abspath(args.output)) or ".")
            handler = http.server.SimpleHTTPRequestHandler
            with socketserver.TCPServer(("", port), handler) as httpd:
                try:
                    httpd.serve_forever()
                except KeyboardInterrupt:
                    print("\nServer stopped.")


if __name__ == "__main__":
    main()
