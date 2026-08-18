# EBNF Parser / Auditor / Workbench 操作マニュアル (v0.1)

> **執筆・監修:** 真名瀬しおり（ナレッジ司書 兼 ドキュメント管理者）  
> **対象プロジェクト:** TANUKI Chronicle（知識と仮説の世界樹システム）  
> **ステータス:** 正式マニュアル（v0.1）  
> **日付:** 2026-08-18  

---

## 1. 概要

`tanuki_chronicle.ebnf` は、拡張バッカス・ナウア記法（EBNF）文法定義のパース、静的文法監査（左再帰・循環・到達不能・未定義シンボル検知）、マルチ形式プロジェクション（Railroad Diagram SVG / Graphviz DOT / Mermaid.js / JSON AST）、およびインタラクティブWebワークベンチの生成を提供する包括的な構文解析・可視化ツールキットです。

本ツールは純Python（ゼロ外部バイナリ依存）で設計されており、CI/CDパイプライン、CLIツール、Webフロントエンド、Pythonライブラリのいずれからも容易に呼び出して利用できます。

```text
+-----------------------------------------------------------------------------+
|                          EBNF Core Pipeline                                 |
+-----------------------------------------------------------------------------+
| [EBNF Source] -> [Parser & AST] -> [Static Auditor] -> [Multi-Generators]  |
|                                                          |                  |
|   - W3C / ISO-14977       - Pydantic v2 IR    - Pass 1: Nullability         |
|   - Directive / @entry    - SourceSpan        - Pass 2: Left Recursion      |
|   - Comments / Suffix     - Type Safety       - Pass 3: Dead Rules          |
|                                               - Pass 4: Dangling Symbols    |
|                                               - Pass 5: Tarjan SCC & Rank   |
|                                                          |                  |
|               +------------------+-----------------------+                  |
|               |                  |                       |                  |
|               v                  v                       v                  v
|      [Railroad SVG]       [Graphviz DOT]          [Mermaid.js]        [HTML Workbench]
|      - Composable Block   - Dependency DAG        - stateDiagram-v2   - Responsive UI
|      - High Legibility    - SCC Clustering        - graph TD          - Live Preview
+-----------------------------------------------------------------------------+
```

---

## 2. CLI コマンドリファレンス

本パッケージは `tanuki-ebnf` または `python3 -m tanuki_chronicle.ebnf.cli`（または `tanuki-chronicle ebnf`）として実行可能です。

```bash
# 基本構文
tanuki-ebnf <sub-command> [options] <ebnf-file>
```

### 2.1 `parse` サブコマンド

EBNF文法定義ファイルを解析し、構文規則の一覧・参照関係・エントリポイント、または完全な抽象構文木（AST）JSONを出力します。

```bash
# 基本的な解析サマリーの表示
python3 -m tanuki_chronicle.ebnf.cli parse grammars/json.ebnf

# 完全なAST JSONを標準出力に出力
python3 -m tanuki_chronicle.ebnf.cli parse grammars/json.ebnf --ast

# AST JSONをファイルに保存
python3 -m tanuki_chronicle.ebnf.cli parse grammars/json.ebnf --ast -o dist/json_ast.json
```

#### オプション一覧
| オプション | 短縮 | 型 | 説明 |
| :--- | :--- | :--- | :--- |
| `ebnf_file` | - | `str` | 入力となるEBNF文法ファイルパス（必須） |
| `--ast` | - | flag | 構文サマリーの代わりに完全なAST JSONを出力 |
| `--output` | `-o` | `str` | 出力先ファイルパス（省略時は標準出力） |

---

### 2.2 `audit` サブコマンド

文法に対する **5-Pass 静的文法監査** を実行し、左再帰（直接・Nullable隠蔽型・相互再帰閉路）、到達不能規則（Dead Rules）、未定義シンボル（Dangling References）、強連結成分（SCC）、およびトポロジカル階層分類（Stratification Leveling）を診断します。

```bash
# 標準監査の実行（診断結果と階層サマリーを表示）
python3 -m tanuki_chronicle.ebnf.cli audit grammars/lyrics.ebnf

# 監査レポート全体を構造化JSONとして出力
python3 -m tanuki_chronicle.ebnf.cli audit grammars/challenge.ebnf --json -o audit_report.json
```

#### 終了ステータスコード
- `0`: 監査成功（エラーなし。警告が存在する場合も `0` で終了）
- `1`: エラー検出（直接左再帰、相互左再帰、未定義シンボル等が存在）

#### 出力例
```text
=== EBNF Static Grammar Audit: grammars/dead_and_dangling.ebnf ===
Audit Status:    FAILED (ERRORS DETECTED)
Rules Audited:   4
Entry Point:     Program
SCC Clusters:    0
Dead Rules:      1 ['DeadRule']
Dangling Syms:   1 ['MissingLexerToken']
Stratum Layers:  3 levels

Diagnostics (2):
  [ERROR] E004_DANGLING_SYMBOL in 'Number': Undefined rule reference 'MissingLexerToken' in rule 'Number'
    Suggested Fix: Define rule 'MissingLexerToken = ...;' or verify spelling.
  [WARNING] W001_DEAD_RULE in 'DeadRule': Rule 'DeadRule' is unreachable from entry point 'Program'
    Suggested Fix: Connect 'DeadRule' to the entry grammar or remove it if unused.
```

---

### 2.3 `generate` サブコマンド

EBNF文法から各種ビジュアル表現（Railroad SVG / Graphviz DOT / Mermaid / JSON）を生成します。

```bash
# 1. 特定ルールのレールロード・ダイアグラム（純SVG）を生成
python3 -m tanuki_chronicle.ebnf.cli generate grammars/lyrics.ebnf \
  --format svg --rule Song -o dist/song_railroad.svg

# 2. 全ルール依存関係DAG（Graphviz DOT形式）を生成
python3 -m tanuki_chronicle.ebnf.cli generate grammars/json.ebnf \
  --format dot -o dist/json_deps.dot

# 3. Mermaid 形式（依存グラフまたはレールロード図）を生成
python3 -m tanuki_chronicle.ebnf.cli generate grammars/lyrics.ebnf \
  --format mermaid --rule Song -o dist/song.mmd

# 4. JSON 形式（AST & IR & レポート統合）を生成
python3 -m tanuki_chronicle.ebnf.cli generate grammars/lyrics.ebnf \
  --format json -o dist/lyrics_bundle.json
```

#### オプション一覧
| オプション | 短縮 | 型 | デフォルト | 説明 |
| :--- | :--- | :--- | :--- | :--- |
| `ebnf_file` | - | `str` | - | 入力EBNFファイルパス |
| `--format` | `-f` | `choice` | `svg` | 出力形式 (`svg`, `dot`, `mermaid`, `json`) |
| `--rule` | `-r` | `str` | `None` | レールロード生成対象の特定ルール名（省略時はエントリまたは第1ルール） |
| `--output` | `-o` | `str` | `stdout` | 出力先ファイルパス |

---

### 2.4 `view` サブコマンド

静的監査結果、レールロードSVG、Mermaid/DOTグラフ、ASTツリーを1つのHTMLファイルに集約した **スタンドアロン型インタラクティブWebワークベンチ** を生成します。

```bash
# HTML ワークベンチを生成
python3 -m tanuki_chronicle.ebnf.cli view grammars/lyrics.ebnf -o dist/lyrics_workbench.html

# 生成後、既定のWebブラウザで即座にプレビュー
python3 -m tanuki_chronicle.ebnf.cli view grammars/json.ebnf -o dist/json_workbench.html --open
```

---

## 3. 出力プロジェクション仕様

### 3.1 レールロード・ダイアグラム（SVG）
- **数理モデル**: `Composable Railroad Block IR` による代数配置。
- **特徴**: 
  - 終端トークン（緑系角丸矩形）、非終端ルール（青系角丸矩形）、分岐結合（ベジエ曲線 `M ... C ...`）の数学的整流化。
  - レスポンシブ `viewBox` 設定により、ブラウザ拡大・縮小でも鮮明に描画。

### 3.2 ルール依存関係DAG（DOT & Mermaid）
- **階層化**: Tarjan SCCアルゴリズムに基づく再帰クラスタの囲い込み（`subgraph cluster_scc_X`）。
- **トポロジカルランク**: 語彙層（Rank 0: Lexer）から最上位（Rank N: Entry/Document）への整流化表示。
- **診断アノテーション**: 孤立ルール（黄色ハイライト）、エラーノード（赤色枠線）の視覚的強調。

---

## 4. インタラクティブ Web ワークベンチ機能

生成されるHTMLワークベンチ（`tanuki-ebnf view`）には以下のUI機能が組み込まれています。

1. **ルールナビゲーション・サイドバー**:
   - 文法内の全ルールをランク順・アルファベット順に一覧。
   - エントリポイント（`Entry`）、語彙（`Lexer`）、再帰クラスタ（`SCC`）、孤立規則（`Dead`）のバッジ表示。
   - クリックによる即時ルール切り替え。
2. **マルチタブ・メインビューア**:
   - **Railroad SVG**: 選択ルールの高品質ベクター線路図（インラインSVG・SVGコードコピー機能付き）。
   - **Dependency Graph**: 文法全体のMermaid / DOTダイアグラム（ズーム・パン対応）。
   - **Audit & Diagnostics**: 5-Pass監査結果、階層レイヤー、未定義・孤立規則、エラーと修正サジェストの閲覧。
   - **AST Inspector**: シンタックスハイライト付きJSON ASTツリー。
   - **Source Code**: 生のEBNFソースと行番号表示。
3. **スタンドアロン動作**:
   - CDN依存やローカルサーバー起動なしで、単一の `.html` ファイルをブラウザで開くだけで完全動作。

---

## 5. Python API 連携リファレンス

PythonスクリプトやFastAPI等のWebアプリケーションから直接利用するための高水準APIが公開されています。

```python
from tanuki_chronicle.ebnf import (
    parse_ebnf,
    audit_grammar,
    generate_railroad_svg,
    generate_dot,
    generate_mermaid,
    generate_html_workbench,
)

# 1. EBNF文字列のパース
grammar_text = """
@entry Song;
Song   ::= Header, { Section } ;
Header ::= "TITLE:", StringLiteral ;
Section::= "[", SectionName, "]" ;
"""
grammar = parse_ebnf(grammar_text, filename="song.ebnf")

# 2. 静的文法監査の実行
report = audit_grammar(grammar)
print(f"Is Valid: {report.is_valid}")
for diag in report.diagnostics:
    print(f"[{diag.severity}] {diag.code}: {diag.message}")

# 3. レールロードSVGの生成
svg_code = generate_railroad_svg(grammar, rule_name="Song")

# 4. 依存DAG（DOT形式）の生成
dot_code = generate_dot(grammar, report=report)

# 5. インタラクティブHTMLワークベンチの生成
html_content = generate_html_workbench(grammar, report=report)
with open("workbench.html", "w", encoding="utf-8") as f:
    f.write(html_content)
```

---

## 6. CI/CD パイプライン統合例

GitHub Actions 等のCIワークフローで文法の妥当性を自動検証するステップの構成例です。

```yaml
name: EBNF Grammar Validation

on:
  push:
    paths:
      - 'grammars/**.ebnf'
  pull_request:
    paths:
      - 'grammars/**.ebnf'

jobs:
  audit-grammars:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Install TANUKI Chronicle
        run: pip install -e ./tanuki-chronicle
      - name: Audit EBNF Grammars
        run: |
          for f in grammars/*.ebnf; do
            echo "Auditing $f..."
            tanuki-ebnf audit "$f" || exit 1
          done
```
