# 🌲 TANUKI Chronicle

**TANUKI Chronicle（知識と仮説の世界樹システム）** は、マルチエージェント協調環境における思考・推論・ツール呼出・成果物の全ライフサイクルを **Merkle DAG（有向非巡回グラフ）** として結晶化し、因果の完全な可逆性と系譜追跡（Lineage Tracking）を実現するコアデータプレーンです。

---

## 🌟 主な機能

1. **3層アーキテクチャの完全実装**:
   - **Layer 1 (Event Log)**: 追記専用（Append-Only）の不変イベントログ（ストリーミング `.jsonl` / SQLite）。
   - **Layer 2 (Execution Trace)**: 因果関係（Causal DAG）とステージ・エージェント間のスパン管理。
   - **Layer 3 (Artifact Lineage)**: SHA-256 CAS（Content-Addressable Storage）による成果物系譜の決定論的追跡。

2. **低侵襲・高エルゴノミクス記録API (`ChronicleLogger`)**:
   - `with logger.trace_tool("search", args) as ctx:` による自動所要時間計測・エラー捕捉。
   - `logger.record_artifact(name, content)` による自動CASハッシュ計算と系譜リンク。
   - `logger.stage_transition()`, `logger.agent_invoked()`, `logger.record_hypothesis_branch()`, `logger.record_failure()` など。

3. **マルチストレージ対応**:
   - **JSONL Backend**: 高速追記・ストリーミング処理（>350,000 events/sec）。
   - **SQLite Backend**: 豊富なインデックス検索とリレーショナル結合（>65,000 inserts/sec, >200,000 queries/sec）。
   - **Dual Backend**: JSONLの不変性とSQLiteの高速クエリを両立。

4. **CLI & トレースビジュアライザ**:
   - Mermaid フローチャート出力
   - 実行要約 Markdown レポート生成
   - 成果物逆引き系譜探索（Merkle DFS）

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
│   └── storage/              # ストレージバックエンド
│       ├── __init__.py       # DualStorageBackend & get_storage()
│       ├── base.py           # StorageBackend 抽象基底クラス
│       ├── jsonl.py          # Append-Only JSON Lines バックエンド
│       └── sqlite.py         # SQLite リレーショナルバックエンド
├── schemas/                  # スキーマ定義・仕様
│   ├── event_schema.json     # JSON Schema (Draft 2020-12)
│   ├── types.ts              # TypeScript 型定義
│   └── models.py             # Python 型定義参照
├── docs/                     # アーキテクチャ・要求定義仕様書
│   ├── TANUKI_Chronicle_Architecture_v0.1.md
│   └── TANUKI Chronicle 要求定義仕様書（v0.1）.md
├── tests/                    # ユニットテスト & ベンチマーク
│   ├── test_models.py
│   ├── test_cas.py
│   ├── test_storage.py
│   ├── test_logger.py
│   ├── test_trace.py
│   └── test_benchmark.py
├── pyproject.toml
└── README.md
```

---

## 🚀 クイックスタート

### 1. Python コードからの利用

```python
from tanuki_chronicle import ChronicleLogger, CASStore, get_storage

# ロガーの初期化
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

# タスク開始
logger.task_init(title="ユーザー分析タスク")

# ツール実行の自動計測
with logger.trace_tool("data_analysis", arguments={"dataset": "users.csv"}) as tool_ctx:
    # ツール処理
    tool_ctx.set_result(summary="10,000件のデータを分析完了")

# 成果物の保存と系譜記録（SHA-256 CAS）
art_node, event = logger.record_artifact(
    name="analysis_report.md",
    content="# 分析レポート\n...",
    mime_type="text/markdown"
)

# ステージ遷移
logger.stage_transition(new_stage_id=2, reason="分析完了のため実装へ移行")

# タスク完了
logger.task_completed(summary="すべての処理が正常終了しました", output_artifact_ids=[art_node.artifact_id])
```

### 2. トレースの可視化と系譜探索

```python
from tanuki_chronicle import TraceAnalyzer, get_storage

storage = get_storage("jsonl", runs_dir=".chronicle/runs")
analyzer = TraceAnalyzer.from_storage(storage, "run-task-001")

# Markdown レポート
print(analyzer.to_summary_markdown())

# Mermaid DAG グラフ
print(analyzer.to_mermaid_dag())

# 成果物の因果逆引き探索
lineage_events = analyzer.get_lineage_for_artifact(art_node.artifact_id)
```

### 3. CLI & 世界樹 Web ダッシュボード

```bash
# 🌲 インタラクティブ世界樹 Web ダッシュボードの起動
python3 -m tanuki_chronicle dashboard --port 8080 --open

# 📄 ポータブルな単一HTMLレポートのエクスポート（オフライン完全対応）
python3 -m tanuki_chronicle export-html run-task-001 --output dashboard.html

# 実行一覧の表示
python3 -m tanuki_chronicle runs

# トレース要約レポートの表示
python3 -m tanuki_chronicle trace run-task-001

# Mermaid DAG 形式で出力
python3 -m tanuki_chronicle trace run-task-001 --format mermaid

# トレース整合性とDAGの検証
python3 -m tanuki_chronicle verify run-task-001
```

---

## 🌲 世界樹 Web ダッシュボード (World Tree Dashboard)

Vanilla CSS / SVG / Canvas による洗練されたグラフィカルUIを標準搭載しています。

1. **インタラクティブ DAG 系統樹キャンバス**:
   - スムーズなズーム・パン、ミニマップ（Minimap）、レイアウト方向切り替え（縦/横）。
   - エージェント、ツール呼出、仮説分岐、成果物、失敗知識ごとの美しいアイコン・状態バッジ。
2. **詳細インスペクタ & タイムライン**:
   - 4ペイン切り替え（基本メタデータ、Tool引数/出力/所要時間、仮説・世界樹コンテキスト・反証ノート、CAS成果物プレビュー）。
   - 時系列イベントストリーム & ステージ別サマリー。
3. **成果物系譜（Artifact Lineage）トレーサー**:
   - 成果物ノードを選択すると、親となる情報源・ツール呼出・仮説ルートを光彩ハイライトし、不要ノードを透過。
4. **ゼロ外部依存 & ポータブル**:
   - Python 標準ライブラリのみで起動する高速 REST API サーバー。
   - `export-html` による配布可能な単一スタンドアロン HTML 生成。

---

## 🧪 テストの実行

```bash
python3 -m unittest discover -s tests -v
```

