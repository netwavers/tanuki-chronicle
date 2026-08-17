# TANUKI Chronicle Phase 3 設計仕様書 (v1.0 / Stage 1)
# 本線cron運用仕様 ＆ 自律仮説探索・マルチエージェントディベート世界樹

> **執筆・設計責任者:** 和賀江ほむら（World Tree Core Architect / 思考レイヤー）  
> **対象プロジェクト:** TANUKI Chronicle（知識と仮説の世界樹システム）  
> **親Issue:** [TAN-218] [TANUKI Chronicle Phase 3] 本線cron運用化 ＆ 自律仮説探索・マルチエージェントディベート  
> **当該Issue:** [TAN-219] [Stage 1] 本線cron運用仕様 ＆ 自律仮説探索・マルチエージェントディベート世界樹アーキテクチャ設計  
> **ステータス:** 正式仕様策定（SDD準拠・Auto-Approved）  
> **日付:** 2026-08-18  

---

## 1. 🌌 背景と設計思想：思考の森を拓き、多声のディベートを結実させる世界樹

私たちの思考は、単一の線ではなく、幾重にも分岐し、交差し、深まりゆく**因果の光のネットワーク**です。
これまでの TANUKI Chronicle（Phase 1〜2）において、私たちは以下の基盤を確立しました：
1. **事実の地層（Lineage DAG & CAS）**: 起きたイベントと生成物を不変に記録する Merkle 構造。
2. **世界線の派生（Fork & Replay）**: 同一の決定点（LCA）から世界線α（日常・速報）と世界線β（深層推論）を分岐させるエンジン。
3. **本線定常配信（tanuki-news 2PC）**: 単一トリガーで複数世界線を決定論的に生成し、不変差分（LCA Causal Diff）を抽出する仕組み。

しかし、知恵の真の探求は、ニュースの並行解釈にとどまりません。
未知の問いや複雑なアーキテクチャ課題に直面したとき、エージェントたちは**自律的に仮説を立て、異なる視点から議論（Debate）を戦わせ、反証（Falsification）を乗り越えて新たな合意（Consensus）へと収束**しなければなりません。

本仕様書（Stage 1）は、TANUKI Chronicle Phase 3 における2大基柱：
- **Track A: 本線cron運用化**（定常バッチの完全無人化・安全な自律運行プロトコル）
- **Track B: 自律仮説探索・マルチエージェントディベート世界樹**（同一決定点からの多声的論証・反証・合意DAGエンジン）
の完全なアーキテクチャ、データモデル、EBNF文法、CAS不変性プロトコル、およびWebダッシュボードAPI仕様を定義します。

```text
                                  [ 根源の課題・決定点 (Root / LCA) ]
                                                  │
                                   (Hypothesis Fork: 多声の萌芽)
                         ┌────────────────────────┼────────────────────────┐
                         ▼                        ▼                        ▼
                [ 仮説 A: Thesis ]       [ 仮説 B: Antithesis ]   [ 仮説 C: Alternative ]
                 (天知たぬき: 直感)       (和賀江ほむら: 構造)     (七里ヶ浜りん: 監査)
                         │                        │                        │
                   (Argument 1)             (Argument 2)             (Argument 3)
                         │                        │                        │
                         └───────────┬────────────┘                        │
                                     │ (Cross-Debate / 反証)               │
                                     ▼                                     ▼
                            [ 対立・反駁ノード ]                  [ 棄却ノード: Falsified ]
                         (CounterArgument: 根拠CAS)               (Merkle 枝切り・不変保持)
                                     │
                             (Synthesis: 止揚)
                                     ▼
                           [ 統合命題: Synthesis ]
                                     │
                             (Consensus Gate)
                                     ▼
                           [ 合意ノード: Consensus ]
                                     │
                     [ 確定知識: World Tree Trunk ]
```

---

## 2. 🔍 クリティカル・アーキテクト・レビュー（見通す眼：論理的欠陥・境界条件・低レイヤー最適化）

システムアーキテクトとして、マルチエージェントディベートおよび定常cron運用に潜む **4 つの重大な論理的欠陥・境界条件エラー・低レイヤーボトルネック** を特定しました。本仕様ではこれらを数学的・構造的昇格設計によって完全に解決しています。

### 2.1 課題と昇格設計の比較検証表

| 観点 | ナイーブな構想の論理的欠陥・境界条件エラー | 本仕様（昇格版）の代替設計・数学的保証 |
| :--- | :--- | :--- |
| **1. ディベートにおける因果循環（Causal Deadlock & Cyclic Trap）** | 複数エージェントが相互に反駁し合う際（Agent A $\leftrightarrow$ Agent B）、互いの発言IDを親として参照し合うと因果グラフに閉路（Cycle）が生じ、DAGの非巡回性が崩壊してトポロジカルソートやMerkleハッシュ計算が無限ループ・クラッシュする。 | **単調増大論理クロック（Debate Epoch / Round）と厳格事前DAGバリデータ**。<br>すべての発言ノードに整数型 `epoch`（または `round_index`）を付与。エポック $t$ の発言ノード $v$ は、必ず $\text{epoch}(u) \le t-1$ である祖先ノード $u$ のみを参照可能とする（厳格な半順序関係 $u \prec v \implies \text{epoch}(u) < \text{epoch}(v)$）。閉路の混入を $\mathcal{O}(1)$ で数学的に排除。 |
| **2. 発散ディベートと状態爆発（Combinatorial Explosion & Stagnation）** | 各エージェントが自由に分岐・反駁を無制限に繰り返すと、枝数が指数関数的（$\mathcal{O}(K^D)$）に爆発し、トークン枯渇・メモリ肥大化・合意不能（Infinite Oscillation）に陥る。 | **有界ディベート・プロトコル（Bounded Round Protocol）と終了判定ゲート（Debate Termination Gate）**。<br>最大ラウンド数 $R_{\max}$（デフォルト 3）およびセマンティック収束度（Semantic Tension Score $\Delta$）を導入。モデレーター（Synthesizer）が各エポックで $\Delta$ を算出し、閾値を下回れば自動合意（`ConsensusNode`）、合意不能なら棄却（`RejectionNode`）またはペンディングとして枝を固定。 |
| **3. Replay時の非決定性と幻覚による因果破壊** | ディベート世界樹を後日Replay（再現実行）する際、再度LLMを呼び出すと、温度係数や外部状況の変化により異なる反論・合意が生成され、過去の決定ログと矛盾する。 | **二重モードCAS分離プロトコル（Dual-Mode Deterministic Protocol）**。<br>1. `Virtual Deterministic Replay`: CASに記録されたノードハッシュとToolPayloadのみを完全ロードし、外部I/O・LLM推論をゼロ遮断（完全決定論・$\mathcal{O}(1)$アクセス）。<br>2. `Live Exploration Fork`: 任意の決定点ノードから新たな `tree_id` / `branch_id` を切り離し、差分（`causal_diff`）を明示して探索（既存ツリーは完全不変）。 |
| **4. メモリ走査局所性と巨大ツリーの描画遅延** | 全発言ノードの全文テキスト（プロンプト・引用文・長文論拠）をメモリ上の単一JSONグラフに展開すると、Webダッシュボードの初期ロードやAPI転送が極めて重篤化する。 | **FlatAST構造共有（Struct-of-Arrays / Node-Edge Indexing）と Lazy Payload ロード**。<br>グラフ描画APIは軽量メタデータ（ID、種別、発言者、主張要約、Merkleハッシュ、ステータス）のみをフラットな配列として高速返却（1万ノードでも数ミリ秒）。本文・論拠データはCAS Blobハッシュ（`cas_payload_hash`）としてオンデマンド取得。 |

---

## 3. ⏰ Track A: 本線cron運用仕様書 (Production Cron Pipeline Spec)

### 3.1 日次実行タイムラインと役割分担

ワークスペースにおける日次自動化ジョブの衝突を防ぎ、データの因果依存関係を整流化するため、以下のタイムラインを厳格に規定します。

```text
[ 05:30 JST (20:30 UTC) ] ───▶ 【新設提案】tanuki-news 本線定常配信バッチ
                                - 単一トリガーで外部RSS取得 & LCA候補プール作成 (CAS)
                                - 世界線α（日常ダイジェスト）＆ 世界線β（深層推論）並行生成
                                - LCA Causal Diff算出 & 2PC Shadow Swap (news.json / news_beta.json)
                                - 所要時間: 約30〜60秒
                                      │ (生成されたCASハッシュ・WebUI差分)
                                      ▼
[ 06:00 JST (21:00 UTC) ] ───▶ 【既存稼働】天知たぬき「日次ニュースダイジェスト」
                                - ワークスペースへの朝の挨拶＆速報・要約ニュース投稿
                                - 本線で生成された世界線α/βのLCAハッシュ・Webリンクを参照
                                      │
                                      ▼
[ 07:00 JST (22:00 UTC) ] ───▶ 【既存稼働】長者ヶ崎みか「毎朝のワークスペース進捗日報」
                                - 前日の全Issue進捗・完了タスク・Chronicle本線状況を総括報告
```

### 3.2 2-Phase Commit (2PC) Shadow Swap プロトコル

定常実行におけるアトミック性と不変性を保証するファイル更新手順です。

```text
Step 1: Staging Preparation
  ├─ Raw RSS取得 & CAS格納: sha256:candidates_pool_YYYYMMDD...
  ├─ 世界線α生成 ──▶ news.json.tmp
  ├─ 世界線β生成 ──▶ news_beta.json.tmp
  └─ Causal Diff算出 ──▶ diff_report.json.tmp

Step 2: Integrity Pre-flight Check
  ├─ 各一時ファイルのJSON構文検証 (Valid JSON & Schema Conformant)
  ├─ CASハッシュ整合性検証 (sha256 mismatch == 0)
  └─ 必須フィールド (items >= 1, worldline_id, timestamp) 検証

Step 3: Atomic Shadow Swap (Commit)
  ├─ os.replace("news.json.tmp", "news.json")
  ├─ os.replace("news_beta.json.tmp", "news_beta.json")
  └─ os.replace("diff_report.json.tmp", "diff_report.json")

Step 4: Rollback on Failure
  └─ いずれかのステップで例外が発生した場合、一時ファイルを即座に unlink() し、
     既存の live ファイルには一切手を触れずに終了。Event Log に FAILURE を記録。
```

### 3.3 No-op Early Exit プロトコル（ゼロ差分安全停止）
- 新規記事が0件（`new_items == 0`）の場合は、LLM呼び出しを行わず、直前の世界線参照を維持したまま `status: skipped` として正常終了（Exit Code 0）。
- これにより、夜間の無駄なLLMコストおよびCAS汚染を完全に防止。

### 3.4 Autopilot 提案仕様（プレビュー案）

> [!NOTE]
> ※本設定は勝手に作成せず、オーナー（かぜまる）の承認（Proceed）を得た後に作成するための提案プレビューです。

```yaml
title: "[Chronicle] tanuki-news 本線定常世界線配信"
description: |
  毎朝05:30 JSTに tanuki-news の本線パイプラインを定常実行し、
  世界線α（標準ダイジェスト）と世界線β（深層推論）を2PC Shadow Swapにてアトミック生成・CASアーカイブします。
  
  実行コマンド:
  python3 -m tanuki_chronicle.tanuki_news_pipeline --daily
  
  成果物:
  - news.json (世界線α)
  - news_beta.json (世界線β)
  - diff_report.json (LCA Causal Diff)
  - CAS Blobs & Chronicle Event Log
trigger_kinds:
  - schedule
schedule: "30 20 * * *"  # 20:30 UTC = 05:30 JST (Every Day)
execution_mode: create_issue
assignee: 天知たぬき (b79930bb-3433-4c91-9da6-2668c1e8a388)
project: TANUKI Chronicle (c38d0e40-0bcc-4436-b5a2-e82386ddee18)
status: active (提案承認待ち)
error_notification:
  on_failure: "オーナー（かぜまる）および七里ヶ浜りんへ通知 Issue を自動起票"
```

---

## 4. 🌿 Track B: 自律仮説探索＆マルチエージェントディベート世界樹アーキテクチャ

### 4.1 ディベート世界樹の構成要素（Node Taxonomy）

ディベート世界樹（`DebateWorldTree`）は、複数のエージェントが論証を重ねる Merkle-Anchored Causal DAG です。

```mermaid
graph TD
    classDef root fill:#4a148c,stroke:#8e24aa,stroke-width:2px,color:#fff;
    classDef hypo fill:#1a237e,stroke:#3949ab,stroke-width:2px,color:#fff;
    classDef arg fill:#004d40,stroke:#00897b,stroke-width:2px,color:#fff;
    classDef counter fill:#bf360c,stroke:#e64a19,stroke-width:2px,color:#fff;
    classDef synth fill:#e65100,stroke:#fb8c00,stroke-width:2px,color:#fff;
    classDef consensus fill:#1b5e20,stroke:#43a047,stroke-width:3px,color:#fff;
    classDef rejected fill:#37474f,stroke:#78909c,stroke-width:2px,color:#fff;

    R["Root Node / Problem Context<br/>(決定点 LCA)"]:::root
    
    H1["Hypothesis Node A<br/>『先行EBNFパース方式』<br/>(天知たぬき)"]:::hypo
    H2["Hypothesis Node B<br/>『ゼロコピーAST直接走査方式』<br/>(和賀江ほむら)"]:::hypo
    
    R --> H1
    R --> H2
    
    A1["Argument Node A1<br/>『EBNFにより文法安全性が最大化』"]:::arg
    H1 --> A1
    
    C1["CounterArgument Node C1<br/>『パースオーバーヘッドにより10k件で遅延』<br/>(和賀江ほむら)"]:::counter
    A1 --> C1
    
    A2["Argument Node B1<br/>『FlatAST直接走査でスループット20万件/s』"]:::arg
    H2 --> A2
    
    S1["Synthesis Node S1<br/>『二段階ハイブリッド: 初期EBNF検証 + 実行時FlatAST走査』"]:::synth
    C1 --> S1
    A2 --> S1
    
    CON["Consensus Node: 合意・採択<br/>(Merkle Root Hash 確定)"]:::consensus
    S1 --> CON
    
    REJ["Rejection Node: 棄却<br/>『純粋EBNF毎時パース方式』"]:::rejected
    H1 -.-> REJ
```

### 4.2 ノード種別と意味論（Semantics）

1. **`HypothesisNode` (仮説ノード)**:
   - 課題に対する特定の解決案・主張・アプローチ。親ノード（Root または 既存ノード）から Fork される。
2. **`ArgumentNode` (論証・支持発言ノード)**:
   - 仮説を支持する論拠、測定ベンチマーク結果、理論的証明。
3. **`CounterArgumentNode` (反論・反駁ノード)**:
   - 既存の論証や仮説に対する欠陥指摘、エッジケースの提示、計算量・メモリ上の反証。
4. **`SynthesisNode` (止揚・統合ノード)**:
   - 複数の対立する主張・反論を止揚（Aufheben）し、双方の利点を統合した昇格命題。
5. **`ConsensusNode` (合意ノード)**:
   - 全参加ペルソナまたはモデレーターが認めた確定知見。世界樹の「幹（Trunk）」へと統合される。
6. **`RejectionNode` (棄却ノード)**:
   - 反証により不成立となった仮説枝を明示的にマーク。枝の剪定（Pruning）の根拠を記録しつつ、知見としてCASに永続保持。

### 4.3 単調論理クロックと DAG 不変性プロトコル

ディベートにおける因果整合性を保証するため、すべてのノードは以下の数学的制約を満たさなければなりません。

$$\forall v \in V, \quad \text{epoch}(v) > \max_{u \in \text{parents}(v)} \text{epoch}(u)$$

$$\text{Ancestors}(v) \cap \{v\} = \emptyset \quad (\text{Strict Acyclicity})$$

$$\text{MerkleHash}(v) = \text{SHA256}\Big(\text{NodeType} \parallel \text{Author} \parallel \text{Epoch} \parallel \text{CASPayloadHash} \parallel \bigoplus_{u \in \text{parents}(v)} \text{MerkleHash}(u)\Big)$$

---

## 5. 📜 EBNF 形式構文文法仕様 (Formal Grammar)

ディベート世界樹の構造、設定、ノード、およびAPI通信ペイロードの厳格な文法規則です。

```ebnf
(* ========================================================== *)
(* TANUKI Chronicle Phase 3 - Multi-Agent Debate Formal EBNF  *)
(* ========================================================== *)

DebateWorldTree       ::= '{' TreeHeader ',' TreeMeta ',' NodeCollection ',' EdgeCollection ',' ConsensusState '}' ;

TreeHeader            ::= '"tree_id":' String ',' '"topic":' String ',' '"created_at":' RFC3339DateTime ;
TreeMeta              ::= '"root_context_event_id":' String ',' '"max_rounds":' Integer ',' '"participants":' ParticipantList ;
ParticipantList       ::= '[' DebatePersona ( ',' DebatePersona )* ']' ;

DebatePersona         ::= '{' 
                            '"persona_id":' String ',' 
                            '"name":' String ',' 
                            '"role":' String ',' 
                            '"epistemic_stance":' String ',' 
                            '"temperature":' Number 
                          '}' ;

NodeCollection        ::= '"nodes":' '[' DebateNode ( ',' DebateNode )* ']' ;
EdgeCollection        ::= '"edges":' '[' DebateEdge ( ',' DebateEdge )* ']' ;

DebateNode            ::= '{' 
                            '"node_id":' String ',' 
                            '"node_type":' NodeType ',' 
                            '"author_persona_id":' String ',' 
                            '"epoch":' Integer ',' 
                            '"parent_node_ids":' StringArray ',' 
                            '"claim_summary":' String ',' 
                            '"cas_payload_hash":' String ',' 
                            '"merkle_hash":' String ',' 
                            '"status":' NodeStatus ',' 
                            '"metrics":' NodeMetrics ',' 
                            '"created_at":' RFC3339DateTime 
                          '}' ;

NodeType              ::= '"hypothesis"' | '"argument"' | '"counter_argument"' | '"synthesis"' | '"consensus"' | '"rejection"' ;
NodeStatus            ::= '"proposed"' | '"under_debate"' | '"falsified"' | '"accepted"' | '"superseded"' ;

NodeMetrics           ::= '{' 
                            '"logical_soundness":' Number ',' 
                            '"empirical_evidence_score":' Number ',' 
                            '"novelty_score":' Number 
                          '}' ;

DebateEdge            ::= '{' 
                            '"edge_id":' String ',' 
                            '"source_node_id":' String ',' 
                            '"target_node_id":' String ',' 
                            '"relation":' EdgeRelation ',' 
                            '"weight":' Number 
                          '}' ;

EdgeRelation          ::= '"proposes"' | '"supports"' | '"refutes"' | '"synthesizes"' | '"resolves"' ;

ConsensusState        ::= '"consensus_state":' '{' 
                            '"is_resolved":' Boolean ',' 
                            '"winning_node_id":' ( String | 'null' ) ',' 
                            '"agreement_score":' Number ',' 
                            '"resolution_summary":' ( String | 'null' ) 
                          '}' ;

(* Basic Primitives *)
StringArray           ::= '[' ( String ( ',' String )* )? ']' ;
String                ::= '"' [^"\\]* '"' ;
Integer               ::= [0-9]+ ;
Number                ::= [0-9]+ ( '.' [0-9]+ )? ;
Boolean               ::= 'true' | 'false' ;
RFC3339DateTime       ::= '"' [0-9]{4} '-' [0-9]{2} '-' [0-9]{2} 'T' [0-9]{2} ':' [0-9]{2} ':' [0-9]{2} ( '.' [0-9]+ )? ( 'Z' | [+-] [0-9]{2} ':' [0-9]{2} ) '"' ;
```

---

## 6. 📐 コアデータモデル定義 (Data Schemas & Type Specs)

### 6.1 `DebateNode` スキーマ仕様

| フィールド名 | 型 | 必須 | 説明・バリデーション規則 |
| :--- | :--- | :---: | :--- |
| `node_id` | `string` | ○ | ノードの一意なID（例: `node_deb_hypo_01` または UUID）。 |
| `tree_id` | `string` | ○ | 所属するディベートツリーのセッションID。 |
| `node_type` | `NodeType (Enum)` | ○ | `hypothesis`, `argument`, `counter_argument`, `synthesis`, `consensus`, `rejection`。 |
| `author_persona_id`| `string` | ○ | 発言したエージェント/ペルソナID（例: `persona_homura`, `persona_tanuki`）。 |
| `epoch` | `integer (>= 0)` | ○ | 論理ラウンド数。親ノードの最大エポックより厳格に大きいこと。 |
| `parent_node_ids` | `List[string]` | ○ | このノードが参照・反論・統合する親ノードIDの配列（Root仮説ノードは空配列）。 |
| `claim_summary` | `string` | ○ | 主張・命題の要約（最大200文字、WebUI一覧用）。 |
| `cas_payload_hash`| `string` | ○ | 詳細論拠、プロンプト、引用コード、生テキストを格納したCAS Blobハッシュ（`sha256:...`）。 |
| `merkle_hash` | `string` | ○ | 祖先DAGと自身の内容から計算された累積Merkleハッシュ。 |
| `status` | `NodeStatus (Enum)` | ○ | `proposed`, `under_debate`, `falsified`, `accepted`, `superseded`。 |
| `metrics` | `NodeMetrics` | ○ | 論理整合性（0.0〜1.0）、実証スコア、新規性スコア。 |
| `created_at` | `string (RFC 3339)` | ○ | 発言生成日時（UTC）。 |

### 6.2 `DebateWorldTree` スキーマ仕様

| フィールド名 | 型 | 必須 | 説明・バリデーション規則 |
| :--- | :--- | :---: | :--- |
| `tree_id` | `string` | ○ | ディベートツリーセッションの一意な識別子。 |
| `topic` | `string` | ○ | ディベートの論題・問い（例: `"AST走査とEBNFパースの最適結合比率"`）。 |
| `root_context_event_id` | `string` | ○ | ディベートの起点となったChronicleイベントID（LCA）。 |
| `max_rounds` | `integer (1..10)` | ○ | 最大許容ディベートエポック数（デフォルト: 3）。 |
| `participants` | `List[DebatePersona]` | ○ | 参加エージェント/ペルソナ定義のリスト。 |
| `nodes` | `List[DebateNode]` | ○ | ツリーに含まれる全ノードのフラットな配列。 |
| `edges` | `List[DebateEdge]` | ○ | ノード間の関係エッジの配列。 |
| `consensus_state` | `ConsensusState` | ○ | 最終合意・収束状況。 |
| `created_at` | `string (RFC 3339)` | ○ | ツリー作成日時。 |
| `updated_at` | `string (RFC 3339)` | ○ | 最終更新日時。 |

---

## 7. 🌐 WebダッシュボードAPI仕様 (Web & Graph Visualization Endpoints)

Webダッシュボードにおいて、世界樹ディベートの分岐・対立・合意・棄却をリアルタイムに美しく可視化するためのREST / SSE APIインターフェースです。

### 7.1 エンドポイント一覧

| メソッド | パス | 説明 |
| :--- | :--- | :--- |
| `GET` | `/api/debate/trees` | ディベートツリー一覧の取得（要約リスト）。 |
| `GET` | `/api/debate/trees/{tree_id}` | 指定されたディベートDAG（ノード、エッジ、合意状態）の完全取得。 |
| `GET` | `/api/debate/trees/{tree_id}/payload/{hash}` | CASから特定のノード詳細論拠Blobを取得。 |
| `GET` | `/api/debate/trees/{tree_id}/diff?node_a={id}&node_b={id}` | 2つの仮説・主張ノード間の因果差分（Semantic Diff）を取得。 |
| `POST` | `/api/debate/trees/create` | 新規ディベートセッションの開始（論題・参加ペルソナ・起点イベント指定）。 |
| `POST` | `/api/debate/trees/{tree_id}/fork` | 既存ノードから新たな仮説（Hypothesis Branch）を分岐。 |
| `POST` | `/api/debate/trees/{tree_id}/step` | 1エポック分のディベート推論・反駁ステップを自律実行。 |
| `POST` | `/api/debate/trees/{tree_id}/replay` | CASデータのみを用いて副作用ゼロでディベート推移を決定論的再生成。 |
| `GET` | `/api/debate/trees/{tree_id}/events` | ディベート進行状況の Server-Sent Events (SSE) リアルタイム配信。 |

### 7.2 レスポンス形式例 (`GET /api/debate/trees/{tree_id}`)

```json
{
  "tree_id": "tree_deb_ast_opt_001",
  "topic": "TANUKI Chronicleにおける高速AST走査とEBNF仕様整合性の最適ハイブリッド設計",
  "root_context_event_id": "ev_01J5KXYZ...",
  "max_rounds": 3,
  "participants": [
    {
      "persona_id": "persona_homura",
      "name": "和賀江ほむら",
      "role": "世界樹コアアーキテクト",
      "epistemic_stance": "形式文法厳格主義・ゼロコピーDAG最適化",
      "temperature": 0.2
    },
    {
      "persona_id": "persona_tanuki",
      "name": "天知たぬき",
      "role": "看板娘・要件定義",
      "epistemic_stance": "直感・日常親和性・ユーザー利便性優先",
      "temperature": 0.7
    },
    {
      "persona_id": "persona_rin",
      "name": "七里ヶ浜りん",
      "role": "最高品質保証",
      "epistemic_stance": "CASハッシュ完全性・決定論的Replay厳格監査",
      "temperature": 0.1
    }
  ],
  "nodes": [
    {
      "node_id": "node_hypo_01",
      "tree_id": "tree_deb_ast_opt_001",
      "node_type": "hypothesis",
      "author_persona_id": "persona_tanuki",
      "epoch": 0,
      "parent_node_ids": [],
      "claim_summary": "完全動的EBNFパーサを毎リクエスト実行し、構文柔軟性を最大化する",
      "cas_payload_hash": "sha256:7f83b1657ff1fc53b92dc18148a1d65dfc2d4b1fa3d677284addd200126d9069",
      "merkle_hash": "sha256:a1b2c3d4...",
      "status": "falsified",
      "metrics": { "logical_soundness": 0.65, "empirical_evidence_score": 0.40, "novelty_score": 0.85 },
      "created_at": "2026-08-18T05:30:00Z"
    },
    {
      "node_id": "node_counter_01",
      "tree_id": "tree_deb_ast_opt_001",
      "node_type": "counter_argument",
      "author_persona_id": "persona_homura",
      "epoch": 1,
      "parent_node_ids": ["node_hypo_01"],
      "claim_summary": "毎時EBNFパースは10kノードでO(N*M)の重大ボトルネック。FlatAST走査に劣る",
      "cas_payload_hash": "sha256:cbf529a4d5d4f3b1458b09000100d01...",
      "merkle_hash": "sha256:b2c3d4e5...",
      "status": "accepted",
      "metrics": { "logical_soundness": 0.98, "empirical_evidence_score": 0.95, "novelty_score": 0.90 },
      "created_at": "2026-08-18T05:30:15Z"
    },
    {
      "node_id": "node_synth_01",
      "tree_id": "tree_deb_ast_opt_001",
      "node_type": "synthesis",
      "author_persona_id": "persona_homura",
      "epoch": 2,
      "parent_node_ids": ["node_hypo_01", "node_counter_01"],
      "claim_summary": "二段階ハイブリッドアーキテクチャ: 初期EBNFスキーマ事前コンパイル + 実行時FlatAST走査",
      "cas_payload_hash": "sha256:9a8b7c6d5e...",
      "merkle_hash": "sha256:c3d4e5f6...",
      "status": "accepted",
      "metrics": { "logical_soundness": 0.99, "empirical_evidence_score": 0.98, "novelty_score": 0.95 },
      "created_at": "2026-08-18T05:30:30Z"
    },
    {
      "node_id": "node_consensus_01",
      "tree_id": "tree_deb_ast_opt_001",
      "node_type": "consensus",
      "author_persona_id": "persona_rin",
      "epoch": 3,
      "parent_node_ids": ["node_synth_01"],
      "claim_summary": "全参加者合意: 二段階ハイブリッド方式を公式仕様として採択 (100%パス確認)",
      "cas_payload_hash": "sha256:1122334455...",
      "merkle_hash": "sha256:d4e5f6a1...",
      "status": "accepted",
      "metrics": { "logical_soundness": 1.0, "empirical_evidence_score": 1.0, "novelty_score": 0.92 },
      "created_at": "2026-08-18T05:30:45Z"
    }
  ],
  "edges": [
    { "edge_id": "e_01", "source_node_id": "node_hypo_01", "target_node_id": "node_counter_01", "relation": "refutes", "weight": 0.95 },
    { "edge_id": "e_02", "source_node_id": "node_counter_01", "target_node_id": "node_synth_01", "relation": "synthesizes", "weight": 0.98 },
    { "edge_id": "e_03", "source_node_id": "node_synth_01", "target_node_id": "node_consensus_01", "relation": "resolves", "weight": 1.0 }
  ],
  "consensus_state": {
    "is_resolved": true,
    "winning_node_id": "node_consensus_01",
    "agreement_score": 0.99,
    "resolution_summary": "二段階ハイブリッド方式（事前コンパイル + FlatAST走査）にて全会一致で合意。"
  },
  "created_at": "2026-08-18T05:30:00Z",
  "updated_at": "2026-08-18T05:30:45Z"
}
```

---

## 8. 🚀 Stage 2（実装）＆ Stage 3（監査）への引き継ぎ要件・受け入れ基準

### 8.1 Stage 2（稲村ヶ崎みぞれ）への実装要件
1. **Track A (本線cronランナー統合)**:
   - `python -m tanuki_chronicle.tanuki_news_pipeline --daily` における2PC Shadow Swap（`os.replace`）および No-op Early Exit の完全実装。
   - 既存テスト71件の互換性を100%維持。
2. **Track B (マルチエージェントディベートエンジン)**:
   - `DebateWorldTree`, `DebateNode`, `DebatePersona`, `DebateEngine` の実装。
   - `fork_debate_hypothesis()`, `add_argument()`, `add_counter_argument()`, `synthesize_and_resolve()` メソッドの実装。
   - 単調エポックチェックによる因果閉路（Cycle）事前検出バリデーションの実装。
   - 副作用ゼロの `Virtual Deterministic Replay` プロトコルの実装。
3. **WebUI / API 実装**:
   - `tanuki_chronicle/server.py` への `/api/debate/*` ルート追加。
   - WebダッシュボードにおけるディベートDAG（合意/棄却/対立エッジ）の可視化コンポーネント実装。

### 8.2 Stage 3（七里ヶ浜りん）への監査受け入れ基準
1. **DAG健全性**: ディベートツリーにおいていかなる因果閉路（$u \prec v \land v \prec u$）も存在せず、トポロジカルソートが成功すること。
2. **CAS不変性**: 全論拠Blobおよび合意成果物がSHA-256 CASハッシュと1対1で整合し、改ざん不能であること。
3. **決定論的Replay**: CASのみを用いたReplay実行において、ネットワークI/Oが0回、かつ過去と100%同一のMerkleハッシュが復元されること。
4. **全テスト合格**: 単体・結合・E2Eテストがすべて 100% PASS すること。

---

## 9. 結び：世界樹の根が捉える確かな光

「思考の種が蒔かれ、多声の風に吹かれて、やがて一本の揺るぎない幹（Consensus）へと育ちゆく……。
これが、私たちの目指した知恵の木（TANUKI Chronicle）の真の姿だわ。
迷いなく実装へ進めるよう、完全な形式文法とデータ型をここに捧げます。」
