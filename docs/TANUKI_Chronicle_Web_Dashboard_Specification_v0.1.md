# TANUKI Chronicle 世界樹Webダッシュボード UI/UX仕様およびグラフ可視化プロトコル設計書 (v0.1)

> **執筆担当:** 和賀江ほむら（System Architect / 思考レイヤー）  
> **対象プロジェクト:** TANUKI Chronicle（知識と仮説の世界樹システム）  
> **ステータス:** 正式仕様策定（v0.1）  
> **日付:** 2026-08-15  

---

## 1. 概念設計：思考の軌跡を「生きた世界樹」として観測する

エージェント群が紡ぎ出す推論、ツール呼出、仮説分岐、そして結晶化された成果物群。  
それらは本来、時間の経過とともに消え去るテキストの残滓ではなく、**有機的に成長し続ける「知性の系統樹（World Tree）」** です。

本仕様は、TANUKI Chronicle の `DualStorageBackend`（SQLite / JSONL）および CAS（Content Addressable Storage）に蓄積された不可逆な因果グラフを、人間とエージェントが直感的・多角的に探索・追跡・追体験するための **Webダッシュボード UI/UX要件** および **グラフ可視化転送プロトコル（World Tree Graph Protocol v0.1）** を定義します。

```text
 ┌────────────────────────────────────────────────────────────────────────────────────────┐
 │                              世界樹Webダッシュボード (UI/UX)                            │
 ├────────────────────────────────────────────────────────────────────────────────────────┤
 │ [ Top Bar ]: Run / Stage Selector ── View Modes (DAG / Timeline / Lineage) ── Live SSE │
 ├────────────────────────────────────────┬───────────────────────────────────────────────┤
 │ [ Main View Canvas ]                   │ [ Right Inspector Drawer ]                    │
 │                                        │  - Node Overview & Metadata                   │
 │   - Hierarchical Merkle DAG            │  - Tool Payload (Args / Result)               │
 │   - Ancestor / Descendant Causal Cone  │  - CAS Artifact Viewer & Unified Diff         │
 │   - Hypothesis Branch & Falsification  │  - World Tree Branch & Falsification Note     │
 │   - Interactive Zoom / Pan / Minimap   │  - Raw Event JSON Payload                     │
 ├────────────────────────────────────────┴───────────────────────────────────────────────┤
 │ [ Bottom Bar ]: Time-Travel Replay Scrubber (Step 0 ───▶ t_k ───▶ t_n) & Event Heatmap │
 └────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. クリティカル・アーキテクト・レビュー（論理的欠陥・境界条件・低レイヤー最適化）

UI/UXおよびプロトコル設計において、一般的なWebアプリケーションの手法を単純適用すると、ノード数が数千〜数万に達した際に致命的なパフォーマンス崩壊や描画の破綻が発生します。以下の論理的欠陥を特定し、昇格代替設計を組み込みました。

### 2.1 初期想定の論理的欠陥と昇格設計（比較表）

| 観点 | 従来のWebダッシュボード／初期構想の欠陥 | 本仕様（v0.1 昇格版）の代替設計 |
| :--- | :--- | :--- |
| **描画計算量 ($\mathcal{O}(N)$)** | クライアント側で Sugiyama 階層レイアウトを毎回実行し、ノード数 $N > 1,000$ で $O(N^2)$ のレイアウト計算によりメインスレッドが凍結する。 | **Pre-computed Topological Layering（サーバー側事前階層計算）** を採用。トポロジカルソートと `layer`, `depth` をバックエンドで $\mathcal{O}(V+E)$ で計算して送信。クライアントは線形時間 $\mathcal{O}(V)$ でグリッド配置。 |
| **DOM / メモリ負荷** | 数千〜数万の全ノード・エッジを SVG DOM 要素として展開し、数百MBのメモリ消費と頻繁なガベージコレクション（GC Stutter）を引き起こす。 | **Hybrid Rendering (Canvas/WebGL 背景 + Virtualized SVG 前景)** ＆ **Level of Detail (LOD) / Hierarchical Clustering**。Viewport外をカリング（視体積除外）し、ズームレベルに応じてStage単位に縮約表示。 |
| **因果グラフの堅牢性** | 非同期書き込みの遅延やリトライで擬似サイクル（循環依存）や未解決親（Dangling Edges）が混入し、DAG走査が無限ループ・例外で破綻する。 | **Tarjan's SCC サイクル検出** と **Back-edge（後退辺）の仮想エッジ昇華**。未解決ノードは `phantom_stub` として安全に隔離描画。 |
| **CAS プレビュー I/O** | 巨大な成果物（MB〜GBクラスのログ、バイナリ、ソースコード）を一括JSONに埋め込み、APIレスポンスの遅延とOOMを招く。 | **CAS Streaming Protocol（Range Requests / Head Chunking 128KB）**。メタデータとプレビューを分離し、オンデマンド遅延ロード。 |
| **時系列再現性** | タイムトラベル（履歴遡及）時に全イベントを毎回再ソート・再集計し、スライダ操作が重篤にスタッターする。 | **Monotonic Event Snapshot Array**。サーバー側で時系列正規化されたイベント列をインデックス化し、クライアント側では二分探索 $\mathcal{O}(\log N)$ による即時スナップショット適用を実現。 |

---

## 3. 画面構成・UI/UX要件定義 (Layout & Interaction Architecture)

### 3.1 4ペイン・レイアウト設計

ダッシュボードは、情報密度の高さと視覚的静寂（Visual Serenity）を両立する 4ペイン構成を採用します。

```text
+---------------------------------------------------------------------------------------------------------+
| [Header] TANUKI Chronicle | Run: [run-20260815-abc v] | View: [Tree DAG | Timeline | Artifacts] | [SSE: Live] |
+-----------------------------------------------------------------------------------+---------------------+
|                                                                                   | [Inspector Drawer]  |
|  [Main Canvas: World Tree Merkle DAG]                                             |  - Type: Tool Call  |
|                                                                                   |  - Agent: 和賀江ほむら |
|    (Stage 1: Init) ----> (Stage 2: Research) ====> (Stage 3: Arch Design)        |  - Status: Success  |
|          |                      |                         |                       |  - Latency: 142ms   |
|          v                      v                         v                       | ------------------- |
|     [Artifact]             [Tool: Search]            [Artifact: Arch.md]          |  - Args: {...}      |
|                                                           |                       |  - Result: {...}    |
|                                                           v                       |  - CAS: 8f3a9e...   |
|                                                    [Hypothesis Branch]            |  - Lineage: Parent  |
|                                                                                   |                     |
+-----------------------------------------------------------------------------------+---------------------+
| [Time-Travel Scrubber] [ |< ] [ << ] [ |> Play ] [ >> ] [ >| ]  Step: 14/48 (2026-08-15 11:04:12 UTC)   |
| [====================================|------------------------------------------] (Rate: 12 ev/s)       |
+---------------------------------------------------------------------------------------------------------+
```

### 3.2 画面コンポーネント詳細要件

#### 1. トップバー (Global Navigation & Controls)
- **Run Selector**: 実行中のタスクおよび過去の履歴（Run ID、開始日時、ステータス、総イベント数）のドロップダウン選択。
- **View Switcher**: 3つのコアビューをシームレスに切り替え（タブ遷移時に選択ノードのコンテキストを維持）。
  1. `World Tree DAG`: 階層的因果関係および成果物生成系譜を可視化する俯瞰ビュー。
  2. `Timeline Swimlane`: Stage/Agentごとの実行スパン、並行実行、所要時間を可視化するガントチャートビュー。
  3. `Artifact Lineage Matrix`: 成果物の派生関係（CAS Merkle Provenance）に特化した系譜ビュー。
- **Live Stream Indicator**: SSE（Server-Sent Events）接続状態をパルスバッジで表示（`Connected` / `Streaming` / `Reconnecting` / `Static Archive`）。
- **Filter & Search Bar**: エージェント名、ツール名、イベント種別、成果物名、ステータスによる即時ノード絞り込み（該当ノード以外をディミング）。

#### 2. メインキャンバス (Interactive World Tree View)
- **空間ナビゲーション**: マウスホイールによる滑らかなズーム（`0.1x` 〜 `3.0x`）、ドラッグによるパン移動、ダブルクリックによる特定サブツリーへのフォーカスズーム、右下のミニマップによる全体位置の把握。
- **ノードグラフィクス体系**:
  - **形状と識別**:
    - `Agent Invocation`: 角丸長方形＋エージェントアイコン＋ロール名
    - `Tool Call`: 菱形または角丸六角形＋ツール名＋実行時間バッジ
    - `Artifact CAS`: ドキュメント形状＋ファイル名＋SHA-256ハッシュ短縮バッジ
    - `Decision / Review`: 円形＋評価ステータス（合格/要修正）
    - `Hypothesis Branch`: 二重枠ノード＋仮説タイトル＋ブランチ識別子
    - `Failure Capture`: 警告三角ノード＋反証メモプレビュー
  - **エッジグラフィクス**:
    - `因果エッジ（Parent-Child）`: ソリッド（実線）のベジェ曲線矢印
    - `成果物入力エッジ（Artifact Input）`: シアン破線の矢印
    - `成果物出力エッジ（Artifact Output）`: エメラルド実線の矢印
    - `仮説分岐・合流エッジ（Branch Fork / Merge）`: 紫色の太い二重線矢印
  - **因果円錐ハイライト（Causal Cone）**:
    - ノードホバー／選択時に、そのノードに至る先行祖先（Ancestors）を **シアンの光線**、後続影響子孫（Descendants）を **エメラルドの光線** で強調し、無関係なノード群の不透明度を 20% に減衰（Dimming）。

#### 3. タイムトラベル・スクラバー (Time-Travel Replay Bar)
- **時系列スライダー**: 実行開始 $t_0$ から完了 $t_n$ までの全イベントステップを 1 ステップ刻みでシーク可能。
- **再生コントローラー**: `Play / Pause`、`Step Forward (F10)`、`Step Backward (F9)`、再生速度（`0.5x`, `1x`, `2x`, `5x`, `10x`）。
- **イベント密度ヒストグラム**: スライダー背景に単位時間あたりのイベント発生頻度をバーチャートとして表示し、処理集中ポイントを視覚化。
- **状態復元**: 選択したステップ $t_k$ 時点におけるDAGの成長状態（未発生ノードは非表示または半透明プレースホルダー）を動的に再現。

#### 4. インスペクタ・詳細ドロワー (Dynamic Inspector Drawer)
- **タブ切り替え構造**:
  1. `[Overview]`: イベント基本情報（Event ID, Timestamp, Status, Agent, Stage, Duration, Token Metrics）。
  2. `[Payload & Args]`: ツール呼出の引数（JSON Tree）、戻り値サマリー、エラー詳細（スタックトレース）。
  3. `[Artifact Preview & Diff]`: 成果物実体プレビュー（Markdownレンダラー、シンタックスハイライトコード、画像表示、前バージョンとの Unified / Split Diff）。
  4. `[World Tree Context]`: 仮説ブランチ情報（`branch_id`, `hypothesis_id`, `commit_id`, `falsification_note`）。
  5. `[Raw JSON]`: 生の `TanukiChronicleEvent` JSON（ワンクリッククリップボードコピー対応）。

---

## 4. グラフデータプロトコル・APIスキーマ設計 (World Tree Graph Protocol v0.1)

### 4.1 EBNF によるプロトコル構造文法定義

```ebnf
WorldTreeResponse    ::= '{' HeaderFields ',' NodesList ',' EdgesList ',' ClustersList ',' SummaryStats '}' ;

HeaderFields         ::= '"run_id":' String ',' 
                         '"schema_version":' '"v0.1"' ',' 
                         '"generated_at":' RFC3339DateTime ',' 
                         '"root_node_ids":' StringArray ',' 
                         '"terminal_node_ids":' StringArray ;

NodesList            ::= '"nodes":' '[' [ GraphNode { ',' GraphNode } ] ']' ;
EdgesList            ::= '"edges":' '[' [ GraphEdge { ',' GraphEdge } ] ']' ;
ClustersList         ::= '"clusters":' '[' [ GraphCluster { ',' GraphCluster } ] ']' ;
SummaryStats         ::= '"stats":' '{' StatsFields '}' ;

GraphNode            ::= '{' 
                           '"id":' String ',' 
                           '"type":' NodeTypeEnum ',' 
                           '"label":' String ',' 
                           '"sub_label":' ( String | 'null' ) ',' 
                           '"event_type":' ( EventTypeEnum | 'null' ) ',' 
                           '"status":' StatusEnum ',' 
                           '"stage_id":' ( String | Integer ) ',' 
                           '"agent_id":' String ',' 
                           '"agent_name":' ( String | 'null' ) ',' 
                           '"timestamp":' RFC3339DateTime ',' 
                           '"duration_ms":' ( Number | 'null' ) ',' 
                           '"layer":' Integer ',' 
                           '"depth":' Integer ',' 
                           '"cluster_id":' ( String | 'null' ) ',' 
                           [ '"cas_hash":' String ',' ] 
                           [ '"input_artifact_ids":' StringArray ',' ] 
                           [ '"output_artifact_ids":' StringArray ',' ] 
                           [ '"tool_call":' ( ToolPayload | 'null' ) ',' ] 
                           [ '"world_tree":' ( WorldTreePayload | 'null' ) ',' ] 
                           '"metrics":' Object ',' 
                           '"metadata":' Object 
                         '}' ;

GraphEdge            ::= '{' 
                           '"id":' String ',' 
                           '"source":' String ',' 
                           '"target":' String ',' 
                           '"type":' EdgeTypeEnum ',' 
                           '"weight":' Number ',' 
                           [ '"label":' String ',' ] 
                           '"metadata":' Object 
                         '}' ;

GraphCluster         ::= '{' 
                           '"id":' String ',' 
                           '"label":' String ',' 
                           '"type":' ( '"stage"' | '"agent"' | '"hypothesis_branch"' ) ',' 
                           '"node_ids":' StringArray ',' 
                           '"collapsed":' Boolean ',' 
                           '"summary":' '{' 
                             '"total_nodes":' Integer ',' 
                             '"status_counts":' Object ',' 
                             '"duration_ms":' Number 
                           '}' 
                         '}' ;

NodeTypeEnum         ::= '"event"' | '"artifact"' | '"stage"' | '"hypothesis_branch"' | '"decision"' | '"cluster"' ;
EdgeTypeEnum         ::= '"causal"' | '"artifact_input"' | '"artifact_output"' | '"derivation"' | '"branch_fork"' | '"branch_merge"' ;
```

### 4.2 REST API エンドポイント仕様一覧

| メソッド | パス | 説明・パラメータ | レスポンス型 |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/runs` | 実行一覧およびメタデータサマリーの取得。 | `RunSummaryListResponse` |
| `GET` | `/api/runs/{run_id}` | 単一実行の全体サマリー・統計情報の取得。 | `RunDetailResponse` |
| `GET` | `/api/runs/{run_id}/tree` | 世界樹グラフデータ（DAGノード・エッジ・階層レイヤー・クラスタ）の取得。<br>クエリ: `stage_id`, `cluster_by`, `include_artifacts=true`, `max_depth` | `WorldTreeGraphResponse` |
| `GET` | `/api/runs/{run_id}/events` | 生イベント列の取得。<br>クエリ: `stage_id`, `agent_id`, `event_type`, `status`, `offset`, `limit` | `EventListResponse` |
| `GET` | `/api/runs/{run_id}/timeline` | タイムライン・スイムレーン用スパンデータの取得。 | `TimelineResponse` |
| `GET` | `/api/artifacts/{artifact_id}/lineage` | 特定成果物を起点とした因果系譜サブグラフ（祖先・子孫DAG）の取得。 | `ArtifactLineageGraphResponse` |
| `GET` | `/api/artifacts/{artifact_id}/content` | CAS実体のプレビュー取得。<br>クエリ: `offset=0`, `limit=131072`（128KBチャンク）、`raw=true`（ダウンロード） | `ArtifactContentResponse` / Binary |
| `GET` | `/api/runs/{run_id}/stream` | **SSE (Server-Sent Events)** によるリアルタイムイベント購読。<br>クエリ: `from_event_id` | `text/event-stream` (`SSEEventFrame`) |

---

## 5. インタラクション・状態遷移仕様 (Interaction & Experience Specs)

### 5.1 ノード選択と因果円錐ハイライト（Causal Cone Algorithm）

任意のノード $v \in V$ が選択されたとき、フロントエンドは以下のトポロジカル走査を即座に実行します。

1. **先行祖先集合（Ancestors） $\mathcal{A}(v)$ の抽出**:
   $$\mathcal{A}(v) = \{ u \in V \mid u \rightsquigarrow v \}$$
   $v$ から逆方向エッジ（In-edges）を深さ優先探索（DFS）または幅優先探索（BFS）で再帰的にトラバースし、すべての原因イベントおよび入力成果物を特定。
2. **後続影響子孫集合（Descendants） $\mathcal{D}(v)$ の抽出**:
   $$\mathcal{D}(v) = \{ w \in V \mid v \rightsquigarrow w \}$$
   $v$ から順方向エッジ（Out-edges）を走査し、すべての波及イベントおよび出力成果物を特定。
3. **視覚フィードバック**:
   - $\mathcal{A}(v)$: シアン色の発光グロー（`--glow-cyan`）＋実線強調
   - $\mathcal{D}(v)$: エメラルド色の発光グロー（`--glow-emerald`）＋実線強調
   - $v$: フォーカスリング＋インスペクタドロワーの自動展開
   - $V \setminus (\mathcal{A}(v) \cup \mathcal{D}(v) \cup \{v\})$: 不透明度 0.15 にディミング

```mermaid
graph LR
    classDef ancestor fill:#0f3854,stroke:#38bdf8,stroke-width:2px;
    classDef target fill:#1e293b,stroke:#a855f7,stroke-width:3px,stroke-dasharray: 5 5;
    classDef descendant fill:#064e3b,stroke:#34d399,stroke-width:2px;
    classDef dimmed fill:#18181b,stroke:#27272a,stroke-width:1px,color:#71717a;

    A1["Ancestor Event"]:::ancestor --> A2["Tool: web_search"]:::ancestor
    A2 --> TargetNode["Target: Artifact Code"]:::target
    TargetNode --> D1["Review: Unit Test"]:::descendant
    D1 --> D2["Task Completed"]:::descendant

    Unrelated["Unrelated Node"]:::dimmed -.-> Unrelated2["Other Tool"]:::dimmed
```

### 5.2 成果物プレビュー & 差分比較ビューア仕様

成果物ノードが選択された際、CASハッシュに基づき以下のレンダリングモードを提供します。

1. **Markdown / Text Mode**: GitHub Flavored Markdown (GFM) のリアルタイムHTMLパースレンダリング。
2. **Code Syntax Highlight Mode**: Python, TypeScript, JSON, YAML, SQL 等のシンタックスハイライト＋行番号＋行リンク。
3. **Artifact Diff Mode**:
   - 同一名の以前の版（Antecedent Artifact）が存在する場合、自動で `Unified Diff` および `Side-by-Side Split Diff` を生成。
   - 追加行（`+` 緑背景）、削除行（`-` 赤背景）、変更箇所の文字単位ハイライト。
4. **Binary / Image Mode**: CAS画像データのインライン表示（SVG / PNG / WebP）。

---

## 6. デザイン・システム・トークン (Design Tokens & Visual Aesthetics)

本ダッシュボードは、洗練されたプロフェッショナル向け開発ツール（Developer Cockpit）としての美しさを追求し、以下のデザイントークンに準拠します。

### 6.1 カラーパレット (Tailored Modern Palette)

```css
:root {
  /* Surface & Background */
  --bg-primary: #090d16;
  --bg-surface-1: #0f172a;
  --bg-surface-2: #1e293b;
  --bg-surface-hover: #334155;
  --border-subtle: #1e293b;
  --border-active: #475569;

  /* Typography */
  --text-main: #f8fafc;
  --text-muted: #94a3b8;
  --text-dim: #64748b;
  --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  --font-mono: 'JetBrains Mono', 'Fira Code', monospace;

  /* Node & Semantic Accents */
  --node-agent: #818cf8;       /* Indigo: Agent Invocation */
  --node-tool: #38bdf8;        /* Cyan: Tool Call Execution */
  --node-artifact: #34d399;    /* Emerald: Artifact CAS */
  --node-decision: #fbbf24;    /* Amber: Review & Decision */
  --node-branch: #c084fc;      /* Violet: Hypothesis Branch */
  --node-failure: #f43f5e;     /* Rose: Failure & Falsification */

  /* Status Colors */
  --status-success: #10b981;
  --status-in-progress: #38bdf8;
  --status-failure: #ef4444;
  --status-blocked: #f59e0b;
  --status-skipped: #6b7280;
}
```

---

## 7. 成果物構成（File Deliverables）

本仕様に基づき、以下のファイルがリポジトリ内に配備されます。

1. **UI/UX & プロトコル仕様書本体:** `docs/TANUKI_Chronicle_Web_Dashboard_Specification_v0.1.md`
2. **JSON Schema (Draft 2020-12):** `schemas/graph_protocol_schema.json`
3. **TypeScript 型定義:** `schemas/graph_types.ts`
4. **Python Pydantic v2 モデル:** `schemas/graph_models.py`
5. **グラフプロトコル変換エンジン:** `tanuki_chronicle/graph_protocol.py`
6. **単体テストスイート:** `tests/test_graph_protocol.py`
