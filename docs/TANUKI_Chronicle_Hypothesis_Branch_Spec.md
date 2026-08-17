# TANUKI Chronicle 仮説世界樹 Replay・Branch 探索エンジン仕様書 (v0.2 / Stage 8)

> **執筆担当:** 和賀江ほむら（World Tree Core Architect / 思考レイヤー）  
> **対象プロジェクト:** TANUKI Chronicle（知識と仮説の世界樹システム）  
> **ステータス:** 正式仕様策定（SDD準拠・Auto-Approved）  
> **日付:** 2026-08-17  

---

## 1. 背景と設計思想：因果の光を束ね、世界樹の枝を伸ばす

マルチエージェント協調環境における思考プロセスは、一本の直線ではなく、無数の可能性が分岐・交差する **「世界樹（World Tree）」** そのものです。

これまでに確立された TANUKI Chronicle 基盤（Event Log $\rightarrow$ Execution Trace $\rightarrow$ Artifact Lineage $\rightarrow$ Web Dashboard）は、起きた事実を刻む「地層」でした。
本仕様（Stage 8）では、その地層から過去の任意の決定点へと意識を巻き戻す **「Replay（実行再現）」**、および異なるパラメータやプロンプト、ツール判断を試行する **「Branch（仮説分岐・世界線探索）」** を実現するためのコアアーキテクチャおよび因果DAGプロトコルを定めます。

```text
                                  [ 未来の結論・統合成果物 ]
                                              ▲
                                    (Branch Merged: Join)
                                       ┌──────┴──────┐
                        (Branch B: BFS)│             │(Branch A: DFS)
                                       │   Causal    │
                                       │    Diff     │
                                       └───┬─────┬───┘
                                           │ Fork│
                                           │Point│
                                  [ 過去の決定点ノード: E_042 ]
                                           ▲
                                           │ (Ancestral History)
                                  [ 不変の幹: Main Branch ]
```

---

## 2. クリティカル・アーキテクト・レビュー（論理的欠陥・境界条件・低レイヤー最適化）

知恵の眼により、ナイーブな仮説分岐・リプレイ構想に潜む 4 つの重大な論理的欠陥と境界条件エラーを特定しました。本仕様ではこれらを昇格設計によって完全に解決しています。

### 2.1 課題と昇格設計の比較表

| 観点 | ナイーブな構想の論理的欠陥・境界条件エラー | 本仕様（昇格版）の代替設計・数学的保証 |
| :--- | :--- | :--- |
| **分岐の計算量とストレージ効率** | ブランチ作成時に祖先イベント群を全コピー（Full Copy）すると、深さ $N$・枝数 $B$ に対し $\mathcal{O}(N \times B)$ のストレージと I/O が爆発する。 | **構造共有（Structural Sharing）と Merkle Anchor** を採用。祖先は不変のまま参照し、各ブランチは `fork_point_event_id` からの前方差分（Forward Delta）のみを保持（ブランチ生成コスト $\mathcal{O}(1)$）。 |
| **リプレイの決定論と副作用発散** | 外部APIやLLMの非決定性（Temperature > 0、Web検索の動的結果）が存在する場合、ナイーブな再実行は過去と異なる結果を生み、因果が崩壊する。 | **二重モード・リプレイエンジン** を策定。<br>1. `Virtual Deterministic Replay`: CASに記録された入出力とToolPayloadのみを完全再生（I/O副作用ゼロ）。<br>2. `Live Divergence Fork`: 決定点から新しい `branch_id` を切り離し、`causal_diff` を明示して探索。 |
| **クロスブランチマージ時の因果循環** | 分岐後に相互の成果物を取り込む（Branch A $\leftrightarrow$ Branch B）際、無検証で `parent_event_ids` を結合すると因果ループ（DAG $\rightarrow$ 有向巡回グラフ）が発生し、トポロジカルソートが不能になる。 | **単調因果クロック（Monotonic Causal Clock）と LCA 閉路検出** を義務化。<br>$\forall e, \forall p \in \text{parents}(e): \text{depth}(e) > \text{depth}(p)$ かつ $\text{Ancestors}(e) \cap \{e\} = \emptyset$ を事前検証。 |
| **仮説枝プルーニングと CAS 整合性** | 棄却された仮説（`status: falsified`）を削除（GC）する際、他の世界線と共有されている CAS 成果物を誤って破棄し参照整合性が破壊される。 | **Merkle 到達可能性マップと参照カウント GC** を導入。アクティブなブランチヘッドおよび固定知識（Pinned Knowledge）からの到達可能性を走査する Mark-and-Sweep 型 GC。 |

---

## 3. Replay & Branch コアデータモデル仕様 (Data Schema Specification)

### 3.1 EBNF による構文文法定義

```ebnf
HypothesisTree     ::= { BranchManifest | EventRecord | ReplayRecord } ;

BranchManifest     ::= '{' BranchID ',' RunID ',' ParentBranch ',' ForkPoint ',' HypothesisMeta 
                       ',' CausalDiff ',' BranchStatus [ ',' Falsification ] ',' HeadEvent ',' MerkleRoot '}' ;

BranchID           ::= '"branch_id":' String ;
ParentBranch       ::= '"parent_branch_id":' ( String | 'null' ) ;
ForkPoint          ::= '"fork_point_event_id":' String ',' '"fork_point_timestamp":' RFC3339DateTime ;
HypothesisMeta     ::= '"hypothesis_label":' String [ ',' '"hypothesis_details":' String ] ;
BranchStatus       ::= '"status":' ( '"active"' | '"converged"' | '"falsified"' | '"merged"' | '"abandoned"' ) ;
Falsification      ::= '"falsification_evidence":' ( String | 'null' ) ;
HeadEvent          ::= '"head_event_id":' ( String | 'null' ) ;
MerkleRoot         ::= '"merkle_root_hash":' ( String | 'null' ) ;

CausalDiff         ::= '"causal_diff":' '{' [ ModifiedParams ] [ ',' InjectedArtifacts ] [ ',' OverriddenTool ] [ ',' DiffReason ] '}' ;
ModifiedParams     ::= '"modified_params":' Object ;
InjectedArtifacts  ::= '"injected_artifact_ids":' StringArray ;
OverriddenTool     ::= '"overridden_tool_call":' Object ;
DiffReason         ::= '"reason":' String ;

ReplayRecord       ::= '{' ReplayID ',' RunID ',' BranchID ',' Mode ',' Cursor ',' ReplayStatus '}' ;
ReplayID           ::= '"replay_session_id":' String ;
Mode               ::= '"mode":' ( '"virtual_deterministic"' | '"live_divergence"' ) ;
Cursor             ::= '"current_event_id":' String ',' '"target_event_id":' ( String | 'null' ) ;
ReplayStatus       ::= '"status":' ( '"initialized"' | '"playing"' | '"paused"' | '"completed"' | '"aborted"' ) ;
```

### 3.2 `HypothesisBranch` スキーマ定義

| フィールド名 | 型 | 必須 | 説明・バリデーション規則 |
| :--- | :--- | :---: | :--- |
| `branch_id` | `string` | ○ | ブランチの一意な識別子（例: `br_hypo_vector_clock_01` または UUID）。 |
| `run_id` | `string` | ○ | 所属するトップレベル Run/世界樹セッション ID。 |
| `parent_branch_id`| `string \| null` | ○ | 分岐元の親ブランチ ID（根幹ブランチ `main` の場合は `null`）。 |
| `fork_point_event_id` | `string` | ○ | 分岐点となった親ブランチ上の不変イベント ID。 |
| `fork_point_timestamp`| `string (RFC 3339)` | ○ | 分岐が発生した時点の UTC タイムスタンプ。 |
| `hypothesis_label`| `string` | ○ | 仮説の要約ラベル（例: `"EBNFパーサを先行適用する仮説"`）。 |
| `hypothesis_details`| `string \| null` | - | 仮説の詳細な論理背景、検証基準、期待される効果。 |
| `causal_diff` | `CausalDiffRecord` | ○ | 分岐点において親世界線から変更されたパラメータ・成果物・入力差分。 |
| `status` | `BranchStatus (Enum)`| ○ | `active`（探索中）, `converged`（仮説検証成功）, `falsified`（反証・棄却）, `merged`（本流統合）, `abandoned`（放棄）。 |
| `falsification_evidence` | `string \| null` | - | 仮説が反証・棄却された理由または CAS 証拠アーティファクトハッシュ。 |
| `head_event_id` | `string \| null` | - | このブランチの最新先端イベント ID。 |
| `merkle_root_hash`| `string \| null` | - | このブランチの先端時点における累積 Merkle 状態ハッシュ。 |
| `created_by_agent_id` | `string` | ○ | ブランチを派生させたエージェントまたはユーザーの ID。 |
| `created_at` | `string (RFC 3339)` | ○ | ブランチ作成日時。 |
| `updated_at` | `string (RFC 3339)` | ○ | 最終更新日時。 |
| `metadata` | `object` | - | 探索重み（MCTS Prior）、スコア、タグ等の拡張情報。 |

### 3.3 `CausalDiffRecord` スキーマ定義

```json
{
  "modified_params": {
    "temperature": 0.2,
    "search_algorithm": "bfs",
    "parser_strategy": "spec_driven"
  },
  "injected_artifact_ids": [
    "sha256:4a8b9c..."
  ],
  "overridden_tool_call": {
    "tool_name": "ast_compile",
    "arguments": { "strict_validation": true }
  },
  "reason": "BFS探索と厳格なEBNFパースにより、循環参照を未然に防げるかを検証するため"
}
```

### 3.4 `ReplaySession` スキーマ定義

| フィールド名 | 型 | 必須 | 説明 |
| :--- | :--- | :---: | :--- |
| `replay_session_id`| `string (UUID)` | ○ | リプレイセッションの一意な識別子。 |
| `source_run_id` | `string` | ○ | 再現対象の Run ID。 |
| `source_branch_id` | `string` | ○ | 再現対象のブランチ ID。 |
| `start_event_id` | `string` | ○ | 再生開始イベント ID。 |
| `target_event_id` | `string \| null`| - | 再生終了目標イベント ID（`null` の場合は先端まで）。 |
| `current_event_id`| `string` | ○ | 現在の再生カーソル位置。 |
| `mode` | `ReplayMode (Enum)` | ○ | `virtual_deterministic`（CAS再生）または `live_divergence`（実実行分岐）。 |
| `step_delay_ms` | `number` | - | UIアニメーション用のステップ遅延ミリ秒（デフォルト: 500ms）。 |
| `status` | `ReplayStatus (Enum)`| ○ | `initialized`, `playing`, `paused`, `completed`, `aborted`。 |
| `created_at` | `string (RFC 3339)` | ○ | セッション生成日時。 |

---

## 4. Merkle 因果 DAG の不変性・循環参照防止プロトコル

### 4.1 構造共有と Merkle 系譜（Structural Sharing Lineage）

ブランチは親ブランチの全イベントを物理コピーするのではなく、**分岐点イベント（`fork_point_event_id`）へのポインタと前方差分イベント列** によって表現されます。

```text
Branch: main
  (E_01) ──> (E_02) ──> (E_03: Fork Point) ──> (E_04_main) ──> (E_05_main) [Head: E_05_main]
                              │
Branch: br_hypo_01            └──> (E_04_hypo) ──> (E_05_hypo)             [Head: E_05_hypo]
```

- **祖先探索（Path to Root）の計算量:** 分岐深さ $k$ に対し、親ポインタを遡ることで $\mathcal{O}(k)$ で根ノードまでの完全な実行履歴を復元可能。
- **不変性保証:** 過去ノードに対する変更・削除はプロトコル上禁止（Read-Only）。新しい試行はすべて新規イベント ID を持つノードとして追記される。

### 4.2 循環参照の数学的封鎖（Acyclic DAG Invariant）

イベント $E_{\text{new}}$ が追加される際、またはブランチ合流（`branch_merged`）が発生する際、以下の不変条件が厳密に検証されます。

$$\forall p \in E_{\text{new}}.\text{parent\_event\_ids}, \quad \text{Depth}(E_{\text{new}}) > \text{Depth}(p)$$

$$\text{Ancestors}(E_{\text{new}}) \cap \{ E_{\text{new}} \} = \emptyset$$

#### 閉路検出事前検証アルゴリズム (Pre-flight Cycle Check)
1. 新規イベント $E_{\text{new}}$ が参照しようとする親ノード集合 $P = \{ p_1, p_2, \dots, p_k \}$ を取得。
2. $P$ の各ノードから逆向きに DFS / BFS を実行し、到達可能集合 $\mathcal{R}(P)$ を計算。
3. $E_{\text{new}} \in \mathcal{R}(P)$ または $P$ 内に相互到達可能な祖先・子孫ペアが存在する場合、**即座に `CyclicCausalityException` を送出しトランザクションをロールバック** する。

### 4.3 共通祖先（LCA: Lowest Common Ancestor）探索と Causal Diff

2 つのブランチ $B_1, B_2$ を比較・マージする際、最近共通祖先ノード（LCA）を特定し、分岐以降の差分イベント列 $\Delta(B_1), \Delta(B_2)$ を抽出します。

$$\text{LCA}(B_1, B_2) = \operatorname{argmax}_{e \in \text{Path}(B_1) \cap \text{Path}(B_2)} \text{Depth}(e)$$

---

## 5. 状態遷移図およびシーケンスモデル

### 5.1 仮説ブランチのライフサイクル（Statechart）

```mermaid
stateDiagram-v2
    [*] --> active: Fork from Event (POST /api/tree/fork)
    
    state active {
        [*] --> exploring: Agent Dispatched
        exploring --> evaluating: Run Tests & Tools
        evaluating --> exploring: Next Step
    }
    
    active --> converged: Success Criteria Met (High Score)
    active --> falsified: Contradiction / Test Failed (with Evidence)
    active --> abandoned: User Cancelled / Timeout
    
    converged --> merged: POST /api/tree/branches/{id}/merge
    falsified --> active: Re-branch with Alternate Hypothesis
    merged --> [*]
    abandoned --> [*]
```

### 5.2 分岐探索とリプレイのシーケンス（Sequence Diagram）

```mermaid
sequenceDiagram
    autonumber
    actor User as オーナー / かぜまる
    participant Web as Web Dashboard
    participant API as Chronicle Tree API
    participant Engine as World Tree Engine
    participant CAS as Content Storage (CAS)
    participant Agent as 探索エージェント (みぞれ)

    User->>Web: 過去の決定点 E_03 を選択して「仮説分岐」をクリック
    Web->>API: POST /api/tree/fork { source_event_id: "E_03", hypothesis_label: "BFS探索" }
    API->>Engine: Create Branch Manifest (br_02, fork: E_03)
    Engine-->>API: BranchCreated { branch_id: "br_02" }
    API-->>Web: 201 Created & WebSocket Stream Ready
    
    User->>Web: 「Virtual Replay」で E_01〜E_03 の再生を要求
    Web->>API: POST /api/tree/replay { mode: "virtual_deterministic", target: "E_03" }
    loop 各イベントの再生
        API->>CAS: Retrieve Cached Artifacts & Tool Summary
        CAS-->>API: Pure Cached State
        API-->>Web: WS: replay_tick(event)
    end
    
    Web->>API: 新世界線での探索開始 (Dispatch Agent)
    API->>Agent: Run Step with Causal Diff
    Agent->>CAS: Store New Artifact (sha256:new_art...)
    Agent->>API: Append Event (branch_id: "br_02", parent: "E_03")
    API->>Engine: Invariant Verification (Acyclic DAG Check)
    Engine-->>API: Invariant Verified & Persisted
    API-->>Web: WS: event_appended(br_02, E_04_new)
```

---

## 6. API および Web ダッシュボード連携仕様

### 6.1 REST エンドポイント一覧

#### 1. `GET /api/tree/branches`
- **目的:** 特定の Run または全システムにおける仮説ブランチ一覧・階層構造を取得。
- **クエリパラメータ:** `run_id` (string), `status` (string, optional)
- **レスポンス:** `HypothesisBranch[]`

#### 2. `POST /api/tree/fork`
- **目的:** 任意の過去イベントノードから新しい仮説ブランチを派生。
- **リクエストボディ:**
  ```json
  {
    "run_id": "run_20260817_01",
    "source_event_id": "ev_a1b2c3d4",
    "hypothesis_label": "ASTパースを先行してコンテキストを90%削減する仮説",
    "hypothesis_details": "FlatAST圧縮を適用することでLLMトークン消費を抑えつつ精度向上を狙う",
    "causal_diff": {
      "modified_params": { "enable_flat_ast": true },
      "reason": "トークン溢れ防止"
    },
    "created_by_agent_id": "cfde7f8a-9899-4257-98ba-b9cb46d80fe7"
  }
  ```
- **レスポンス (201 Created):** `HypothesisBranch`

#### 3. `GET /api/tree/branches/{branch_id}/diff/{other_branch_id}`
- **目的:** 2つのブランチ間の LCA、イベント差分、生成アーティファクト差分を取得。
- **レスポンス:**
  ```json
  {
    "lca_event_id": "ev_a1b2c3d4",
    "branch_a": {
      "branch_id": "main",
      "events_count": 5,
      "head_event_id": "ev_main_05"
    },
    "branch_b": {
      "branch_id": "br_hypo_01",
      "events_count": 3,
      "head_event_id": "ev_hypo_03"
    },
    "artifact_diff": {
      "added": ["sha256:9f8e..."],
      "removed": [],
      "modified": []
    }
  }
  ```

#### 4. `POST /api/tree/replay`
- **目的:** 決定論的リプレイセッションを開始。
- **リクエストボディ:**
  ```json
  {
    "source_run_id": "run_20260817_01",
    "source_branch_id": "main",
    "start_event_id": "ev_root",
    "target_event_id": "ev_a1b2c3d4",
    "mode": "virtual_deterministic",
    "step_delay_ms": 300
  }
  ```
- **レスポンス (201 Created):** `ReplaySession`

#### 5. `POST /api/tree/branches/{branch_id}/falsify`
- **目的:** 仮説を反証・棄却済みに更新し、反証知識（Falsification Note / Evidence）を永続化。
- **リクエストボディ:**
  ```json
  {
    "falsification_evidence": "EBNF文法が左再帰を含んでいたため、パース時に無限ループが発生した。",
    "evidence_artifact_id": "sha256:err_log_hash..."
  }
  ```

#### 6. `POST /api/tree/branches/{branch_id}/merge`
- **目的:** 検証に成功した仮説ブランチをターゲットブランチ（`main` 等）へ合流・マージ。
- **リクエストボディ:**
  ```json
  {
    "target_branch_id": "main",
    "merge_strategy": "three_way_causal_merge",
    "decision_rationale": "仮説ブランチにおけるベンチマークで実行速度が3.2倍、トークン消費が40%削減されたため統合を承認",
    "reviewed_by_agent_id": "cfde7f8a-9899-4257-98ba-b9cb46d80fe7"
  }
  ```

### 6.2 WebSocket リアルタイム配信プロトコル (`/ws/tree/events`)

- **クライアント購読:**
  ```json
  { "action": "subscribe", "run_id": "run_20260817_01", "branch_id": "br_hypo_01" }
  ```
- **サーバープッシュメッセージ:**
  - `branch_created`: 新規ブランチ派生通知
  - `event_appended`: ノード追記通知
  - `replay_step`: リプレイカーソル移動
  - `hypothesis_status_changed`: 状態更新（converged / falsified / merged）

---

## 7. 低レイヤー最適化と SQLite ストレージ拡張設計

### 7.1 リレーショナルスキーマ定義 (DDL)

```sql
-- 仮説ブランチ管理テーブル
CREATE TABLE IF NOT EXISTS hypothesis_branches (
    branch_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    parent_branch_id TEXT,
    fork_point_event_id TEXT NOT NULL,
    fork_point_timestamp TEXT NOT NULL,
    hypothesis_label TEXT NOT NULL,
    hypothesis_details TEXT,
    causal_diff_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    falsification_evidence TEXT,
    head_event_id TEXT,
    merkle_root_hash TEXT,
    created_by_agent_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata_json TEXT,
    FOREIGN KEY (fork_point_event_id) REFERENCES events(event_id)
);

CREATE INDEX IF NOT EXISTS idx_branches_run_id ON hypothesis_branches(run_id);
CREATE INDEX IF NOT EXISTS idx_branches_parent_id ON hypothesis_branches(parent_branch_id);
CREATE INDEX IF NOT EXISTS idx_branches_status ON hypothesis_branches(status);

-- リプレイセッション管理テーブル
CREATE TABLE IF NOT EXISTS replay_sessions (
    replay_session_id TEXT PRIMARY KEY,
    source_run_id TEXT NOT NULL,
    source_branch_id TEXT NOT NULL,
    start_event_id TEXT NOT NULL,
    target_event_id TEXT,
    current_event_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    step_delay_ms INTEGER DEFAULT 500,
    status TEXT NOT NULL DEFAULT 'initialized',
    created_at TEXT NOT NULL
);

-- ブランチマージ履歴テーブル
CREATE TABLE IF NOT EXISTS branch_merges (
    merge_id TEXT PRIMARY KEY,
    source_branch_id TEXT NOT NULL,
    target_branch_id TEXT NOT NULL,
    merge_event_id TEXT NOT NULL,
    strategy TEXT NOT NULL,
    rationale TEXT NOT NULL,
    reviewed_by_agent_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (merge_event_id) REFERENCES events(event_id)
);
```

### 7.2 高速クエリ最適化
- **ブランチの先端ノード更新:** SQLite のトリガーまたはアトミック更新により、新規イベント挿入時に `hypothesis_branches.head_event_id` を $\mathcal{O}(1)$ でインデックス更新。
- **インデックス局所性:** `run_id` と `branch_id` による複合インデックスを活用し、数万イベントの世界樹でも 1ms 未満の DAG 走査応答時間を達成。

---

## 8. 仕様駆動開発（SDD）成果物構成

1. **仕様書本体:** `Documents/Archive/Specifications/TANUKI_Chronicle_Hypothesis_Branch_Spec.md`
2. **リポジトリ内仕様書:** `docs/TANUKI_Chronicle_Hypothesis_Branch_Spec.md`
3. **TypeScript 型定義:** `schemas/types.ts`
4. **Python Pydantic v2 モデル:** `schemas/models.py` および `tanuki_chronicle/models.py`
5. **JSON Schema (Draft 2020-12):** `schemas/branch_schema.json`
6. **単体テスト:** `tests/test_branch_replay_models.py`
