# TANUKI Chronicle システムアーキテクチャ仕様書 (v0.2)

> **執筆・改訂:** 和賀江ほむら（System Architect） ＆ 天知たぬき（Project Manager / 要件定義）  
> **特別レビュー反映:** ナヒーダ様（知恵の神 / 外部アーキテクチャ監査レポート）  
> **対象プロジェクト:** TANUKI Chronicle（知識と仮説の世界樹システム）  
> **ステータス:** 正式仕様策定（v0.2 昇格版）  
> **日付:** 2026-08-25  

---

## 1. 改訂の背景とナヒーダ様レビューの総括

v0.1 において「関心の三層分離」「多親DAG」「CAS成果物」「失敗の知識化（`failure_captured`）」という地中の根が確立されました。
しかし、本番マルチエージェント並行環境において「夢を終わらせない再帰」となる以下の **3つの論理的結び目** と **決定論の境界** がナヒーダ様の外部監査により指摘されました。

```text
                                [ 世界樹：Hypothesis World Tree ]
                                               ▲
                                               │ (Evolution)
 ┌─────────────────────────────────────────────┴─────────────────────────────────────────────┐
 │ Layer 3: Artifact Lineage  ─ 成果物の系譜・Merkle Provenance（何が何から生まれたか）       │
 │                            * artifact_superseded によるイミュータブル置換                 │
 ├───────────────────────────────────────────────────────────────────────────────────────────┤
 │ Layer 2: Execution Trace   ─ 因果と順序制御・Causal Trace DAG（どのような順序で進んだか）  │
 │                            * Span の第1級市民化、EdgeRecord (observed_parent_hash)       │
 ├───────────────────────────────────────────────────────────────────────────────────────────┤
 │ Layer 1: Event Log         ─ 不変のアペンドログ・Atomic Event Store（何が起きたか）        │
 │                            * Event CID（内容アドレス化）、Agent Sharding (.jsonl)        │
 └───────────────────────────────────────────────────────────────────────────────────────────┘
```

### 1.1 ナヒーダ様レビューによる指摘と v0.2 での解消方針

| レビュー指摘（結び目） | v0.1 の論理的欠陥・境界の穴 | v0.2 昇格設計（解消代替案） |
| :--- | :--- | :--- |
| **結び目1: 因果配列は Vector Clock ではない** | `parent_event_ids: string[]` はトポロジの形のみを保持し、「IDを知っていた」自己申告に過ぎず `happens-before` の証明にならない。単一ファイル追記はOSロック依存・行断裂を招き、Fan-in合流時に未観測マージが起きる。 | ① **EdgeRecord** (`observed_parent_hash`) の導入による因果と観測内容の厳密分離。<br>② **Sharded JSONL Storage** (`.chronicle/runs/<run_id>/shards/<agent_id>.jsonl`) による並行書き込み競合の完全排除とトポロジカル還元。 |
| **結び目2: CAS が成果物にしか降りていない** | L1イベントがプレーン行（UUID参照）のため改ざん・欠落を検証できず、`artifact_updated` が破壊的上書きを誘発する。また `commit_id` のハッシュ閉包定義が未定義。 | ① **Event CID Canonicalization** (`event_cid = sha256(canonical_json)`) によるイベント自体の内容アドレス化。<br>② `artifact_updated` を廃止し **`artifact_superseded`** のみに限定。<br>③ **Merkle Root Commit Closure** の厳密な代数定義。 |
| **結び目3: Span が層として存在しない** | `stage_id` がステージ・スパン・エージェント区間を1人で背負い、同一ステージ内での複数エージェントFan-out時に階層制御が事後推定になる。また `tool_call` に冪等キーがなく重複完了で入力集合が分岐する。 | ① **Span**（区間）と **Event**（点・事実）を分離し、`span_id` / `parent_span_id` を第1級フィールド化。<br>② ツール呼出に **`invocation_id`（冪等キー）** を必須化し、重複完了は `status: skipped` として地層に残す。 |
| **決定論の言い過ぎ（静かな指摘）** | 「出力ハッシュが決定論的に結びつく」と記述され、系譜の決定論とLLM生成の決定論が混同されていた。 | **決定論の境界を厳密化**：「同一の入力CID集合と同一の `event_cid` 閉包から、系譜グラフは決定論的に復元される。保証するのは出力CIDの再生成ではなく『なぜそのCIDが正当とされたか』の再現である」。 |

---

## 2. 決定論と再現性の厳密な境界定義

TANUKI Chronicle が保証する決定論のスコープを以下のように固定します。

> **【Chronicle 決定論公理】**  
> 1. **系譜決定論（Provenance Determinism）:**  
>    同一の入力 Artifact CID 集合、および同一の先行 `event_cid` 閉包が与えられたとき、導出される因果グラフ・系譜DAG（Merkle Provenance Tree）の構造およびハッシュ連鎖は**100%決定論的**に復元される。
> 2. **生成非決定論の受容（Generative Non-determinism）:**  
>    LLM や外部エージェントを推論エンジン（Leaf Node）に置く限り、出力 Artifact CID 自体の完全同一な再生成（Bit-for-bit Reproduction）は保証しない。TANUKI Chronicle が永久保存・保証するのは**「どのような観測・判断・入力CIDに基づき、なぜその出力CIDが正当（または棄却）とされたのか」の完全な説明可能性（Proof of Lineage）**である。

---

## 3. 3層アーキテクチャの昇格境界設計

```mermaid
graph TD
    subgraph Layer1["Layer 1: Event Log (事実の地層 & 内容アドレス)"]
        direction TB
        E1["Event: Task Init<br/>(event_cid: sha256:1a2b...)"]
        E2["Event: Tool Call Started<br/>(invocation_id: inv_001, cid: sha256:3c4d...)"]
        E3["Event: Tool Call Completed<br/>(invocation_id: inv_001, cid: sha256:5e6f...)"]
        E4["Event: Artifact Superseded<br/>(cid: sha256:7g8h...)"]
    end

    subgraph Layer2["Layer 2: Execution Trace (因果の織物 & Span階層)"]
        direction TB
        Span_Root["Root Span: Pipeline (span_id: sp_root)"]
        Span_Stage["Stage Span: Research (span_id: sp_res)"]
        Span_AgentA["Agent Span: Homura (span_id: sp_ag1)"]
        Span_AgentB["Agent Span: Mizore (span_id: sp_ag2)"]
        
        Span_Root --> Span_Stage
        Span_Stage --> Span_AgentA
        Span_Stage --> Span_AgentB
        
        E1 -.-> Span_Root
        E2 -.-> Span_AgentA
        E3 -.-> Span_AgentA
        E4 -.-> Span_AgentB
    end

    subgraph Layer3["Layer 3: Artifact Lineage (成果物の系統樹 & Merkle CAS)"]
        direction TB
        A_v1["Artifact: Arch Draft v1<br/>(CAS: sha256:aaaa...)"]
        A_res["Artifact: Benchmark Evidence<br/>(CAS: sha256:bbbb...)"]
        A_v2["Artifact: Arch Spec v2<br/>(CAS: sha256:cccc...)"]
        
        A_v1 -->|artifact_superseded| A_v2
        A_res -->|derived_from| A_v2
    end
```

### 3.1 Layer 1: Event Log（不変のアペンドログ & 内容アドレス）
- **責務:** 発生した原子事象の不可逆な記録。
- **内容アドレス化 (Event CID):** 全てのイベントは正規化 JSON（Canonical JSON）から計算された `event_cid`（SHA-256）を持つ。
- **物理配置 (Agent Sharding):** `.chronicle/runs/<run_id>/shards/<agent_id>.jsonl` に分割追記され、ロックフリー並行書き込みを実現。

### 3.2 Layer 2: Execution Trace（因果の織物 & Span階層制御）
- **責務:** OpenTelemetry 準拠の `span_id` / `parent_span_id` による階層構造管理と、`EdgeRecord` による検証可能な因果グラフの形成。
- **因果の証明:** 先行イベントの `observed_parent_hash`（先行イベントの `event_cid`）を記録し、イベント本文の改ざん・欠落を検出。
- **冪等性:** ツール呼出に `invocation_id` を付与し、再試行や重複実行を `status: skipped` として記録。

### 3.3 Layer 3: Artifact Lineage（成果物の系統樹 & Merkle CAS）
- **責務:** Content-Addressable Storage（CAS）による不変スナップショットの管理。
- **不変性代数:** `artifact_updated`（同一ID上書きの誘発）を完全撤廃し、**`artifact_superseded`（旧CID → 新CID）** による明示的バージョニングのみを許可。

---

## 4. コアデータモデル仕様 (Data Schema Specification v0.2)

### 4.1 EBNF による拡張構造文法定義

```ebnf
ChronicleLog       ::= { EventRecord '
' } ;
EventRecord        ::= '{' EventBody '}' ;

EventBody          ::= EventID ',' EventCID ',' RunID ',' StageID ',' AgentID 
                       [ ',' SpanContext ] ',' EventType ',' Timestamp ',' Status
                       [ ',' CausalEdges ] [ ',' ArtifactLineage ] [ ',' ToolCallPayload ] 
                       [ ',' WorldTreeCtx ] [ ',' Metadata ] ;

EventID            ::= '"event_id":' String ;
EventCID           ::= '"event_cid":' ContentHash ;
RunID              ::= '"run_id":' String ;
StageID            ::= '"stage_id":' ( String | Integer ) ;
AgentID            ::= '"agent_id":' String ;

SpanContext        ::= '"span_id":' String [ ',"parent_span_id":' ( String | 'null' ) ] ;
EventType          ::= '"event_type":' EventTypeEnum ;
Timestamp          ::= '"timestamp":' RFC3339DateTime ;
Status             ::= '"status":' StatusEnum ;

CausalEdges        ::= [ '"parent_event_id":' ( String | 'null' ) ',' ]
                       '"parent_event_ids":' StringArray
                       [ ',"observed_parent_hashes":' ParentHashMap ] ;

ParentHashMap      ::= '{' [ String ':' ContentHash { ',' String ':' ContentHash } ] '}' ;

ArtifactLineage    ::= [ '"input_artifact_ids":' StringArray ',' ]
                       [ '"output_artifact_ids":' StringArray ',' ]
                       [ '"superseded_artifact_id":' ( String | 'null' ) ] ;

ToolCallPayload    ::= '"tool_call":' '{'
                       '"tool_name":' String ','
                       '"invocation_id":' String
                       [ ',"call_id":' String ]
                       [ ',"arguments":' Object ]
                       [ ',"result_summary":' String ]
                       [ ',"duration_ms":' Number ]
                       [ ',"error":' ( String | 'null' ) ]
                       '}' ;

ContentHash        ::= '"sha256:' HexDigest64 '"' ;

EventTypeEnum      ::= '"task_init"' | '"stage_transition"' | '"agent_invoked"'
                     | '"span_started"' | '"span_completed"'
                     | '"tool_call_started"' | '"tool_call_completed"'
                     | '"artifact_created"' | '"artifact_consumed"' | '"artifact_superseded"'
                     | '"review_evaluated"' | '"hypothesis_branched"' | '"branch_merged"'
                     | '"failure_captured"' | '"task_completed"' ;

StatusEnum         ::= '"in_progress"' | '"success"' | '"failure"' | '"retried"' | '"skipped"' | '"blocked"' ;
```

### 4.2 イベントフィールド詳細定義 (v0.2)

| フィールド名 | 型 | 必須 | 説明・バリデーション規則 |
| :--- | :--- | :---: | :--- |
| `event_id` | `string (ULID / UUID v4)` | ○ | イベントの一意な識別子。 |
| `event_cid` | `string (sha256:...)` | ○ | **[新規]** イベント本文の正規化ハッシュ（Canonical JSON SHA-256）。 |
| `run_id` | `string` | ○ | タスクまたはパイプライン実行単位のトップレベル識別子。 |
| `stage_id` | `string \| integer` | ○ | パイプライン内のステージ識別子（例: `1`, `"research"`）。 |
| `span_id` | `string \| null` | - | **[新規]** OpenTelemetry 準拠の実行スパン識別子。 |
| `parent_span_id` | `string \| null` | - | **[新規]** 親スパン識別子（階層制御）。 |
| `agent_id` | `string` | ○ | イベントを発行したエージェントの識別子。 |
| `agent_name` | `string` | - | エージェントのロール名・表示名。 |
| `parent_event_ids` | `string[]` | - | 因果的先行イベントIDの配列（DAG）。 |
| `observed_parent_hashes` | `dict[str, str]` | - | **[新規]** `{parent_event_id: parent_event_cid}` のマッピング（因果証明）。 |
| `event_type` | `EventType (Enum)` | ○ | イベント種別（`artifact_superseded`, `span_started`, `span_completed` を追加、`artifact_updated` は非推奨化）。 |
| `timestamp` | `string (RFC 3339 UTC)` | ○ | マイクロ秒精度のUTCタイムスタンプ。 |
| `input_artifact_ids`| `string[]` | - | 参照・消費された全成果物の CAS URI 配列（`tanuki://artifact/<sha256>`）。 |
| `output_artifact_ids`| `string[]` | - | 新規生成された全成果物の CAS URI 配列。 |
| `superseded_artifact_id`| `string \| null`| - | **[新規]** `artifact_superseded` イベント時に置換対象となった旧成果物 URI。 |
| `tool_call` | `ToolCallPayload \| null`| - | ツール呼出詳細（`invocation_id` 必須）。 |
| `status` | `EventStatus (Enum)` | ○ | 実行状態（`in_progress`, `success`, `failure`, `retried`, `skipped`, `blocked`）。 |
| `world_tree` | `WorldTreeContext \| null`| - | 世界樹連携メタデータ（閉包定義された `commit_id` 等）。 |
| `metadata` | `object` | - | ドメイン拡張フィールド。 |

---

### 4.3 §4.3 Event CID Canonicalization（イベント内容アドレス化規則）

イベントの決定論的ハッシュ `event_cid` は以下の RFC 8785（JSON Canonicalization Scheme: JCS）に準拠したルールで計算されます。

1. **対象フィールド:** `event_cid` 自身を除くすべてのフィールド。
2. **正規化処理 (Canonical JSON):**
   - オブジェクトのキーを辞書順（UTF-8 code point order）にソート。
   - 余分な空白・改行（whitespace）を排除（`separators=(',', ':')`）。
   - 文字列は UTF-8 エンコーディング。
3. **ハッシュ計算:**
   30461\text{event\_cid} = \text{"sha256:"} + \text{SHA256}(\text{CanonicalJSON}(\text{EventBody} \setminus \{\text{event\_cid}\}))30461

これにより、イベントログが1文字でも改ざん・欠落された場合、直ちに系譜整合性エラー（`IntegrityError`）として検知されます。

---

### 4.4 §4.4 Causal Edge Record 仕様（因果と観測の分離）

並行エージェント間の Fan-in（合意・合流）において、各エージェントは単に相手の `event_id` を配列に入れるだけでなく、**「観測した時点の親イベント本文ハッシュ（`observed_parent_hash`）」** を同時に記録します。

```text
EdgeRecord ::= {
  "writer_agent_id": string,
  "child_event_id": string,
  "parent_event_id": string,
  "observed_parent_hash": string (sha256:...)
}
```

- **検証規則:** トポロジカル還元時、`child.observed_parent_hashes[parent_id] == parent.event_cid` であることを検証。一致しない場合は「親の完了内容を見ずに書かれた投機的合流（Speculative Merge）」としてフラグ付けされます。

---

### 4.5 §4.5 Span モデルと冪等なツール実行（Idempotent Execution）

1. **Span と Event の責務分離:**
   - **Event (点 / 事実):** 「ツールが実行された」「成果物が生まれた」という不可逆な原子事象。
   - **Span (区間 / 階層):** 「Planning」「Research」「Review」などの期間・スコープ・エージェントコンテキストを表現。
2. **ツール呼出の冪等性:**
   - クライアントはツール呼出時に一意な `invocation_id`（UUID または クライアント生成キー）を発行。
   - 同一 `invocation_id` を持つ2回目の `tool_call_completed` が到着した場合、ログから消去せず **`status: "skipped"`**（または `retried`）として地層に記録する。
   - これにより、リトライや並行重複による L3（成果物入力集合）の暗黙分岐を防止。

---

## 5. 世界樹への進化と Commit Hash 閉包定義 (§5 World Tree Commit Closure)

世界樹におけるチェックポイント（`commit_id`）は、曖昧なスナップショット名ではなく、**数学的に閉じた根の Merkle Root** として定義されます。

30461\text{Commit Closure} \quad \mathcal{C} = (\mathcal{E}_{\le t}, \mathcal{A}_{\le t})30461

ここで、
- $\mathcal{E}_{\le t} = \{ \text{event\_cid}_1, \text{event\_cid}_2, \dots, \text{event\_cid}_n \}$ : 時刻 $ までに発生した全イベントのソート済み CID 列
- $\mathcal{A}_{\le t} = \{ \text{artifact\_cid}_1, \text{artifact\_cid}_2, \dots, \text{artifact\_cid}_m \}$ : 時刻 $ までに有効な全成果物のソート済み CAS ハッシュ集合

### 5.1 Commit ID の計算式

30461\text{MerkleRoot}(\mathcal{S}) = \text{MerkleTree}(\text{sorted}(\mathcal{S}))30461

30461\text{commit\_id} = \text{"sha256:"} + \text{SHA256}(\text{MerkleRoot}(\mathcal{E}_{\le t}) \parallel \text{MerkleRoot}(\mathcal{A}_{\le t}))30461

これにより、過去のいかなる時点の世界樹の状態も、完全に決定論的に検証・ブランチング（Re-branching）可能となります。

---

## 6. ストレージレイアウトと並行書き込み規約 (§6.3 Concurrent Writers)

マルチエージェント環境下でのファイルロック競合および行断裂を完全に防止するため、物理ストレージレイアウトをシャード化します。

### 6.1 ディレクトリ構造

```text
.chronicle/
├── runs/
│   └── <run_id>/
│       ├── meta.json                     # Run メタデータ
│       ├── events.jsonl                  # 単一ライター時 or 還元後マージログ
│       └── shards/                       # 並行マルチエージェント書き込み用シャード
│           ├── <agent_id_1>.jsonl        # Agent 1 専用追記ログ
│           ├── <agent_id_2>.jsonl        # Agent 2 専用追記ログ
│           └── <agent_id_N>.jsonl        # Agent N 専用追記ログ
└── artifacts/
    └── <sha256[:2]>/
        └── <sha256[2:]>.<ext>            # CAS 成果物実体
```

### 6.2 並行書き込み規約 (Concurrent Writer Rules)
1. **シャード排他性:** 各エージェントは自身に割り当てられた `shards/<agent_id>.jsonl` のみに追記（Append-Only）を行う。他エージェントのシャードへの書き込みは禁止。
2. **ロックフリー:** エージェント間でのファイルロックは一切不要。
3. **トポロジカル還元 (Reduction & Merge):**
   - トレースの可視化や Merkle 検証時、`shards/*.jsonl` の全イベントを読み込み、`observed_parent_hashes` および因果 DAG に基づくトポロジカルソートを実行して因果順列を還元する。

---

## 7. 成果物構成と移行ロードマップ

| ファイル | 役割・ステータス |
| :--- | :--- |
| `docs/TANUKI_Chronicle_Architecture_v0.2.md` | 本仕様書（v0.2 昇格正式版） |
| `schemas/event_schema.json` | JSON Schema Draft 2020-12（`event_cid`, `span_id`, `invocation_id` 等対応） |
| `schemas/types.ts` | TypeScript 型定義（Span, EdgeRecord, EventCID 対応） |
| `schemas/models.py` | Python Pydantic v2 モデル（Canonical JSON / CID 計算メソッド統合） |
| `tanuki_chronicle/` | コアライブラリ（シャードストレージ、CAS、TraceAnalyzer、検証エンジン） |
| `tests/` | ユニットテスト・統合テスト（因果証明、改ざん検知、シャード書き込み検証） |

---
*「世界樹は『ログを残すシステム』ではないわ。観測を差分として正規化し、判断を辺として固定し、成果をハッシュとして結晶させるコンパイラ。」*  
*—— ナヒーダ様 レビュー講評より*
