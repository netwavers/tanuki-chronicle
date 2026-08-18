"""
Interactive HTML/SVG Visualizer and Workbench for EBNF Grammars

Generates a standalone, beautiful, interactive single-page application (SPA)
containing Railroad Diagrams, Dependency DAGs, Expression ASTs, and Static Grammar Audit Reports.
"""

from __future__ import annotations
import html
import json
from typing import Dict, Optional

from ..models import EBNFGrammar, GrammarAuditReport, DiagnosticSeverity
from ..auditor import GrammarAuditor
from .mermaid import MermaidGenerator
from .dot import DotGenerator
from .railroad import RailroadSvgGenerator


class HtmlViewerGenerator:
    """Generates an all-in-one interactive HTML previewer for EBNF grammars."""

    @staticmethod
    def generate_html(
        grammar: EBNFGrammar,
        audit_report: Optional[GrammarAuditReport] = None,
        source_text: Optional[str] = None,
    ) -> str:
        if audit_report is None:
            audit_report = GrammarAuditor(grammar).audit()

        title = grammar.title or "EBNF Grammar Visualizer & Audit Workbench"
        entry_rule = audit_report.entry_rule or (next(iter(grammar.rules.keys())) if grammar.rules else "None")
        rules_count = len(grammar.rules)
        max_strata = max(audit_report.strata_layers.keys(), default=0)
        is_valid = audit_report.is_valid

        error_count = sum(1 for d in audit_report.diagnostics if d.severity == DiagnosticSeverity.ERROR)
        warning_count = sum(1 for d in audit_report.diagnostics if d.severity == DiagnosticSeverity.WARNING)

        # Precompute rule SVGs
        rule_svgs: Dict[str, str] = {}
        for r_name, rule in grammar.rules.items():
            rule_svgs[r_name] = RailroadSvgGenerator.generate_rule_svg(rule)

        # Precompute Mermaid and DOT graphs
        mermaid_dag = MermaidGenerator.generate_dependency_dag(grammar, audit_report, direction="TD")
        dot_dag = DotGenerator.generate_dependency_dag(grammar, audit_report, rankdir="LR")

        # Serialized payloads for interactive JS
        grammar_json_str = grammar.model_dump_json(by_alias=True, exclude_none=True)
        audit_json_str = audit_report.model_dump_json(by_alias=True, exclude_none=True)
        rule_svgs_json_str = json.dumps(rule_svgs)

        # HTML construction
        html_code = f"""<!DOCTYPE html>
<html lang="ja">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{html.escape(title)} - TANUKI Chronicle</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;500;600;700&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
    <style>
        :root {{
            --bg-primary: #0f172a;
            --bg-secondary: #1e293b;
            --bg-tertiary: #334155;
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --text-muted: #64748b;
            --border-color: #334155;
            --accent-blue: #38bdf8;
            --accent-cyan: #06b6d4;
            --accent-green: #10b981;
            --accent-amber: #f59e0b;
            --accent-rose: #f43f5e;
            --accent-purple: #a855f7;
            --font-sans: 'Inter', system-ui, -apple-system, sans-serif;
            --font-mono: 'Fira Code', ui-monospace, monospace;
        }}

        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }}

        body {{
            font-family: var(--font-sans);
            background-color: var(--bg-primary);
            color: var(--text-primary);
            height: 100vh;
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }}

        /* Header Bar */
        header {{
            background-color: var(--bg-secondary);
            border-bottom: 1px solid var(--border-color);
            padding: 12px 24px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-shrink: 0;
        }}

        .brand {{
            display: flex;
            align-items: center;
            gap: 12px;
        }}

        .brand-icon {{
            font-size: 24px;
        }}

        .brand-title {{
            font-size: 16px;
            font-weight: 700;
            letter-spacing: -0.01em;
            color: var(--text-primary);
        }}

        .brand-subtitle {{
            font-size: 12px;
            color: var(--text-muted);
            font-family: var(--font-mono);
        }}

        .stats-bar {{
            display: flex;
            align-items: center;
            gap: 16px;
        }}

        .stat-badge {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 4px 10px;
            border-radius: 6px;
            font-size: 12px;
            font-weight: 600;
            background-color: var(--bg-primary);
            border: 1px solid var(--border-color);
        }}

        .status-pill {{
            padding: 4px 12px;
            border-radius: 9999px;
            font-size: 12px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }}
        .status-valid {{
            background-color: rgba(16, 185, 129, 0.2);
            color: #34d399;
            border: 1px solid rgba(16, 185, 129, 0.4);
        }}
        .status-error {{
            background-color: rgba(244, 63, 94, 0.2);
            color: #fb7185;
            border: 1px solid rgba(244, 63, 94, 0.4);
        }}
        .status-warning {{
            background-color: rgba(245, 158, 11, 0.2);
            color: #fbbf24;
            border: 1px solid rgba(245, 158, 11, 0.4);
        }}

        /* App Layout */
        .main-layout {{
            display: flex;
            flex: 1;
            overflow: hidden;
        }}

        /* Sidebar */
        .sidebar {{
            width: 300px;
            background-color: var(--bg-secondary);
            border-right: 1px solid var(--border-color);
            display: flex;
            flex-direction: column;
            flex-shrink: 0;
        }}

        .search-box {{
            padding: 12px;
            border-bottom: 1px solid var(--border-color);
        }}

        .search-input {{
            width: 100%;
            background-color: var(--bg-primary);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 8px 12px;
            border-radius: 6px;
            font-size: 13px;
            font-family: var(--font-sans);
            outline: none;
            transition: border-color 0.2s;
        }}

        .search-input:focus {{
            border-color: var(--accent-blue);
        }}

        .rule-list {{
            flex: 1;
            overflow-y: auto;
            list-style: none;
            padding: 8px;
        }}

        .rule-item {{
            padding: 8px 12px;
            border-radius: 6px;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 4px;
            transition: background-color 0.15s, border-color 0.15s;
            border: 1px solid transparent;
        }}

        .rule-item:hover {{
            background-color: var(--bg-tertiary);
        }}

        .rule-item.active {{
            background-color: #1e3a8a;
            border-color: var(--accent-blue);
        }}

        .rule-item-name {{
            font-size: 13px;
            font-weight: 600;
            font-family: var(--font-mono);
            color: var(--text-primary);
        }}

        .rule-item-badges {{
            display: flex;
            gap: 4px;
        }}

        .badge {{
            font-size: 10px;
            padding: 2px 6px;
            border-radius: 4px;
            font-weight: 700;
        }}
        .badge-rank {{ background-color: var(--bg-tertiary); color: var(--text-secondary); }}
        .badge-entry {{ background-color: #0369a1; color: #bae6fd; }}
        .badge-lexer {{ background-color: #475569; color: #e2e8f0; }}
        .badge-error {{ background-color: #9f1239; color: #fecdd3; }}
        .badge-warning {{ background-color: #92400e; color: #fde68a; }}
        .badge-scc {{ background-color: #0e7490; color: #cffafe; }}

        /* Content Area */
        .content-area {{
            flex: 1;
            display: flex;
            flex-direction: column;
            background-color: var(--bg-primary);
            overflow: hidden;
        }}

        /* Navigation Tabs */
        .tabs-bar {{
            display: flex;
            align-items: center;
            background-color: var(--bg-secondary);
            border-bottom: 1px solid var(--border-color);
            padding: 0 16px;
            gap: 8px;
            flex-shrink: 0;
        }}

        .tab-btn {{
            background: none;
            border: none;
            color: var(--text-secondary);
            font-family: var(--font-sans);
            font-size: 13px;
            font-weight: 600;
            padding: 12px 16px;
            cursor: pointer;
            border-bottom: 2px solid transparent;
            display: flex;
            align-items: center;
            gap: 8px;
            transition: color 0.15s, border-color 0.15s;
        }}

        .tab-btn:hover {{
            color: var(--text-primary);
        }}

        .tab-btn.active {{
            color: var(--accent-blue);
            border-bottom-color: var(--accent-blue);
        }}

        .tab-content {{
            flex: 1;
            display: none;
            overflow: auto;
            padding: 24px;
        }}

        .tab-content.active {{
            display: flex;
            flex-direction: column;
        }}

        /* Railroad Diagram Pane */
        .railroad-pane {{
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: flex-start;
            gap: 16px;
            min-height: 100%;
        }}

        .railroad-toolbar {{
            width: 100%;
            display: flex;
            justify-content: space-between;
            align-items: center;
            background-color: var(--bg-secondary);
            padding: 8px 16px;
            border-radius: 8px;
            border: 1px solid var(--border-color);
        }}

        .railroad-viewer-card {{
            width: 100%;
            background-color: #1e293b;
            border: 1px solid var(--border-color);
            border-radius: 12px;
            padding: 32px;
            display: flex;
            align-items: center;
            justify-content: center;
            overflow: auto;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
        }}

        .railroad-viewer-card svg {{
            max-width: 100%;
            height: auto;
        }}

        /* Diagnostics & Audit Pane */
        .audit-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 16px;
            margin-bottom: 24px;
        }}

        .card {{
            background-color: var(--bg-secondary);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 16px;
        }}

        .card-title {{
            font-size: 14px;
            font-weight: 700;
            margin-bottom: 12px;
            display: flex;
            align-items: center;
            gap: 8px;
            color: var(--text-primary);
        }}

        .diag-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 13px;
        }}

        .diag-table th, .diag-table td {{
            padding: 10px 12px;
            text-align: left;
            border-bottom: 1px solid var(--border-color);
        }}

        .diag-table th {{
            color: var(--text-muted);
            font-weight: 600;
            text-transform: uppercase;
            font-size: 11px;
            letter-spacing: 0.05em;
        }}

        .code-block {{
            background-color: #090d16;
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 16px;
            font-family: var(--font-mono);
            font-size: 13px;
            line-height: 1.6;
            color: #e2e8f0;
            overflow-x: auto;
            white-space: pre-wrap;
        }}

        .btn {{
            background-color: var(--bg-tertiary);
            color: var(--text-primary);
            border: 1px solid var(--border-color);
            border-radius: 6px;
            padding: 6px 12px;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            transition: background-color 0.15s;
        }}
        .btn:hover {{
            background-color: #475569;
        }}
        .btn-primary {{
            background-color: #0284c7;
            border-color: #0284c7;
        }}
        .btn-primary:hover {{
            background-color: #0369a1;
        }}
    </style>
</head>
<body>
    <header>
        <div class="brand">
            <span class="brand-icon">🌲</span>
            <div>
                <div class="brand-title">{html.escape(title)}</div>
                <div class="brand-subtitle">TANUKI Chronicle EBNF Visualizer & Audit Engine</div>
            </div>
        </div>
        <div class="stats-bar">
            <div class="stat-badge">
                <span>Rules:</span> <strong>{rules_count}</strong>
            </div>
            <div class="stat-badge">
                <span>Entry:</span> <strong>{html.escape(entry_rule)}</strong>
            </div>
            <div class="stat-badge">
                <span>Max Depth:</span> <strong>Level {max_strata}</strong>
            </div>
            <div class="status-pill {'status-valid' if is_valid else ('status-error' if error_count > 0 else 'status-warning')}">
                {'VALID' if is_valid else f'{error_count} ERRORS'}
            </div>
        </div>
    </header>

    <div class="main-layout">
        <!-- Sidebar -->
        <aside class="sidebar">
            <div class="search-box">
                <input type="text" id="ruleSearch" class="search-input" placeholder="Search rules (e.g. Expr, Statement)...">
            </div>
            <ul id="ruleList" class="rule-list">
                <!-- Generated by JS -->
            </ul>
        </aside>

        <!-- Content Area -->
        <main class="content-area">
            <nav class="tabs-bar">
                <button class="tab-btn active" onclick="switchTab('railroad')">🛤️ Railroad Diagram</button>
                <button class="tab-btn" onclick="switchTab('dag')">🕸️ Dependency DAG</button>
                <button class="tab-btn" onclick="switchTab('ast')">🌳 Expression AST</button>
                <button class="tab-btn" onclick="switchTab('audit')">🛡️ Static Audit Report ({len(audit_report.diagnostics)})</button>
                <button class="tab-btn" onclick="switchTab('source')">📝 Source EBNF</button>
            </nav>

            <!-- Tab 1: Railroad Diagram -->
            <section id="tab-railroad" class="tab-content active">
                <div class="railroad-pane">
                    <div class="railroad-toolbar">
                        <div style="font-weight: 700; font-family: var(--font-mono);" id="currentRuleTitle">Loading rule...</div>
                        <div style="display: flex; gap: 8px;">
                            <button class="btn" onclick="exportCurrentSvg()">⬇️ Export SVG</button>
                            <button class="btn" onclick="showAllRailroads()">📑 Render All Rules</button>
                        </div>
                    </div>
                    <div id="railroadContainer" class="railroad-viewer-card">
                        <!-- SVG injected here -->
                    </div>
                </div>
            </section>

            <!-- Tab 2: Rule Dependency DAG -->
            <section id="tab-dag" class="tab-content">
                <div style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;">
                    <div style="font-weight: 700;">Grammar Rule Dependency DAG (Hierarchical & Recurrence Flow)</div>
                    <div style="display: flex; gap: 8px;">
                        <button class="btn" onclick="copyMermaidDag()">📋 Copy Mermaid</button>
                        <button class="btn" onclick="copyDotDag()">📋 Copy Graphviz DOT</button>
                    </div>
                </div>
                <div class="card" style="flex: 1; display: flex; align-items: center; justify-content: center; overflow: auto;">
                    <div class="mermaid" id="mermaidDagContainer">
{mermaid_dag}
                    </div>
                </div>
            </section>

            <!-- Tab 3: Expression AST -->
            <section id="tab-ast" class="tab-content">
                <div style="margin-bottom: 12px; font-weight: 700;">Expression Operator AST Tree for Selected Rule</div>
                <div class="card" style="flex: 1; overflow: auto;">
                    <pre class="code-block" id="astJsonContainer"></pre>
                </div>
            </section>

            <!-- Tab 4: Static Audit Report -->
            <section id="tab-audit" class="tab-content">
                <div class="audit-grid">
                    <div class="card">
                        <div class="card-title">🔍 Left Recursion & Cycles</div>
                        <div style="font-size: 24px; font-weight: 700; color: {'#34d399' if not any('LEFT_RECURSION' in d.code for d in audit_report.diagnostics) else '#fb7185'};">
                            {'0 Cycles (Safe)' if not any('LEFT_RECURSION' in d.code for d in audit_report.diagnostics) else f'{sum(1 for d in audit_report.diagnostics if "LEFT_RECURSION" in d.code)} Recursive Cycles'}
                        </div>
                    </div>
                    <div class="card">
                        <div class="card-title">⚠️ Dead Rules (Unreachable)</div>
                        <div style="font-size: 24px; font-weight: 700; color: {'#34d399' if not audit_report.dead_rules else '#fbbf24'};">
                            {len(audit_report.dead_rules)} Rules
                        </div>
                    </div>
                    <div class="card">
                        <div class="card-title">❌ Dangling Symbols (Undefined)</div>
                        <div style="font-size: 24px; font-weight: 700; color: {'#34d399' if not audit_report.dangling_symbols else '#fb7185'};">
                            {len(audit_report.dangling_symbols)} Symbols
                        </div>
                    </div>
                    <div class="card">
                        <div class="card-title">🔄 Mutual Recursion (SCC Clusters)</div>
                        <div style="font-size: 24px; font-weight: 700; color: var(--accent-cyan);">
                            {len(audit_report.scc_clusters)} Clusters
                        </div>
                    </div>
                </div>

                <div class="card" style="margin-bottom: 24px;">
                    <div class="card-title">📋 Static Diagnostics ({len(audit_report.diagnostics)})</div>
                    <table class="diag-table">
                        <thead>
                            <tr>
                                <th>Severity</th>
                                <th>Code</th>
                                <th>Rule</th>
                                <th>Message</th>
                                <th>Suggested Fix</th>
                            </tr>
                        </thead>
                        <tbody>
                            {''.join(f'<tr><td><span class="badge badge-{"error" if d.severity == DiagnosticSeverity.ERROR else "warning"}">{d.severity.value.upper()}</span></td><td><code>{d.code}</code></td><td><strong>{d.rule_name}</strong></td><td>{html.escape(d.message)}</td><td>{html.escape(d.suggested_fix or "-")}</td></tr>' for d in audit_report.diagnostics) if audit_report.diagnostics else '<tr><td colspan="5" style="text-align:center; color:#34d399; padding:20px;">✨ No diagnostics issues found! The grammar passed all static audit passes.</td></tr>'}
                        </tbody>
                    </table>
                </div>

                <div class="card">
                    <div class="card-title">🏗️ Stratification Layers (Bottom-Up Hierarchy)</div>
                    <table class="diag-table">
                        <thead>
                            <tr>
                                <th>Stratum Layer</th>
                                <th>Level Type</th>
                                <th>Rules in Layer</th>
                            </tr>
                        </thead>
                        <tbody>
                            {''.join(f'<tr><td><strong>Layer {k}</strong></td><td>{"Lexer / Terminal" if k == 0 else ("Top-Level / Entry" if k == max_strata else "Compound / Expression")}</td><td><code>{", ".join(v)}</code></td></tr>' for k, v in sorted(audit_report.strata_layers.items()))}
                        </tbody>
                    </table>
                </div>
            </section>

            <!-- Tab 5: Source EBNF -->
            <section id="tab-source" class="tab-content">
                <div style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;">
                    <div style="font-weight: 700;">Grammar Source Definition</div>
                    <button class="btn" onclick="copySource()">📋 Copy EBNF</button>
                </div>
                <pre class="code-block" id="sourceCodeBlock">{html.escape(source_text or "")}</pre>
            </section>
        </main>
    </div>

    <script>
        const GRAMMAR = {grammar_json_str};
        const AUDIT = {audit_json_str};
        const RULE_SVGS = {rule_svgs_json_str};
        const MERMAID_DAG_SRC = {json.dumps(mermaid_dag)};
        const DOT_DAG_SRC = {json.dumps(dot_dag)};

        let currentSelectedRule = "{entry_rule}";

        document.addEventListener('DOMContentLoaded', () => {{
            mermaid.initialize({{ startOnLoad: true, theme: 'dark' }});
            renderRuleList();
            selectRule(currentSelectedRule);
        }});

        function renderRuleList(filterText = '') {{
            const listEl = document.getElementById('ruleList');
            listEl.innerHTML = '';

            const rules = Object.keys(GRAMMAR.rules || {{}}).sort();
            const lowerFilter = filterText.toLowerCase();

            rules.forEach(name => {{
                if (filterText && !name.toLowerCase().includes(lowerFilter)) return;

                const rule = GRAMMAR.rules[name];
                const li = document.createElement('li');
                li.className = 'rule-item' + (name === currentSelectedRule ? ' active' : '');
                li.id = 'rule-item-' + name;
                li.onclick = () => selectRule(name);

                let badgesHtml = '';
                // Rank
                for (const [rank, rList] of Object.entries(AUDIT.strata_layers || {{}})) {{
                    if (rList.includes(name)) {{
                        badgesHtml += `<span class="badge badge-rank">L${{rank}}</span>`;
                        break;
                    }}
                }}
                if (rule.is_entry || name === AUDIT.entry_rule) badgesHtml += '<span class="badge badge-entry">Entry</span>';
                if (rule.is_lexer) badgesHtml += '<span class="badge badge-lexer">Lexer</span>';
                if ((AUDIT.dead_rules || []).includes(name)) badgesHtml += '<span class="badge badge-warning">Dead</span>';
                if ((AUDIT.diagnostics || []).some(d => d.rule_name === name && d.severity === 'error')) badgesHtml += '<span class="badge badge-error">Err</span>';

                li.innerHTML = `
                    <span class="rule-item-name">${{name}}</span>
                    <div class="rule-item-badges">${{badgesHtml}}</div>
                `;
                listEl.appendChild(li);
            }});
        }}

        document.getElementById('ruleSearch').addEventListener('input', (e) => {{
            renderRuleList(e.target.value);
        }});

        function selectRule(name) {{
            currentSelectedRule = name;
            document.querySelectorAll('.rule-item').forEach(el => el.classList.remove('active'));
            const activeEl = document.getElementById('rule-item-' + name);
            if (activeEl) activeEl.classList.add('active');

            document.getElementById('currentRuleTitle').textContent = 'Rule: ' + name;
            const container = document.getElementById('railroadContainer');
            if (RULE_SVGS[name]) {{
                container.innerHTML = RULE_SVGS[name];
            }} else {{
                container.innerHTML = '<div style="color: #94a3b8;">No Railroad diagram available for this rule.</div>';
            }}

            const ruleObj = GRAMMAR.rules ? GRAMMAR.rules[name] : null;
            document.getElementById('astJsonContainer').textContent = ruleObj ? JSON.stringify(ruleObj, null, 2) : 'Not found';
        }}

        function switchTab(tabId) {{
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

            const activeBtn = Array.from(document.querySelectorAll('.tab-btn')).find(b => b.getAttribute('onclick').includes(tabId));
            if (activeBtn) activeBtn.classList.add('active');

            const content = document.getElementById('tab-' + tabId);
            if (content) content.classList.add('active');
        }}

        function showAllRailroads() {{
            const container = document.getElementById('railroadContainer');
            let fullHtml = '<div style="display: flex; flex-direction: column; gap: 32px; width: 100%;">';
            for (const [name, svg] of Object.entries(RULE_SVGS)) {{
                fullHtml += `<div><div style="font-weight:700; font-family:monospace; margin-bottom:8px; color:#38bdf8;">${{name}}</div>${{svg}}</div>`;
            }}
            fullHtml += '</div>';
            container.innerHTML = fullHtml;
            document.getElementById('currentRuleTitle').textContent = 'All Rules in Grammar (' + Object.keys(RULE_SVGS).length + ')';
        }}

        function exportCurrentSvg() {{
            const svgEl = document.querySelector('#railroadContainer svg');
            if (!svgEl) return;
            const svgData = new XMLSerializer().serializeToString(svgEl);
            const blob = new Blob([svgData], {{ type: 'image/svg+xml;charset=utf-8' }});
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = currentSelectedRule + '_railroad.svg';
            a.click();
            URL.revokeObjectURL(url);
        }}

        function copyMermaidDag() {{
            navigator.clipboard.writeText(MERMAID_DAG_SRC).then(() => alert('Copied Mermaid DAG source to clipboard!'));
        }}

        function copyDotDag() {{
            navigator.clipboard.writeText(DOT_DAG_SRC).then(() => alert('Copied Graphviz DOT source to clipboard!'));
        }}

        function copySource() {{
            const src = document.getElementById('sourceCodeBlock').textContent;
            navigator.clipboard.writeText(src).then(() => alert('Copied EBNF source to clipboard!'));
        }}
    </script>
</body>
</html>
"""
        return html_code
