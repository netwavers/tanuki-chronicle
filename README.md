# 🌲 TANUKI Chronicle

**TANUKI Chronicle（知識と仮説の世界樹システム）** は、マルチエージェント協調環境における思考・推論・ツール呼出・成果物の全ライフサイクルを **Merkle DAG（有向非巡回グラフ）** として結晶化し、因果の完全な可逆性と系譜追跡（Lineage Tracking）を実現するコアデータプレーン 兼 構文解析・文法可視化基盤です。

---

## 🌟 主な機能

### 1. Merkle DAG & 実行トレース・成果物系譜エンジン
- **Layer 1 (Event Log)**: 追記専用（Append-Only）の不変イベントログ（ストリーミング `.jsonl` / SQLite）。
- **Layer 2 (Execution Trace)**: 因果関係（Causal DAG）とステージ・エージェント間のスパン管理。
- **Layer 3 (Artifact Lineage)**: SHA-256 CAS（Content-Addressable Storage）による成果物系譜の決定論的追跡。
- **低侵襲・高エルゴノミクス記録API (`ChronicleLogger`)**: 自動所要時間計測、CAS成果物保存、仮説分岐記録。
- **マルチストレージ**: JSONL（>350k events/s）、SQLite（>65k inserts/s, >200k queries/s）、Dual。

### 2. EBNF パーサー・静的文法監査・マルチプロジェクション可視化エンジン (`ebnf`)
- **拡張 EBNF パーサー**: W3C / ISO-14977 スタイルの完全な構文解析、Pydantic v2 型付き AST、`SourceSpan` 位置追跡。
- **5-Pass 静的文法監査 (Static Grammar Auditor)**:
  - 直接左再帰（Direct Left Recursion）および Nullable 隠蔽型左再帰の完全検出。
  - 相互左再帰閉路（Mutual Left Recursion Cycles）の特定と修正サジェスト。
  - 到達不能ルール（Dead Rules）および未解決シンボル（Dangling References）の検知。
  - **非再帰型 Tarjan SCC 分解** と縮約DAGに基づくボトムアップ階層分類（Stratification Leveling）。
- **マルチ形式プロジェクション (Multi-Projection Generators)**:
  - **Railroad Diagram SVG**: Composable Railroad Block IR による純ベクター線路図（純Python・外部依存ゼロ）。
  - **Graphviz (DOT)**: 文法全体のルール依存関係DAGおよびSCCクラスタリング可視化。
  - **Mermaid.js**: `stateDiagram-v2`（線路図）および `graph TD`（依存関係DAG）。
  - **スタンドアロン型 Web ワークベンチ**: SVG / Mermaid / DOT / ASTツリー / 診断ハイライトを統合したHTMLビューア。

---

## 📦 ディレクトリ構成

```text
tanuki-chronicle/
├── tanuki_chronicle/         # コアPythonパッケージ
│   ├── __init__.py           # パッケージエクスポート
│   ├── models.py             # Pydantic v2 データモデル
│   ├── cas.py                # Content-Addressable Storage (SHA-256)
│   ├── logger.py             # ChronicleLogger & ToolTraceContext
│   ├── trace.py              # TraceAnalyzer (DAG & Lineage Engine)
│   ├── cli.py                # CLI コマンドインターフェース
│   ├── storage/              # ストレージバックエンド
│   │   ├── __init__.py       # DualStorageBackend & get_storage()
│   │   ├── base.py           # StorageBackend 抽象基底クラス
│   │   ├── jsonl.py          # Append-Only JSON Lines バックエンド
│   │   └── sqlite.py         # SQLite リレーショナルバックエンド
│   └── ebnf/                 # EBNF 構文解析・静的監査・可視化
│       ├── __init__.py       # parse_ebnf, audit_grammar, generate_*
│       ├── parser.py         # EBNF -> AST パーサー
│       ├── models.py         # EBNF AST & 監査レポートモデル
│       ├── ir.py             # AST -> RailroadBlock & DepGraph IR
│       ├── auditor.py        # 5-Pass 静的文法監査エンジン (非再帰SCC)
│       ├── cli.py            # tanuki-ebnf CLI インターフェース
│       └── generators/       # プロジェクションジェネレータ群
│           ├── __init__.py   # ジェネレータエクスポート
│           ├── railroad.py   # 純SVG レールロード図描画
│           ├── dot.py        # Graphviz DOT 依存DAG
│           ├── mermaid.py    # Mermaid.js 出力
│           ├── html_viewer.py# インタラクティブWebワークベンチ
│           └── json_gen.py   # 統合JSON出力
├── grammars/                 # サンプルEBNF文法定義
│   ├── json.ebnf             # JSON文法
│   ├── lyrics.ebnf           # 歌詞DSL文法
│   ├── arithmetic.ebnf       # 四則演算文法 (直接左再帰例)
│   ├── challenge.ebnf        # 複合DSL文法
│   └── dead_and_dangling.ebnf# 診断エラー検出例
├── schemas/                  # スキーマ定義・型定義
│   ├── event_schema.json     # イベント JSON Schema
│   ├── ebnf_schema.json      # EBNF AST JSON Schema
│   └── ebnf_models.py        # Pydantic モデル参照
├── docs/                     # 正式設計仕様書・マニュアル・ガイド
│   ├── TANUKI_Chronicle_Architecture_v0.1.md
│   ├── EBNF_Graph_Visualization_Spec_v0.1.md
│   ├── EBNF_CLI_Workbench_Manual_v0.1.md
│   ├── EBNF_Grammar_Audit_Best_Practices_Guide.md
│   └── TANUKI Chronicle 要求定義仕様書（v0.1）.md
├── tests/                    # ユニットテスト & ベンチマーク
│   ├── test_models.py
│   ├── test_cas.py
│   ├── test_storage.py
│   ├── test_logger.py
│   ├── test_trace.py
│   ├── test_benchmark.py
│   └── test_ebnf.py          # EBNF・監査・1kルールストレステスト (全44件)
├── pyproject.toml
└── README.md
```

---

## 🚀 クイックスタート

### 1. EBNF CLI の利用 (`tanuki-ebnf`)

```bash
# 文法の静的監査（左再帰・孤立規則・未定義参照のチェック）
python3 -m tanuki_chronicle.ebnf.cli audit grammars/json.ebnf

# レールロード・ダイアグラム（純SVG）の生成
python3 -m tanuki_chronicle.ebnf.cli generate grammars/lyrics.ebnf --format svg --rule Song -o song.svg

# インタラクティブ Web ワークベンチ（スタンドアロンHTML）の生成とプレビュー
python3 -m tanuki_chronicle.ebnf.cli view grammars/json.ebnf -o json_workbench.html --open
```

### 2. Python コードからの EBNF 利用

```python
from tanuki_chronicle.ebnf import (
    parse_ebnf,
    audit_grammar,
    generate_railroad_svg,
    generate_html_workbench,
)

grammar = parse_ebnf("""
@entry Song;
Song   ::= Header, { Section } ;
Header ::= "TITLE:", StringLiteral ;
Section::= "[", SectionName, "]" ;
""")

# 5-Pass 監査の実行
report = audit_grammar(grammar)
print(f"Grammar Valid: {report.is_valid}, Layers: {len(report.strata_layers)}")

# レールロード SVG の生成
svg_str = generate_railroad_svg(grammar, rule_name="Song")

# インタラクティブ Web ワークベンチ HTML の生成
html_content = generate_html_workbench(grammar, report=report)
```

### 3. Chronicle 実行トレース＆成果物系譜の記録

```python
from tanuki_chronicle import ChronicleLogger, CASStore, get_storage

storage = get_storage("jsonl", runs_dir=".chronicle/runs")
cas = CASStore(base_dir=".chronicle/artifacts")
logger = ChronicleLogger(
    run_id="run-task-001",
    stage_id=1,
    agent_id="agent-mizore",
    agent_name="稲村ヶ崎みぞれ",
    storage=storage,
    cas=cas
)

logger.task_init(title="EBNF解析タスク")
with logger.trace_tool("ebnf_parse", arguments={"file": "json.ebnf"}) as tool_ctx:
    tool_ctx.set_result(summary="Parsed successfully")

art_node, event = logger.record_artifact(
    name="grammar_ast.json",
    content='{"rules": ...}',
    mime_type="application/json"
)
logger.task_completed(summary="Completed", output_artifact_ids=[art_node.artifact_id])
```

---

## 🧪 テストの実行

```bash
python3 -m unittest discover -s tests -v
```

---

## 📚 関連ドキュメント
- [EBNF グラフ可視化データモデル・IRおよび静的文法監査アーキテクチャ仕様書 (v0.1)](docs/EBNF_Graph_Visualization_Spec_v0.1.md)
- [EBNF Parser / Auditor / Workbench 操作マニュアル (v0.1)](docs/EBNF_CLI_Workbench_Manual_v0.1.md)
- [EBNF 文法設計・可視化・静的監査 ベストプラクティスガイド](docs/EBNF_Grammar_Audit_Best_Practices_Guide.md)
- [TANUKI Chronicle アーキテクチャ設計仕様書 (v0.1)](docs/TANUKI_Chronicle_Architecture_v0.1.md)
- [TANUKI Chronicle 要求定義仕様書 (v0.1)](docs/TANUKI%20Chronicle%20要求定義仕様書（v0.1）.md)
