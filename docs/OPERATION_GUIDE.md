# 🌲 TANUKI Chronicle 実運用・書庫連携ガイド (Operation & Vault Guide)

> **執筆・監修:** 真名瀬しおり (System Architecture Reviewer)  
> **対象バージョン:** v0.1.0  
> **最終更新:** 2026-08-15  

---

## 1. 概要と基本原則

**TANUKI Chronicle** は、マルチエージェント協調環境におけるイベント追跡（Layer 1）、因果DAGトレース（Layer 2）、および CAS成果物系譜（Layer 3）を管理するコアデータプレーンです。

実運用においては、エージェントが記録したトレースおよび生成成果物を **書庫（Documents Vault / TANUKI Knowledge Base）** へ整然と同期し、AST知識木（`knowledge.db` / `knowledge.bin`）のインデックス対象として差分反映させることで、将来のセッション再開（Session Resume）および仮説世界樹探索を実現します。

---

## 2. 書庫（Documents Vault）格納ポリシーと命名規則

Chronicle から書庫へのエクスポート・同期は、以下のディレクトリ構造および命名規則に厳密に準拠します。

```text
PyProjects/Documents/
├── Archive/
│   ├── Devlog/
│   │   ├── YYYY/
│   │   │   └── MM/
│   │   │       └── 開発日誌_YYYYMMDD_<タイトル>.md   # Format v2 Markdown (RAG対象)
│   │   └── Devlog_Index.md                          # 日誌インデックス (RAG除外)
│   └── Telemetry/
│       └── telemetry_YYYYMMDD_HHMMSS_<run_id>.json  # 実行メトリクス JSON (監査・分析用)
├── Technical/                                       # 技術仕様・検証結果
└── documents_rag_policy.yaml                        # RAGコンパイルポリシー単一の正
```

### 2.1 開発日誌 (Devlog) のフォーマット規約 (Format v2)
書庫に格納される開発日誌は、`TanukiJournal` 共通仕様（Format v2）を満たし、末尾に改ざん検知用の SHA-256 Tanuki-Hash を付与します。

```markdown
# 🐾 開発日誌_20260815_タイトル

## 📅 メタ
- 記録日: 2026-08-15
- スコープ: PyProjects
- セッション種別: 実装
- Chronicle Run ID: `run-task-123`

## 🌟 概要
概要説明...

## 🛠 変更
- 変更点1
- 変更点2

## ✅ 検証
- 検証結果...

## ⚠️ 決定・制約
- 設計決定事項...

## 🚀 次回
- 次のアクション...

---
<!-- Tanuki-Hash: a1b2c3d4e5f6... -->
```

### 2.2 テレメトリログ (Telemetry) の規約
実行スパン、ステージ別サマリ、ツール呼出回数・レイテンシ、成果物生成数を集約した JSON を出力します。

---

## 3. 実運用手順 (Operational Workflows)

### 3.1 Python コードからの自動同期

ワークフロー完了時に `VaultExporter` を利用して書庫への同期と AST コンパイルを実行します。

```python
from tanuki_chronicle import ChronicleLogger, TraceAnalyzer, VaultExporter, get_storage

# 1. ロガー初期化とタスク実行
storage = get_storage("jsonl")
logger = ChronicleLogger(run_id="run-20260815-001", agent_name="真名瀬しおり", storage=storage)

logger.task_init(title="認証基盤リファクタリング")
with logger.trace_tool("refactor_auth", {"module": "auth"}) as ctx:
    ctx.set_result(summary="JWT検証処理を高速化")
logger.task_completed(summary="リファクタリング完了")

# 2. 書庫へのエクスポートとAST知識ベース同期
analyzer = TraceAnalyzer.from_storage(storage, "run-20260815-001")
exporter = VaultExporter()

# Devlog の自動生成 & Devlog_Index.md への登録
devlog_path = exporter.export_devlog(
    trace_or_analyzer=analyzer,
    title="認証基盤リファクタリング",
    changes=["JWT検証の高速化", "エラーハンドリングの共通化"],
    verify="- ユニットテスト全件通過\n- ベンチマーク 15% 改善",
    update_index=True,
    run_compiler=True,  # tanuki-compiler を自動起動して knowledge.db を更新
)
print(f"✓ Devlog exported to: {devlog_path}")

# Telemetry JSON の出力
telemetry_path = exporter.export_telemetry(analyzer)
print(f"✓ Telemetry exported to: {telemetry_path}")
```

### 3.2 CLI からのログ参照・書庫同期

```bash
# 1. 記録された実行一覧の確認
python3 -m tanuki_chronicle runs

# 2. 特定の実行トレースを Markdown レポート形式で確認
python3 -m tanuki_chronicle trace run-20260815-001

# 3. Mermaid DAG 形式で因果グラフを出力
python3 -m tanuki_chronicle trace run-20260815-001 --format mermaid

# 4. トレースのDAG整合性検証
python3 -m tanuki_chronicle verify run-20260815-001

# 5. 書庫（Devlog + Telemetry）への一括同期 & AST コンパイル
python3 -m tanuki_chronicle sync-vault run-20260815-001 \
    --title "認証基盤リファクタリング" \
    --change "JWT検証高速化" \
    --verify "ユニットテスト 100% 通過" \
    --compile
```

---

## 4. TANUKI AST 知識ベース同期の仕組み

```mermaid
sequenceDiagram
    autonumber
    actor Agent as Coding Agent
    participant TC as TANUKI Chronicle (Layer 1-3)
    participant VE as VaultExporter
    participant Vault as Documents/Archive/Devlog
    participant TCMP as tanuki-compiler (Rust)
    participant KDB as knowledge.db / knowledge.bin

    Agent->>TC: record_event() / trace_tool() / record_artifact()
    Note over TC: Append-Only JSONL & CAS (SHA-256)
    Agent->>VE: export_devlog() / sync_vault()
    VE->>Vault: 開発日誌_YYYYMMDD_<Title>.md 書込み (Format v2 + Tanuki-Hash)
    VE->>Vault: Devlog_Index.md リンク追記
    VE->>TCMP: cargo run --bin tanuki-compiler -- compile
    TCMP->>Vault: 差分スキャン & Markdown パース (Flat-AST)
    TCMP->>KDB: AST知識木パッキング & ベクトルインデックス更新
    TCMP-->>VE: 成功 (exit code 0)
    VE-->>Agent: 同期完了通知
```

---

## 5. トラブルシューティングガイド (Troubleshooting Guide)

| 症状 / エラー | 考えられる原因 | 対処方法 |
| :--- | :--- | :--- |
| **`No runs found in storage`** | `runs_dir` パスが未指定、または異なるディレクトリを参照している。 | `--runs-dir .chronicle/runs` を明示的に指定して確認してください。 |
| **`DAG Topological Sort FAILED`** | イベント親ID（`parent_event_ids`）に循環参照または存在しないIDが含まれている。 | `tanuki-chronicle verify <run_id>` でエラー箇所を特定し、循環リンクを解消してください。 |
| **`Devlog Tanuki-Hash mismatch`** | 日誌ファイルを手動編集した際に Tanuki-Hash の再計算が行われていない。 | `python3 -m tanuki_chronicle export-devlog ...` を再実行するか、TanukiJournal ツールで再ハッシュしてください。 |
| **`tanuki-compiler` が差分を認識しない** | ファイル配置パスが `documents_rag_policy.yaml` のコンパイル対象外（例: `InBox/`, `Legacy/`）になっている。 | ファイルが `Documents/Archive/Devlog/` または `Documents/Technical/` 配下に正しく配置されているか確認してください。 |
| **SQLite ロック競合 (`database is locked`)** | 複数プロセスが同時に書き込みロックを保持している。 | `DualStorageBackend` または `JsonlStorageBackend` を使用して書き込みをストリーミング化し、読み取り専用で SQLite を利用してください。 |
| **CAS ハッシュ不整合 (`Hash mismatch`)** | 成果物ファイルが外部プロセスにより直接改変された。 | CAS ディレクトリ内のファイルを直接編集せず、常に `logger.record_artifact()` 経由で新しいハッシュとして記録してください。 |

---

## 6. アーキテクチャレビュー総括

本連携機構は、以下の4大設計基準を厳格に遵守して構築されています。

1. **アーキテクチャの統一性:** Chronicle コア（Layer 1/2/3）と書庫連携（VaultExporter）が疎結合なレイヤーとして明確に分離されている。
2. **データとプロトコルの整合性:** Pydantic v2 モデル、Format v2 Devlog（Tanuki-Hash付与）、および Telemetry JSON の間で曖昧さのない型整合性を担保。
3. **単一責任原則の遵守:** ロギング、DAG解析、書庫同期、ASTコンパイルの各モジュールが単一の責務に集中。
4. **境界とインターフェース:** CLI および Python API の入出力インターフェースが明確に型定義・テストされている。
