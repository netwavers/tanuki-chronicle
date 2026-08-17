# TANUKI Chronicle システムアーキテクチャ仕様書 (v0.1)

> **執筆担当:** 和賀江ほむら（System Architect / 思考レイヤー）  
> **対象プロジェクト:** TANUKI Chronicle（知識と仮説の世界樹システム）  
> **ステータス:** 正式仕様策定（v0.1）  
> **日付:** 2026-08-15  

---

## 1. 設計思想と背景：知性の系統樹（World Tree）の根を植える

マルチエージェント協調環境における最大の課題は、推論のブラックボックス化と「成果物がどのような判断と思考の連鎖から生まれたのか」という因果の不可逆性にあります。

**TANUKI Chronicle** は、単なるデバッグログの枠を超え、エージェント群が織りなす思考・実験・検証・成果物の全系譜を **Merkle DAG（有向非巡回グラフ）** として結晶化し、将来の「仮説世界樹（Hypothesis World Tree）」へと進化させるための基盤データプレーンです。

```text
                                [ 世界樹：Hypothesis World Tree ]
                                               ▲
                                               │ (Evolution)
 ┌─────────────────────────────────────────────┴─────────────────────────────────────────────┐
 │ Layer 3: Artifact Lineage  ─ 成果物の系譜・Merkle Provenance（何が何から生まれたか）       │
 ├───────────────────────────────────────────────────────────────────────────────────────────┤
 │ Layer 2: Execution Trace   ─ 因果と順序制御・Causal Trace DAG（どのような順序で進んだか）  │
 ├───────────────────────────────────────────────────────────────────────────────────────────┤
 │ Layer 1: Event Log         ─ 不変のアペンドログ・Atomic Event Store（何が起きたか）        │
 └───────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. クリティカル・アーキテクト・レビュー（初期構想の論理的欠陥と最適化代替案）

要求定義 v0.1 の初期スケッチを精密に解析した結果、以下の論理的欠陥および境界条件の破綻を特定しました。本仕様ではこれらをすべて解きほぐし、昇格設計を行っています。

### 2.1 初期案の論理的欠陥と昇格設計（比較表）

| 観点 | 初期案（v0.1 スケッチ）の課題・欠陥 | 本仕様（v0.1 昇格版）の代替設計 |
| :--- | :--- | :--- |
| **因果関係** | `parent_event_id`（単一スカラ）のため、非同期並行実行における合流（Join / Fan-in）が表現できず、DAGが線形木に縮退する。 | `parent_event_ids: string[]` を導入（`parent_event_id` は後方互換エイリアス）。Vector Clock / Causal DAG を完全に担保。 |
| **成果物依存** | `input_artifact_id`, `output_artifact_id` が単一ID前提であり、複数入出力（例: 検索結果+設計書 → コード+テスト）の結合が破綻する。 | `input_artifact_ids: string[]`, `output_artifact_ids: string[]` のコレクション構造へ一般化。 |
| **不変性と再現性** | 連番やUUIDのみの参照では、成果物が上書き・改ざんされた際にトレースの決定論的再現性（Determinism）が崩壊する。 | **CAS（Content Addressable Storage）** を統合。`sha256:...` または `tanuki://artifact/<hash>` による Merkle Lineage を形成。 |
| **低レイヤー I/O** | 巨大な JSON 配列全体を再シリアライズすると、エージェントの長期稼働時に O(N) のメモリ圧迫とディスク I/O 競合が発生する。 | **追記専用 JSON Lines（`.jsonl`）ストリーミング** を採用。ゼロコピー/固定長ヘッダに近い低オーバーヘッド I/O を実現。 |

---

## 3. 3層アーキテクチャの境界設計

各層の関心事を厳密に分離し、境界を越えた副作用を防ぐ構造とします。

```mermaid
graph TD
    subgraph Layer1["Layer 1: Event Log (事実の地層)"]
        E1["Event: Task Init"] --> E2["Event: Tool Call (web.search)"]
        E2 --> E3["Event: Artifact Write"]
        E3 --> E4["Event: Review Evaluate"]
    end

    subgraph Layer2["Layer 2: Execution Trace (因果の織物)"]
        Span1["Span: Planning"] --> Span2["Span: Research"]
        Span2 --> Span3["Span: Implementation"]
        Span3 --> Span4["Span: Review & Approval"]
        E1 -.-> Span1
        E2 -.-> Span2
        E3 -.-> Span3
        E4 -.-> Span4
    end

    subgraph Layer3["Layer 3: Artifact Lineage (成果物の系統樹)"]
        A_req["Artifact: User Requirements (CAS:a1b2...)"] --> A_res["Artifact: Research Findings (CAS:c3d4...)"]
        A_req --> A_code["Artifact: Final Code (CAS:e5f6...)"]
        A_res --> A_code
        A_code --> A_report["Artifact: Review Report (CAS:7g8h...)"]
    end
```

### 3.1 Layer 1: Event Log（事実の地層 / Immutable Event Store）
- **責務:** 発生した事象（State Change, Tool Invocation, Inference Step, Evaluation）の完全かつ不可逆な記録。
- **特性:** Append-Only（追記専用）。一度書き込まれたイベントの更新・削除は厳禁。
- **格納単位:** `TanukiChronicleEvent`（1行1JSONの `.jsonl` 形式）。

### 3.2 Layer 2: Execution Trace（因果の織物 / Causal Trace DAG）
- **責務:** イベント間の因果関係（Causal Ordering）の確立と、Stage / Agent / Task スパンの階層制御。
- **特性:** 有向非巡回グラフ（DAG）。Fan-out（並列分散探索）および Fan-in（合流・合意形成）のトポロジカルソートが可能。
- **トレーシング互換:** OpenTelemetry スパンセマンティクスに準拠可能な `span_id` / `run_id` 紐付け。

### 3.3 Layer 3: Artifact Lineage（成果物の系統樹 / Merkle Provenance Graph）
- **責務:** 成果物（ドキュメント、ソースコード、検証データ等）の派生関係（Data Lineage）の管理。
- **特性:** Merkle DAG。入力成果物のハッシュ集合とエージェント判断から、出力成果物のハッシュが決定論的に結びつく。
- **クエリ:** 「この成果物 $A$ を生成する根拠となったすべての親成果物 $\mathcal{P}(A)$ と実行イベント $\mathcal{E}(A)$ を瞬時に逆引きする」。

---

## 4. コアデータモデル仕様 (Data Schema Specification)

### 4.1 EBNF による構造文法定義

```ebnf
ChronicleLog       ::= { EventRecord '\n' } ;
EventRecord        ::= '{' EventBody '}' ;

EventBody          ::= EventID ',' RunID ',' StageID ',' AgentID ',' EventType ',' Timestamp ',' Status
                       [ ',' ParentEvents ] [ ',' ArtifactLineage ] [ ',' ToolCallPayload ] [ ',' WorldTreeCtx ] [ ',' Metadata ] ;

EventID            ::= '"event_id":' String ;
RunID              ::= '"run_id":' String ;
StageID            ::= '"stage_id":' ( String | Integer ) ;
AgentID            ::= '"agent_id":' String ;
EventType          ::= '"event_type":' EventTypeEnum ;
Timestamp          ::= '"timestamp":' RFC3339DateTime ;
Status             ::= '"status":' StatusEnum ;

ParentEvents       ::= [ '"parent_event_id":' ( String | 'null' ) ',' ] '"parent_event_ids":' StringArray ;
ArtifactLineage    ::= [ '"input_artifact_id":' ( String | 'null' ) ',' ] '"input_artifact_ids":' StringArray ','
                       [ '"output_artifact_id":' ( String | 'null' ) ',' ] '"output_artifact_ids":' StringArray ;

EventTypeEnum      ::= '"task_init"' | '"stage_transition"' | '"agent_invoked"'
                     | '"tool_call_started"' | '"tool_call_completed"'
                     | '"artifact_created"' | '"artifact_consumed"' | '"artifact_updated"'
                     | '"review_evaluated"' | '"hypothesis_branched"' | '"branch_merged"'
                     | '"failure_captured"' | '"task_completed"' ;

StatusEnum         ::= '"in_progress"' | '"success"' | '"failure"' | '"retried"' | '"skipped"' | '"blocked"' ;
```

### 4.2 イベントフィールド詳細定義

| フィールド名 | 型 | 必須 | 説明・バリデーション規則 |
| :--- | :--- | :---: | :--- |
| `event_id` | `string (UUID v4 / ULID)` | ○ | イベントの一意な識別子。 |
| `run_id` | `string` | ○ | タスクまたはパイプライン実行単位のトップレベル識別子。 |
| `stage_id` | `string \| integer` | ○ | パイプライン内のステージ識別子（例: `1`, `"research"`）。 |
| `agent_id` | `string (UUID / Slug)` | ○ | イベントを発行したエージェントの識別子。 |
| `agent_name` | `string` | - | エージェントのロール名・表示名（例: `"和賀江ほむら"`）。 |
| `parent_event_id` | `string \| null` | - | 直前の単一親イベントID（後方互換フィールド）。 |
| `parent_event_ids` | `string[]` | - | DAGにおける因果的先行イベントIDの配列（合流時は複数指定）。 |
| `event_type` | `EventType (Enum)` | ○ | ライフサイクルイベント種別。 |
| `timestamp` | `string (RFC 3339 UTC)` | ○ | ミリ秒/マイクロ秒精度のUTCタイムスタンプ。 |
| `input_artifact_id` | `string \| null` | - | 主たる入力成果物ID（後方互換フィールド）。 |
| `input_artifact_ids`| `string[]` | - | このイベントで参照・消費された全成果物のID/CASハッシュ配列。 |
| `output_artifact_id`| `string \| null` | - | 主たる出力成果物ID（後方互換フィールド）。 |
| `output_artifact_ids`| `string[]` | - | このイベントで新規生成・更新された全成果物のID/CASハッシュ配列。 |
| `tool_call` | `ToolCallPayload \| null`| - | ツール呼出の詳細（`tool_name`, `arguments`, `result_summary`, `duration_ms`, `error`）。 |
| `status` | `EventStatus (Enum)` | ○ | 実行状態（`in_progress`, `success`, `failure`, `retried`, `skipped`, `blocked`）。 |
| `world_tree` | `WorldTreeContext \| null`| - | 将来の世界樹連携用メタデータ（`branch_id`, `hypothesis_id`, `commit_id`, `parent_commit_ids`）。 |
| `metadata` | `object` | - | トークン消費量、モデルパラメータ等のドメイン拡張フィールド。 |

---

## 5. 世界樹への進化ロードマップ整合性（World Tree Alignment）

本データモデルは、将来的に研究・仮説探索システムへと進化する際にも完全な前方互換性を維持します。

```text
┌─────────────────────────────────────────────────────────────────────────────────┐
│                    世界樹アナロジーと Chronicle マッピング                      │
├─────────────────────────┬───────────────────────────────────────────────────────┤
│ 概念 (World Tree)       │ TANUKI Chronicle 実装・マッピング                     │
├─────────────────────────┼───────────────────────────────────────────────────────┤
│ Hypothesis as Branch    │ world_tree.branch_id / world_tree.hypothesis_id       │
│ Experiment as Commit    │ world_tree.commit_id (Merkle Tree Snapshot Hash)      │
│ Evidence as Artifact    │ output_artifact_ids (CAS SHA-256 不変スナップショット) │
│ Review as Merge         │ event_type: "branch_merged" (多親 parent_event_ids)   │
│ Failure as Knowledge    │ event_type: "failure_captured" + falsification_note   │
└─────────────────────────┴───────────────────────────────────────────────────────┘
```

### 5.1 失敗知識の永続化と再活性化（Failure as Knowledge）
一般的なログではエラーは「例外」として扱われますが、Chronicle では **「棄却された仮説」「反証データ」という高価値な知識ノード** として扱います。
`world_tree.falsification_note` に失敗理由・境界条件を記録することで、数ヶ月後・数年後に前提条件が変わった際に、失敗枝から再探索（Re-branching）を開始できます。

---

## 6. 低レイヤー最適化・ストレージ・連携規約

### 6.1 ディレクトリ配置と命名規則
- **ログ保管場所:** `.chronicle/runs/<run_id>/events.jsonl`
- **成果物保管場所 (CAS):** `.chronicle/artifacts/<sha256[:2]>/<sha256[2:]>.<ext>`
- **書庫連携 (Documents Vault):** `Documents/Archive/Devlog/` および TANUKI AST コンパイラへの自動インデックス登録。

### 6.2 決定論的 Merkle Lineage の計算量
成果物 $A$ の系譜グラフ探索は、隣接リストを用いた深さ優先探索（DFS / Topological Sort）により $\mathcal{O}(|V| + |E|)$ の線形時間で完了し、インデックスキャッシュを用いることで即座にツリー復元が可能です。

---

## 7. 成果物構成（File Deliverables）

本仕様に基づき、以下のスキーマおよび型定義コードが配置されています。

1. **JSON Schema (Draft 2020-12):** `schemas/event_schema.json`
2. **TypeScript Type Definitions:** `schemas/types.ts`
3. **Python Pydantic v2 Models:** `schemas/models.py`
4. **仕様書本体:** `TANUKI_Chronicle_Architecture_v0.1.md`
